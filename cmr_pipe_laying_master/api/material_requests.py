"""Material Request: a contractor asks for material, the store checks stock, then issues it or receives it inward first.

A request never moves stock itself. Issues (Stock Entry "CMR Contractor Issue") and inwards (Purchase Receipt) are made
from it and carry its name, so progress and status are always read back from those documents instead of being stored.
"""
import json
from collections import defaultdict

import frappe
from frappe.utils import cint, flt, getdate
from erpnext.stock.utils import get_stock_balance

from cmr_pipe_laying_master.api import access, entries

DOCTYPE = "CMR Material Request"
ISSUE_TYPE = "CMR Contractor Issue"
CONTRACTOR_STORES = "Contractor Warehouses"
STATUS_KEYS = ("draft", "requested", "partly", "issued", "closed", "cancelled")


def _check_user():
	entries._check_entry_user()
	entries._check_entry_edit_site()


def _request_doc(name, permission="read"):
	doc = frappe.get_doc(DOCTYPE, name)
	access.check_document(doc)
	doc.check_permission(permission)
	return doc


def _chunks(values, size=400):
	values = list(values)
	for index in range(0, len(values), size):
		yield values[index:index + size]


def _requested(names):
	"""{request: {item_code: qty}} straight from the request rows."""
	result = defaultdict(dict)
	for chunk in _chunks(names):
		for row in frappe.get_all(
			"CMR Material Request Item", filters={"parent": ["in", chunk], "parenttype": DOCTYPE},
			fields=["parent", "item_code", "qty"], limit_page_length=0,
		):
			result[row.parent][row.item_code] = result[row.parent].get(row.item_code, 0) + flt(row.qty)
	return result


def _issued(names):
	"""{request: {item_code: qty}} of the Material Issues submitted against each request."""
	result = defaultdict(dict)
	for chunk in _chunks(names):
		rows = frappe.db.sql(
			"""select se.custom_cmr_material_request as request, sed.item_code, sum(sed.qty) as qty
			from `tabStock Entry Detail` sed
			inner join `tabStock Entry` se on se.name = sed.parent
			where se.docstatus = 1 and se.stock_entry_type = %s and se.custom_cmr_material_request in ({0})
			group by se.custom_cmr_material_request, sed.item_code""".format(", ".join(["%s"] * len(chunk))),
			[ISSUE_TYPE, *chunk], as_dict=True,
		)
		for row in rows:
			result[row.request][row.item_code] = flt(row.qty)
	return result


def _progress(names):
	"""Per request: total requested / issued quantity and each item's requested, issued and pending quantity."""
	names = list(names)
	requested, issued = _requested(names), _issued(names)
	result = {}
	for name in names:
		items, total_requested, total_issued = {}, 0.0, 0.0
		for item_code, qty in requested.get(name, {}).items():
			done = flt(issued.get(name, {}).get(item_code))
			items[item_code] = {"requested": flt(qty, 3), "issued": flt(done, 3), "pending": flt(max(qty - done, 0), 3)}
			total_requested += qty
			total_issued += min(done, qty)
		result[name] = {"items": items, "requested": flt(total_requested, 3), "issued": flt(total_issued, 3)}
	return result


def _status(docstatus, closed, progress):
	"""(label, key) shown to users: Draft, Requested, Partly Issued, Issued, Closed or Cancelled."""
	if docstatus == 0:
		return "Draft", "draft"
	if docstatus == 2:
		return "Cancelled", "cancelled"
	if cint(closed):
		return "Closed", "closed"
	items = list(progress["items"].values())
	if items and all(row["pending"] <= 0 for row in items):
		return "Issued", "issued"
	if any(row["issued"] > 0 for row in items):
		return "Partly Issued", "partly"
	return "Requested", "requested"


