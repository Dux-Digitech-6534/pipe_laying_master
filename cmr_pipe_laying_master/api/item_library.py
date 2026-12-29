"""Item Library: the Item master as an Excel-style grid (find, edit many rows, save).

Reads follow the user's Item permissions. Every changed row is saved through the normal Item document (change history,
Frappe's Select check and ERPNext's own rules all apply), one row at a time, so a refused row never blocks the others.
"""
import json

import frappe
from frappe.utils import cint, strip_html_tags

from cmr_pipe_laying_master.services.sizes import first_number

DOCTYPE = "Item"
# grid column -> Item field
COLUMNS = {
	"item_name": "item_name", "category": "custom_cmr_material_type", "lib_category": "custom_cmr_category", "sub_category": "custom_cmr_sub_category",
	"moc": "custom_cmr_moc", "pressure_rating": "custom_cmr_pressure_rating", "size": "custom_cmr_size",
	"uom": "stock_uom", "disabled": "disabled",
}
SORT = {
	"item_code": "name", "item_name": "item_name", "category": "custom_cmr_material_type", "lib_category": "custom_cmr_category", "sub_category": "custom_cmr_sub_category",
	"moc": "custom_cmr_moc", "pressure_rating": "custom_cmr_pressure_rating", "size": "custom_cmr_size", "uom": "stock_uom",
}
BLANK = "__blank__"
MAX_ROWS = 5000
SAVE_BATCH = 60


def _check_user():
	if frappe.session.user == "Guest":
		frappe.throw("Please sign in to use the Item Library", frappe.PermissionError)


def _select_options(fieldname):
	field = frappe.get_meta(DOCTYPE).get_field(fieldname)
	return [line.strip() for line in ((field.options if field else "") or "").splitlines() if line.strip()]


def _library_categories():
	"""The Category values the library uses (Tee, Reducer, Bend, Valve ...), as in the client's Excel."""
	rows = frappe.db.sql("select distinct custom_cmr_category from `tabItem` where ifnull(custom_cmr_category, '') != '' order by custom_cmr_category", pluck=True)
	return [row for row in rows if row]


def _options():
	return {
		"categories": _select_options("custom_cmr_material_type"),
		"library_categories": _library_categories(),
		"mocs": _select_options("custom_cmr_moc"),
		"classes": _select_options("custom_cmr_pressure_rating"),
	}


@frappe.whitelist()
def get_item_library_options():
	"""The lists behind the grid's dropdowns."""
	_check_user()
	return {
		**_options(),
		"sub_categories": frappe.get_all("CMR Item Subcategory", fields=["name", "category", "subcategory_name", "enabled"], order_by="subcategory_name asc", limit_page_length=0),
		"uoms": frappe.get_all("UOM", filters={"enabled": 1}, pluck="name", order_by="name asc", limit_page_length=0),
	}


@frappe.whitelist()
def get_item_library(search="", category="", sub_category="", moc="", pressure_rating="", status="", start=0, page_length=100, sort="item_name", direction="asc", lib_category=""):
	"""One page of items for the grid, with the total number of items that match."""
	_check_user()
	filters = {}
	for field, value in (
		("custom_cmr_material_type", category), ("custom_cmr_category", lib_category), ("custom_cmr_sub_category", sub_category),
		("custom_cmr_moc", moc), ("custom_cmr_pressure_rating", pressure_rating),
	):
		if value == BLANK:
			filters[field] = ["is", "not set"]
		elif value:
			filters[field] = value
	if status in ("active", "disabled"):
		filters["disabled"] = 0 if status == "active" else 1
	search = (search or "").strip()
	or_filters = [[DOCTYPE, field, "like", f"%{search}%"] for field in ("name", "item_name", "custom_cmr_size")] if search else []
	column = SORT.get(sort, "item_name")
	order = "desc" if str(direction).lower() == "desc" else "asc"
	fields = ["name", "item_name", "custom_cmr_material_type", "custom_cmr_category", "custom_cmr_sub_category", "custom_cmr_moc", "custom_cmr_pressure_rating", "custom_cmr_size", "stock_uom", "disabled", "modified"]
	rows = frappe.get_list(
		DOCTYPE, fields=fields, filters=filters, or_filters=or_filters, order_by=f"`tab{DOCTYPE}`.`{column}` {order}, `tab{DOCTYPE}`.`name` asc",
		start=max(cint(start), 0), page_length=min(max(cint(page_length) or 100, 1), MAX_ROWS),
	)
	total = len(frappe.get_list(DOCTYPE, fields=["name"], filters=filters, or_filters=or_filters, limit_page_length=0))
	return {
		"total": total,
		"records": [{
			"name": row.name, "item_name": row.item_name or "", "category": row.custom_cmr_material_type or "", "lib_category": row.custom_cmr_category or "",
			"sub_category": row.custom_cmr_sub_category or "", "moc": row.custom_cmr_moc or "", "pressure_rating": row.custom_cmr_pressure_rating or "",
			"size": row.custom_cmr_size or "", "uom": row.stock_uom or "", "disabled": cint(row.disabled), "modified": str(row.modified),
		} for row in rows],
	}