def _links(name):
	"""Material Issues and Material Inwards made against a request, oldest first."""
	rows = []
	for doctype, page, label, filters in (
		("Stock Entry", "material-issue", "Material Issue", {"stock_entry_type": ISSUE_TYPE}),
		("Purchase Receipt", "material-inward", "Material Inward", {}),
	):
		for row in frappe.get_all(
			doctype, filters={**filters, "custom_cmr_material_request": name},
			fields=["name", "docstatus", "posting_date"], order_by="creation asc", limit_page_length=0,
		):
			rows.append({"doctype": doctype, "page": page, "label": label, "name": row.name, "docstatus": row.docstatus, "date": row.posting_date})
	return rows


def live_links(name):
	"""Linked Issues / Inwards that are still Draft or Submitted."""
	return [row for row in _links(name) if row["docstatus"] < 2]


def _stores(company):
	"""Project stores (every warehouse except a contractor's own) that can hold issuable stock."""
	filters = {"is_group": 0}
	if company:
		filters["company"] = company
	if frappe.get_meta("Warehouse").has_field("disabled"):
		filters["disabled"] = 0
	rows = frappe.get_all("Warehouse", filters=filters, fields=["name", "warehouse_name", "parent_warehouse"], limit_page_length=0)
	return [row for row in rows if not (row.parent_warehouse or "").startswith(CONTRACTOR_STORES)]


def _store_names(company):
	return {row.name: row.warehouse_name for row in _stores(company)}


def _validate_store(doc, warehouse):
	if warehouse not in _store_names(doc.company):
		frappe.throw("Select one of the project stores. A contractor warehouse cannot be used to check or issue stock.")


def _default_store(doc):
	store = frappe.db.get_value("CMR Site", doc.site, "default_warehouse") if doc.site else ""
	return store if store in _store_names(doc.company) else ""


def _stock_rows(doc, progress, warehouse):
	"""Each request item with what is still pending and what the chosen store holds (None when no store is chosen)."""
	other = defaultdict(list)
	codes = [row.item_code for row in doc.items]
	if codes:
		names = _store_names(doc.company)
		for bin_row in frappe.get_all(
			"Bin", filters={"item_code": ["in", codes], "actual_qty": [">", 0]},
			fields=["item_code", "warehouse", "actual_qty"], limit_page_length=0,
		):
			if bin_row.warehouse != warehouse and bin_row.warehouse in names:
				other[bin_row.item_code].append({"warehouse": bin_row.warehouse, "label": names[bin_row.warehouse], "qty": flt(bin_row.actual_qty, 3)})
	rows = []
	for row in doc.items:
		stats = progress["items"].get(row.item_code) or {"requested": flt(row.qty, 3), "issued": 0, "pending": flt(row.qty, 3)}
		pending = stats["pending"]
		available = max(flt(get_stock_balance(row.item_code, warehouse), 3), 0) if warehouse else None
		rows.append({
			"item_code": row.item_code,
			"item_name": row.item_name,
			"size": row.size or "",
			"uom": row.uom,
			"requested": stats["requested"],
			"issued": stats["issued"],
			"pending": pending,
			"available": available,
			"issuable": flt(min(pending, available), 3) if warehouse else 0,
			"short": flt(max(pending - available, 0), 3) if warehouse else pending,
			"other_stores": sorted(other.get(row.item_code, []), key=lambda entry: -entry["qty"])[:4],
		})
	return rows


def _form_item(catalog, item_code, qty, uom):
	"""One Material Items row in the shape the Issue / Inward forms use."""
	meta = catalog.get(item_code) or {}
	return {
		"item_code": item_code,
		"qty": qty,
		"rate": 0,
		"uom": uom,
		"material_type": meta.get("material_type") or "",
		"sub_category": meta.get("sub_category") or "",
		"moc": meta.get("moc") or "",
		"pressure_rating": meta.get("pressure_rating") or "",
		"size": meta.get("size") or "",
		"consumable_type": meta.get("consumable_type") or "",
		"purchase_order": "",
		"purchase_order_item": "",
		"source_stock": 0,
		"target_stock": 0,
	}


@frappe.whitelist()
def get_requests(search="", status="", start=0, page_length=50, project=""):
	"""Requests for the list page, newest first, each with its derived status and issued quantity."""
	_check_user()
	filters = access.project_scope({}, project)
	search = (search or "").strip()
	or_filters = [[DOCTYPE, field, "like", f"%{search}%"] for field in ("name", "contractor", "site", "project")] if search else []
	rows = frappe.get_list(
		DOCTYPE,
		fields=["name", "company", "project", "site", "contractor", "request_date", "required_by", "docstatus", "closed"],
		filters=filters, or_filters=or_filters, order_by="modified desc", limit_page_length=100000,
	)
	progress = _progress([row.name for row in rows])
	status = (status or "").strip().lower()
	records = []
	for row in rows:
		label, key = _status(row.docstatus, row.closed, progress[row.name])
		if status in STATUS_KEYS and key != status:
			continue
		row.update({
			"doctype": DOCTYPE, "status_label": label, "status_key": key,
			"requested_qty": progress[row.name]["requested"], "issued_qty": progress[row.name]["issued"],
		})
		records.append(row)
	start = max(cint(start), 0)
	page_length = min(max(cint(page_length) or 50, 1), 200)
	return {"records": records[start:start + page_length], "total": len(records)}


@frappe.whitelist()
def get_request(name):
	"""One request for the portal form: header, items with progress, linked documents and the stores to check."""
	_check_user()
	doc = _request_doc(name)
	progress = _progress([name])[name]
	label, key = _status(doc.docstatus, doc.closed, progress)
	catalog = {row.item_code: row for row in entries._item_catalog()}
	items = []
	for row in doc.items:
		meta = catalog.get(row.item_code) or {}
		stats = progress["items"].get(row.item_code) or {}
		items.append({
			"item_code": row.item_code,
			"item_name": row.item_name,
			"uom": row.uom,
			"qty": flt(row.qty, 3),
			"issued_qty": stats.get("issued", 0),
			"pending_qty": stats.get("pending", flt(row.qty, 3)),
			"material_type": meta.get("material_type") or "",
			"sub_category": meta.get("sub_category") or row.sub_category or "",
			"moc": meta.get("moc") or "",
			"pressure_rating": meta.get("pressure_rating") or "",
			"size": row.size or meta.get("size") or "",
		})
	info = entries._document_info(doc)
	info["status"] = label
	info["can_write"] = bool(frappe.has_permission(DOCTYPE, "write", doc=doc))
	return {
		"name": doc.name,
		"request_date": doc.request_date,
		"required_by": doc.required_by,
		"company": doc.company,
		"project": doc.project,
		"site": doc.site,
		"contractor_assignment": doc.contractor_assignment,
		"contractor": doc.contractor,
		"contractor_warehouse": doc.contractor_warehouse,
		"contractor_warehouse_label": entries._warehouse_label(doc.contractor_warehouse),
		"requested_by": frappe.utils.get_fullname(doc.requested_by) if doc.requested_by else "",
		"remarks": doc.remarks,
		"closed": cint(doc.closed),
		"close_reason": doc.close_reason,
		"status": label,
		"status_key": key,
		"items": items,
		"links": _links(name),
		"stores": sorted(({"name": store, "label": store_label} for store, store_label in _store_names(doc.company).items()), key=lambda row: row["label"].lower()),
		"default_store": _default_store(doc),
		"_document": info,
	}


@frappe.whitelist()
def check_stock(name, warehouse=""):
	"""Stock of every pending request item in one store, and what can be issued or must come inward first."""
	_check_user()
	doc = _request_doc(name)
	warehouse = warehouse or _default_store(doc)
	if warehouse:
		_validate_store(doc, warehouse)
	rows = _stock_rows(doc, _progress([name])[name], warehouse)
	return {
		"warehouse": warehouse,
		"warehouse_label": entries._warehouse_label(warehouse) if warehouse else "",
		"rows": rows,
		"can_issue": any(row["issuable"] > 0 for row in rows),
		"needs_inward": any(row["short"] > 0 for row in rows),
	}