def _choice(label, value, allowed):
	value = (value or "").strip()
	if value and value not in allowed:
		frappe.throw(f"{label} must be one of: {', '.join(allowed)}")
	return value


def _save_row(name, entry, options):
	values = entry.get("values")
	if not name or not isinstance(values, dict) or not values:
		frappe.throw("Nothing to change")
	unknown = sorted(set(values) - set(COLUMNS))
	if unknown:
		frappe.throw(f"These columns cannot be changed here: {', '.join(unknown)}")
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	if entry.get("modified") and str(doc.modified) != str(entry["modified"]):
		frappe.throw("Someone else changed this item. Reload the page and edit it again.")
	old_sub_category = doc.custom_cmr_sub_category
	if "item_name" in values:
		new_name = (values["item_name"] or "").strip()
		if not new_name:
			frappe.throw("Item Name cannot be empty")
		if len(new_name) > 140:
			frappe.throw("Item Name can have at most 140 characters")
		if (doc.description or "").strip() in ("", (doc.item_name or "").strip()):
			doc.description = new_name
		doc.item_name = new_name
	if "category" in values:
		if values["category"] not in options["categories"]:
			frappe.throw(f"Category must be one of: {', '.join(options['categories'])}")
		doc.custom_cmr_material_type = values["category"]
	if "lib_category" in values:
		doc.custom_cmr_category = _choice("Category", values["lib_category"], options["library_categories"])
	if "sub_category" in values:
		sub_category = (values["sub_category"] or "").strip()
		if sub_category:
			info = frappe.db.get_value("CMR Item Subcategory", sub_category, ["enabled"], as_dict=True)
			if not info:
				frappe.throw(f"Sub Category {sub_category} was not found")
			if not info.enabled and sub_category != old_sub_category:
				frappe.throw(f"Sub Category {sub_category} is disabled")
		doc.custom_cmr_sub_category = sub_category
	if "category" in values or "sub_category" in values:
		sub_category = doc.custom_cmr_sub_category
		info = frappe.db.get_value("CMR Item Subcategory", sub_category, ["category", "subcategory_name"], as_dict=True) if sub_category else None
		if info and info.category != doc.custom_cmr_material_type:
			frappe.throw(f"Sub Category {info.subcategory_name} belongs to {info.category}, not {doc.custom_cmr_material_type}. Change the Sub Category too.")
	if "moc" in values:
		doc.custom_cmr_moc = _choice("MOC", values["moc"], options["mocs"])
	if "pressure_rating" in values:
		doc.custom_cmr_pressure_rating = _choice("Class", values["pressure_rating"], options["classes"])
	if "size" in values:
		size = (values["size"] or "").strip()
		doc.custom_cmr_size = size
		doc.custom_cmr_diameter = first_number(size)
	if "uom" in values:
		uom = (values["uom"] or "").strip()
		if not uom or not frappe.db.exists("UOM", uom):
			frappe.throw(f"UOM {uom or '(blank)'} was not found")
		doc.stock_uom = uom
	if "disabled" in values:
		doc.disabled = 1 if cint(values["disabled"]) else 0
	doc.save()
	return doc


def _reason(error):
	if isinstance(error, frappe.DoesNotExistError):
		return "Item not found"
	if isinstance(error, frappe.PermissionError):
		return "You do not have permission to change this item"
	return (strip_html_tags(str(error)).strip() or error.__class__.__name__)[:300]


@frappe.whitelist()
def save_item_library(changes):
	"""Save the changed rows (at most SAVE_BATCH): [{name, modified, values: {column: value}}]. Returns one result per row."""
	_check_user()
	rows = json.loads(changes) if isinstance(changes, str) else (changes or [])
	if not isinstance(rows, list) or not rows:
		frappe.throw("Nothing to save")
	if len(rows) > SAVE_BATCH:
		frappe.throw(f"Save at most {SAVE_BATCH} items at a time")
	options = _options()
	results = []
	for entry in rows:
		entry = entry if isinstance(entry, dict) else {}
		name = entry.get("name") or ""
		frappe.db.savepoint("item_library_row")
		try:
			doc = _save_row(name, entry, options)
			results.append({"name": name, "ok": True, "modified": str(doc.modified)})
		except Exception as error:
			frappe.db.rollback(save_point="item_library_row")
			results.append({"name": name, "ok": False, "error": _reason(error)})
		frappe.clear_messages()
	saved = sum(1 for row in results if row["ok"])
	return {"results": results, "saved": saved, "failed": len(results) - saved}