def _prefill_base(name, warehouse):
	_check_user()
	doc = _request_doc(name)
	if doc.docstatus != 1:
		frappe.throw("Submit the Material Request first")
	if cint(doc.closed):
		frappe.throw("This Material Request is closed")
	if not warehouse:
		frappe.throw("Select the store to check stock in")
	_validate_store(doc, warehouse)
	rows = _stock_rows(doc, _progress([name])[name], warehouse)
	catalog = {row.item_code: row for row in entries._item_catalog()}
	return doc, rows, catalog


@frappe.whitelist()
def get_issue_prefill(name, warehouse):
	"""Starting values for a Material Issue that hands the available stock to the requesting contractor."""
	doc, rows, catalog = _prefill_base(name, warehouse)
	ready = [row for row in rows if row["issuable"] > 0]
	if not ready:
		frappe.throw(f"No stock of the pending items is available in {entries._warehouse_label(warehouse)}. Create a Material Inward first.")
	return {
		"material_request": doc.name,
		"company": doc.company,
		"project": doc.project,
		"site": doc.site,
		"contractor_assignment": doc.contractor_assignment,
		"source_warehouse": warehouse,
		"target_warehouse": frappe.db.get_value("CMR Contractor Assignment", doc.contractor_assignment, "contractor_warehouse") or doc.contractor_warehouse,
		"remarks": f"Against Material Request {doc.name}",
		"items": [_form_item(catalog, row["item_code"], row["issuable"], row["uom"]) for row in ready],
	}


@frappe.whitelist()
def get_inward_prefill(name, warehouse):
	"""Starting values for a Material Inward that brings in what the store is short of."""
	doc, rows, catalog = _prefill_base(name, warehouse)
	short = [row for row in rows if row["short"] > 0]
	if not short:
		frappe.throw(f"{entries._warehouse_label(warehouse)} already has stock for every pending item. You can issue the material directly.")
	return {
		"material_request": doc.name,
		"company": doc.company,
		"project": doc.project,
		"site": doc.site,
		"warehouse": warehouse,
		"remarks": f"Against Material Request {doc.name}",
		"items": [_form_item(catalog, row["item_code"], row["short"], row["uom"]) for row in short],
	}


def check_issue_against_request(data, request_name):
	"""A Material Issue made against a request must be for its contractor and stay within what is still pending."""
	doc = frappe.get_doc(DOCTYPE, request_name)
	if doc.docstatus != 1:
		frappe.throw(f"Material Request {doc.name} is not submitted")
	if cint(doc.closed):
		frappe.throw(f"Material Request {doc.name} is closed")
	if data.get("company") != doc.company or (data.get("project") and data["project"] != doc.project):
		frappe.throw(f"Material Issue must use the Company and Project of Material Request {doc.name}")
	if data.get("contractor_assignment") != doc.contractor_assignment:
		frappe.throw(f"Material Issue must be made to the Contractor of Material Request {doc.name}")
	pending = _progress([doc.name])[doc.name]["items"]
	wanted = defaultdict(float)
	for row in entries._positive_items(data.get("items")):
		wanted[row["item_code"]] += flt(row["qty"])
	for item_code, qty in wanted.items():
		stats = pending.get(item_code)
		if not stats:
			frappe.throw(f"{item_code} is not part of Material Request {doc.name}")
		if flt(qty, 3) > flt(stats["pending"], 3):
			frappe.throw(f"{item_code}: issue quantity {flt(qty, 3)} is more than the pending request quantity {stats['pending']}")


def check_inward_against_request(data, request_name):
	"""A Material Inward made for a request must belong to the same submitted request and project."""
	row = frappe.db.get_value(DOCTYPE, request_name, ["docstatus", "project"], as_dict=True)
	if not row or row.docstatus != 1:
		frappe.throw(f"Material Request {request_name} is not submitted")
	if data.get("project") and data["project"] != row.project:
		frappe.throw(f"Material Inward must use the Project of Material Request {request_name}")


def _merge_rows(rows):
	"""One row per item (quantities added up); rows without an item are ignored."""
	merged = {}
	for row in rows or []:
		code = (row.get("item_code") or "").strip()
		if not code:
			continue
		qty = flt(row.get("qty"))
		if qty <= 0:
			frappe.throw(f"Quantity of {code} must be greater than zero")
		merged[code] = merged.get(code, 0) + qty
	if not merged:
		frappe.throw("Add at least one item with a positive quantity")
	return [{"item_code": code, "qty": qty} for code, qty in merged.items()]


@frappe.whitelist()
def save_request(payload, action="draft", record_name=""):
	"""Create or update a Draft request and optionally submit it (that is when it is raised)."""
	_check_user()
	data = json.loads(payload) if isinstance(payload, str) else (payload or {})
	access.prepare_project(data)
	entries._required(data, "company", "project", "contractor_assignment", "request_date")
	access.check_linked_project("CMR Contractor Assignment", data["contractor_assignment"])
	rows = _merge_rows(data.get("items"))
	if record_name:
		doc = _request_doc(record_name, "write")
		if doc.docstatus != 0:
			frappe.throw("Only a Draft Material Request can be edited")
	else:
		doc = frappe.new_doc(DOCTYPE)
	doc.company = data["company"]
	doc.project = data["project"]
	doc.contractor_assignment = data["contractor_assignment"]
	doc.request_date = getdate(data["request_date"])
	doc.required_by = getdate(data["required_by"]) if data.get("required_by") else None
	doc.remarks = data.get("remarks")
	doc.set("items", [])
	for row in rows:
		doc.append("items", row)
	if record_name:
		doc.save()
	else:
		doc.insert()
	if action == "submit":
		entries._require_permission(doc, "submit")
		doc.submit()
	elif action != "draft":
		frappe.throw("Unsupported Material Request action")
	return {"name": doc.name, "doctype": doc.doctype, "docstatus": doc.docstatus, "status": _status(doc.docstatus, doc.closed, _progress([doc.name])[doc.name])[0]}


@frappe.whitelist()
def run_request_action(name, action, reason=""):
	"""Delete a Draft, or cancel / close / reopen a submitted request."""
	_check_user()
	doc = _request_doc(name)
	action = (action or "").strip().lower()
	if action == "delete":
		if doc.docstatus not in (0, 2):
			frappe.throw("Only Draft or Cancelled requests can be deleted. Cancel a Submitted request first.")
		entries._require_permission(doc, "delete")
		entries._delete_document(doc)
		return {"name": name, "doctype": DOCTYPE, "deleted": True}
	if action == "cancel":
		if doc.docstatus != 1:
			frappe.throw("Only Submitted requests can be cancelled")
		live = live_links(name)
		if live:
			frappe.throw(
				"Material Issue / Inward {0} is already made against this request. Cancel or delete it first, "
				"or use Close Request instead.".format(", ".join(row["name"] for row in live))
			)
		entries._require_permission(doc, "cancel")
		doc.cancel()
	elif action == "close":
		if doc.docstatus != 1 or cint(doc.closed):
			frappe.throw("Only an open Submitted request can be closed")
		doc.check_permission("write")
		reason = (reason or "").strip()[:500]
		doc.db_set({"closed": 1, "close_reason": reason})
		doc.add_comment("Info", f"Request closed. {reason}".strip())
	elif action == "reopen":
		if doc.docstatus != 1 or not cint(doc.closed):
			frappe.throw("Only a closed request can be reopened")
		doc.check_permission("write")
		doc.db_set({"closed": 0, "close_reason": ""})
		doc.add_comment("Info", "Request reopened.")
	else:
		frappe.throw("Unsupported Material Request action")
	doc.reload()
	return {"name": doc.name, "doctype": DOCTYPE, "docstatus": doc.docstatus, "status": _status(doc.docstatus, doc.closed, _progress([name])[name])[0]}
