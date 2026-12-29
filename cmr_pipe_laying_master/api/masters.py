import json

import frappe
from frappe.utils import flt

from cmr_pipe_laying_master.api import access
from cmr_pipe_laying_master.services.sizes import first_number


SIMPLE_MASTER_SITES = {
	"jewipl.duxdigitech.in",
	"raisonigroup.duxdigitech.in",
	"cmr.waterhsc.in",
}
MASTER_EDIT_SITE = "raisonigroup.duxdigitech.in"
HIERARCHY_MASTER_SITES = {MASTER_EDIT_SITE, "cmr.waterhsc.in"}
SPECIAL_ATTRIBUTES = {
	"MOC": ("Item", "custom_cmr_moc"),
	"Class": ("Item", "custom_cmr_pressure_rating"),
	"Material Type": ("Item", "custom_cmr_material_type"),
}
EDITABLE_MASTERS = {
	"master-project": ("Project", ("name", "project_name")),
	"master-site": ("CMR Site", ("name", "site_name", "project")),
	"master-zone": ("CMR Zone", ("name", "zone_name", "project", "site", "enabled")),
	"master-village": ("CMR Village", ("name", "village_name", "project", "site", "zone", "enabled")),
	"master-pipe": ("CMR Pipe", ("name", "pipeline_zone", "pipe_id", "project", "diameter", "moc", "pressure_rating", "material", "start_node", "stop_node", "length", "enabled")),
	"master-material": ("Item", ("name", "item_code", "item_name", "item_group", "stock_uom", "is_stock_item", "description", "custom_cmr_material_type", "custom_cmr_sub_category", "custom_cmr_consumable_type", "custom_cmr_moc", "custom_cmr_pressure_rating", "custom_cmr_diameter", "custom_cmr_size")),
	"master-contractor": ("CMR Contractor Assignment", ("name", "contractor", "company", "project", "site", "work_type", "contractor_warehouse", "from_date", "to_date", "active")),
	"master-supplier": ("Supplier", ("name", "supplier_name", "supplier_group", "supplier_type", "mobile_no", "email_id", "custom_cmr_work_order_no")),
	"master-contractor-party": ("Supplier", ("name", "supplier_name", "supplier_group", "supplier_type", "mobile_no", "email_id", "custom_cmr_work_order_no")),
	"master-store": ("Warehouse", ("name", "warehouse_name", "company", "parent_warehouse")),
	"master-attributes": ("Item Attribute", ("name", "attribute_name", "numeric_values")),
	"master-item-subcategory": ("CMR Item Subcategory", ("name", "category", "subcategory_name", "enabled")),
	"master-contractor-warehouse": ("CMR Contractor Warehouse", ("name", "contractor", "company", "warehouse")),
}

PARTY_MASTERS = {"master-supplier": "Supplier", "master-contractor-party": "Contractor"}
PROJECT_MASTERS = ("master-site", "master-zone", "master-village", "master-pipe", "master-contractor")


def _supplier_groups():
	"""Contractor categories first (the site team's list), then the remaining supplier groups."""
	from cmr_pipe_laying_master.setup.install import CONTRACTOR_CATEGORIES

	rows = _list("Supplier Group", ["name", "supplier_group_name"], {"is_group": 0})
	order = {name: index for index, name in enumerate(CONTRACTOR_CATEGORIES)}
	for row in rows:
		row["contractor_category"] = 1 if row["name"] in order else 0
	return sorted(rows, key=lambda row: (order.get(row["name"], len(order)), (row["name"] or "").lower()))


def _contractor_categories():
	from cmr_pipe_laying_master.setup.install import CONTRACTOR_CATEGORIES

	return set(CONTRACTOR_CATEGORIES)


def _has_party_type():
	return frappe.get_meta("Supplier").has_field("custom_cmr_party_type")


def _party_filter(party_type):
	"""Supplier-doctype filter for one kind of party (a record with no type counts as a Supplier)."""
	if not _has_party_type():
		return {} if party_type == "Supplier" else {"name": ["in", ["-"]]}
	return {"custom_cmr_party_type": "Contractor"} if party_type == "Contractor" else {"custom_cmr_party_type": ["!=", "Contractor"]}


def _party_type_of(supplier):
	return (frappe.db.get_value("Supplier", supplier, "custom_cmr_party_type") if _has_party_type() else "") or "Supplier"


def _check_party(master_type, doc):
	expected = PARTY_MASTERS.get(master_type)
	actual = (doc.get("custom_cmr_party_type") or "Supplier") if expected else ""
	if expected and actual != expected:
		frappe.throw(f"{doc.name} is a {actual}. Open it from the {actual} page.")


def _check_party_group(party_type, group, current=""):
	"""Contractors use the contractor categories, suppliers use the other supplier groups (an older value may stay)."""
	if group == current:
		return
	is_category = group in _contractor_categories()
	if party_type == "Contractor" and not is_category:
		frappe.throw("Select a Contractor Category for a Contractor")
	if party_type == "Supplier" and is_category:
		frappe.throw(f"{group} is a Contractor category. Select a Supplier Group for a Supplier")


def _require_party(supplier, party_type):
	actual = _party_type_of(supplier)
	if actual != party_type:
		frappe.throw(f"{supplier} is a {actual}. Select a {party_type}.")


@frappe.whitelist()
def change_party_type(name, party_type, supplier_group):
	"""Move a party to the other master (Supplier <-> Contractor) when it was entered in the wrong one."""
	_check_signed_in()
	_check_master_edit_site()
	if party_type not in ("Supplier", "Contractor"):
		frappe.throw("Unsupported party type")
	doc = frappe.get_doc("Supplier", name)
	doc.check_permission("write")
	current = _party_type_of(name)
	if current == party_type:
		frappe.throw(f"{name} is already a {party_type}")
	_check_party_group(party_type, supplier_group)
	if current == "Contractor" and (
		frappe.db.exists("CMR Contractor Assignment", {"contractor": name})
		or frappe.db.exists("CMR Contractor Warehouse", {"contractor": name})
		or frappe.db.exists("CMR Material Request", {"contractor": name})
	):
		frappe.throw(f"{name} is already used in Contractor at Site, so it cannot become a Supplier")
	if current == "Supplier" and frappe.db.exists("Purchase Receipt", {"supplier": name}):
		frappe.throw(f"{name} already has Material Inward entries, so it cannot become a Contractor")
	doc.supplier_group = supplier_group
	doc.custom_cmr_party_type = party_type
	doc.save()
	return {"name": doc.name, "doctype": doc.doctype, "party_type": party_type}


def _pipeline_zones():
	if not frappe.db.exists("DocType", "CMR Pipe"):
		return []
	rows = frappe.get_all("CMR Pipe", fields=["pipeline_zone", "project"], filters=access.project_scope(), group_by="pipeline_zone, project", order_by="pipeline_zone")
	return [{"name": row.pipeline_zone, "project": row.project} for row in rows]


@frappe.whitelist()
def get_master_options():
	_check_signed_in()
	from cmr_pipe_laying_master.api.entries import _item_attribute_options, _select_field_options

	return {
		"companies": _list("Company", ["name"]),
		"projects": _list("Project", ["name", "project_name", "company"], access.project_scope(field="name")),
		"sites": _list("CMR Site", ["name", "site_name", "company", "project"], access.project_scope()),
		"zones": _raisoni_master_list("CMR Zone", ["name", "zone_name", "project", "site", "enabled"]),
		"villages": _raisoni_master_list("CMR Village", ["name", "village_name", "project", "site", "zone", "enabled"]),
		"pipeline_zones": _pipeline_zones(),
		"suppliers": _list("Supplier", ["name", "supplier_name"], _party_filter("Supplier")),
		"contractor_parties": _list("Supplier", ["name", "supplier_name"], _party_filter("Contractor")),
		"warehouses": _list("Warehouse", ["name", "warehouse_name", "company"], {"is_group": 0}),
		"parent_warehouses": _list("Warehouse", ["name", "warehouse_name", "company"], {"is_group": 1}),
		"item_groups": _list("Item Group", ["name", "item_group_name"], {"is_group": 0}),
		"uoms": _list("UOM", ["name", "uom_name"]),
		"supplier_groups": _supplier_groups(),
		"users": _list("User", ["name", "full_name"], {"enabled": 1}),
		"item_attributes": _item_attribute_options(),
		"select_options": _select_field_options(),
		"item_subcategories": _list("CMR Item Subcategory", ["name", "category", "subcategory_name", "enabled"]),
	}


@frappe.whitelist()
def get_master_document(master_type, record_name):
	_check_signed_in()
	_check_master_edit_site(master_type)
	if master_type == "master-attributes" and record_name in SPECIAL_ATTRIBUTES:
		target_doctype, fieldname = SPECIAL_ATTRIBUTES[record_name]
		field = frappe.get_meta(target_doctype).get_field(fieldname)
		values = [v.strip() for v in ((field.options if field else "") or "").splitlines() if v.strip()]
		return {"name": record_name, "attribute_name": record_name, "numeric_values": 0, "values": ", ".join(values)}
	if master_type not in EDITABLE_MASTERS:
		frappe.throw("This CMR master cannot be edited from the portal")
	doctype, fields = EDITABLE_MASTERS[master_type]
	doc = frappe.get_doc(doctype, record_name)
	access.check_document(doc)
	doc.check_permission("read")
	_check_party(master_type, doc)
	result = {field: doc.get(field) for field in fields}
	if master_type == "master-attributes":
		result["values"] = ", ".join(row.attribute_value for row in doc.item_attribute_values if row.attribute_value)
	return result


@frappe.whitelist()
def save_master(master_type, payload, record_name=""):
	_check_signed_in()
	data = json.loads(payload) if isinstance(payload, str) else payload
	builders = {
		"master-project": _project,
		"master-site": _site,
		"master-zone": _zone,
		"master-village": _village,
		"master-pipe": _pipe,
		"master-material": _item,
		"master-contractor": _contractor,
		"master-supplier": _supplier,
		"master-contractor-party": _contractor_party,
		"master-store": _warehouse,
		"master-attributes": _attribute,
		"master-item-subcategory": _item_subcategory,
		"master-contractor-warehouse": _contractor_warehouse,
	}
	if master_type not in builders:
		frappe.throw("Unsupported CMR master type")
	if record_name:
		return _update_master(master_type, record_name, data)
	if master_type == "master-project" and access.is_restricted():
		frappe.throw("Only an admin can create a Project. Ask an admin to create it and assign you to it.", frappe.PermissionError)
	if master_type in PROJECT_MASTERS:
		access.prepare_project(data)
	doc = builders[master_type](data)
	doc.insert()
	return {"name": doc.name, "doctype": doc.doctype, "action": "created"}


@frappe.whitelist()
def get_master_records(master_type, search="", start=0, page_length=50, project=""):
	_check_signed_in()
	configs = {
		"master-project": ("Project", ["name", "project_name"], ["name", "project_name"]),
		"master-site": ("CMR Site", ["name", "site_name", "project.project_name as project"], ["name", "site_name", "project"]),
		"master-zone": ("CMR Zone", ["name", "zone_name", "project.project_name as project", "site", "enabled"], ["name", "zone_name", "project", "site"]),
		"master-village": ("CMR Village", ["name", "village_name", "project.project_name as project", "site", "zone", "enabled"], ["name", "village_name", "project", "site", "zone"]),
		"master-pipe": ("CMR Pipe", ["name", "pipeline_zone", "pipe_id", "project.project_name as project", "diameter", "moc", "pressure_rating", "start_node", "stop_node", "length", "enabled"], ["name", "pipeline_zone", "pipe_id", "start_node", "stop_node", "moc", "pressure_rating"]),
		"master-material": ("Item", ["name", "item_code", "item_name", "item_group", "stock_uom", "disabled"], ["name", "item_code", "item_name", "item_group"]),
		"master-contractor": ("CMR Contractor Assignment", ["name", "contractor", "project.project_name as project", "site", "work_type", "active"], ["name", "contractor", "project", "site", "work_type"]),
		"master-supplier": ("Supplier", ["name", "supplier_name", "supplier_group", "supplier_type", "mobile_no"], ["name", "supplier_name", "supplier_group", "supplier_type", "mobile_no"]),
		"master-contractor-party": ("Supplier", ["name", "supplier_name", "supplier_group", "supplier_type", "mobile_no", "custom_cmr_work_order_no"], ["name", "supplier_name", "supplier_group", "supplier_type", "mobile_no", "custom_cmr_work_order_no"]),
		"master-store": ("Warehouse", ["name", "warehouse_name", "company", "parent_warehouse"], ["name", "warehouse_name"]),
		"master-attributes": ("Item Attribute", ["name", "attribute_name", "numeric_values"], ["name", "attribute_name"]),
		"master-item-subcategory": ("CMR Item Subcategory", ["name", "category", "subcategory_name", "enabled"], ["name", "subcategory_name", "category"]),
		"master-contractor-warehouse": ("CMR Contractor Warehouse", ["name", "contractor", "company", "warehouse"], ["name", "contractor", "warehouse"]),
	}
	if master_type not in configs:
		frappe.throw("Unsupported master list")
	if master_type in ("master-zone", "master-village", "master-pipe"):
		_check_master_edit_site(master_type)
	doctype, fields, search_fields = configs[master_type]
	base_filters = {"is_group": 0} if master_type == "master-store" else {}
	if master_type in PARTY_MASTERS:
		base_filters = _party_filter(PARTY_MASTERS[master_type])
	if master_type in PROJECT_MASTERS:
		base_filters = access.project_scope(base_filters, project)
	elif master_type == "master-project":
		base_filters = access.project_scope(base_filters, field="name")
	search = (search or "").strip()
	filters = [[doctype, field, "like", f"%{search}%"] for field in search_fields] if search else []
	records = frappe.get_list(
		doctype,
		fields=fields,
		filters=base_filters,
		or_filters=filters,
		order_by=f"`tab{doctype}`.modified desc",
		start=max(int(start or 0), 0),
		page_length=min(max(int(page_length or 50), 1), 200),
	)
	if search:
		count = len(frappe.get_list(doctype, fields=["name"], filters=base_filters, or_filters=filters, limit_page_length=100000))
	else:
		count = len(frappe.get_list(doctype, fields=["name"], filters=base_filters, limit_page_length=100000))
	if master_type in ("master-store", "master-contractor-warehouse") and records:
		labels = dict(frappe.get_all("Warehouse", fields=["name", "warehouse_name"], as_list=True))
		label_key = "parent_warehouse" if master_type == "master-store" else "warehouse"
		for row in records:
			row[label_key] = labels.get(row.get(label_key), row.get(label_key))
	if master_type == "master-attributes" and int(start or 0) == 0:
		synthetic = [
			{"name": key, "attribute_name": key, "numeric_values": 0}
			for key in SPECIAL_ATTRIBUTES
			if not search or search.lower() in key.lower()
		]
		records = synthetic + list(records)
		count += len(synthetic)
	return {"records": records, "total": count}


def _check_signed_in():
	if frappe.session.user == "Guest":
		frappe.throw("Please sign in to use CMR masters", frappe.PermissionError)


def _check_master_edit_site(master_type=None):
	if frappe.local.site not in HIERARCHY_MASTER_SITES:
		frappe.throw("CMR portal editing is enabled only on the Raisoni site", frappe.PermissionError)


def _update_master(master_type, record_name, data):
	_check_master_edit_site(master_type)
	if master_type == "master-attributes" and record_name in SPECIAL_ATTRIBUTES:
		_required(data, "values")
		target_doctype, fieldname = SPECIAL_ATTRIBUTES[record_name]
		values = _attribute_values(data["values"])
		_check_values_in_use(record_name, target_doctype, fieldname, values)
		custom_field_name = f"{target_doctype}-{fieldname}"
		frappe.db.set_value("Custom Field", custom_field_name, "options", "\n".join(values))
		frappe.clear_cache(doctype=target_doctype)
		frappe.db.commit()
		return {"name": record_name, "doctype": "Custom Field", "action": "updated"}
	if master_type not in EDITABLE_MASTERS:
		frappe.throw("This CMR master cannot be edited from the portal")
	doctype = EDITABLE_MASTERS[master_type][0]
	doc = frappe.get_doc(doctype, record_name)
	access.check_document(doc)
	doc.check_permission("write")
	if master_type in PROJECT_MASTERS:
		access.check_project(data.get("project"))
	if master_type == "master-project":
		_required(data, "project_name")
		doc.project_name = data["project_name"]
	elif master_type == "master-site":
		_required(data, "site_name", "project")
		doc.site_name = data["site_name"]
		doc.project = data["project"]
		doc.company = _project_company(data["project"])
	elif master_type == "master-zone":
		_required(data, "zone_name", "project", "site")
		for field in ("zone_name", "project", "site", "enabled"):
			doc.set(field, data.get(field))
	elif master_type == "master-village":
		_required(data, "village_name", "project", "site", "zone")
		for field in ("village_name", "project", "site", "zone", "enabled"):
			doc.set(field, data.get(field))
	elif master_type == "master-pipe":
		_set_pipe_fields(doc, data)
	elif master_type == "master-material":
		_required(data, "item_code", "item_name", "item_group", "stock_uom")
		if data["item_code"] != doc.item_code:
			frappe.throw("Item Code cannot be changed after creation")
		for field in ("item_name", "item_group", "stock_uom", "description"):
			doc.set(field, data.get(field))
		doc.is_stock_item = 1 if data.get("is_stock_item", 1) else 0
		_set_item_classification(doc, data)
	elif master_type == "master-contractor":
		_required(data, "contractor", "company", "project", "site", "work_type")
		_require_party(data["contractor"], "Contractor")
		for field in ("contractor", "company", "project", "site", "work_type", "from_date", "to_date"):
			doc.set(field, data.get(field))
		if not doc.contractor_warehouse:
			doc.contractor_warehouse = _ensure_contractor_warehouse(doc.contractor, doc.company)
	elif master_type in PARTY_MASTERS:
		_check_party(master_type, doc)
		_required(data, "supplier_name", "supplier_group")
		_check_party_group(PARTY_MASTERS[master_type], data["supplier_group"], doc.supplier_group)
		for field in ("supplier_name", "supplier_group", "supplier_type", "mobile_no", "email_id"):
			doc.set(field, data.get(field))
		_sync_primary_contact(doc, data)
		if master_type == "master-contractor-party":
			doc.custom_cmr_work_order_no = (data.get("custom_cmr_work_order_no") or "").strip()
	elif master_type == "master-store":
		_required(data, "warehouse_name", "company", "parent_warehouse")
		_ensure_unique_store_name(data["warehouse_name"], data["company"], exclude=doc.name)
		for field in ("warehouse_name", "company", "parent_warehouse"):
			doc.set(field, data.get(field))
	elif master_type == "master-item-subcategory":
		_required(data, "category", "subcategory_name")
		doc.category = data["category"]
		doc.subcategory_name = data["subcategory_name"]
		doc.enabled = data.get("enabled", 1)
	elif master_type == "master-contractor-warehouse":
		_required(data, "contractor", "company")
		if data["contractor"] != doc.contractor:
			frappe.throw("Contractor cannot be changed after creation")
		doc.company = data["company"]
		doc.warehouse = data.get("warehouse") or _ensure_plain_warehouse(data["contractor"], data["company"])
	else:
		_required(data, "attribute_name", "values")
		doc.attribute_name = data["attribute_name"]
		doc.numeric_values = 0
		doc.set("item_attribute_values", [])
		for value in _attribute_values(data["values"]):
			doc.append("item_attribute_values", {"attribute_value": value, "abbr": value[:10]})
	doc.save()
	return {"name": doc.name, "doctype": doc.doctype, "action": "updated"}


def _list(doctype, fields, filters=None, limit=10000):
	return frappe.get_list(doctype, fields=fields, filters=filters or {}, order_by="modified desc", limit_page_length=limit)


def _raisoni_master_list(doctype, fields):
	if frappe.local.site not in HIERARCHY_MASTER_SITES or not frappe.db.exists("DocType", doctype):
		return []
	return _list(doctype, fields, access.project_scope({"enabled": 1}))


def _required(data, *fields):
	missing = [field.replace("_", " ").title() for field in fields if not data.get(field)]
	if missing:
		frappe.throw(f"Please fill: {', '.join(missing)}")


def _default_company():
	return frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value("Company")


def _project_company(project):
	company = frappe.db.get_value("Project", project, "company")
	if not company:
		frappe.throw("Selected Project has no Company")
	return company


def _project(data):
	if frappe.local.site not in SIMPLE_MASTER_SITES:
		return _project_full(data)
	_required(data, "project_name")
	doc = frappe.new_doc("Project")
	doc.project_name = data["project_name"]
	doc.company = _default_company()
	doc.status = "Open"
	doc.is_active = "Yes"
	return doc


def _project_full(data):
	_required(data, "project_name", "company")
	doc = frappe.new_doc("Project")
	doc.project_name = data["project_name"]
	doc.company = data["company"]
	doc.status = "Open"
	doc.is_active = "Yes"
	doc.expected_start_date = data.get("expected_start_date")
	doc.expected_end_date = data.get("expected_end_date")
	doc.notes = data.get("notes")
	return doc


def _site(data):
	if frappe.local.site not in SIMPLE_MASTER_SITES:
		return _site_full(data)
	if frappe.local.site in HIERARCHY_MASTER_SITES:
		_required(data, "site_name", "project")
		doc = frappe.new_doc("CMR Site")
		doc.site_name = data["site_name"]
		doc.project = data["project"]
		doc.company = _project_company(data["project"])
		doc.status = "Active"
		return doc
	_required(data, "site_name")
	doc = frappe.new_doc("CMR Site")
	doc.site_name = data["site_name"]
	doc.company = None
	doc.project = None
	doc.status = "Active"
	doc.flags.ignore_mandatory = True
	return doc


def _zone(data):
	_check_master_edit_site("master-zone")
	_required(data, "zone_name", "project", "site")
	doc = frappe.new_doc("CMR Zone")
	for field in ("zone_name", "project", "site", "enabled"):
		doc.set(field, data.get(field))
	return doc


def _set_pipe_fields(doc, data):
	_required(data, "pipeline_zone", "pipe_id", "project")
	for field in ("pipeline_zone", "pipe_id", "start_node", "stop_node", "moc", "pressure_rating", "material"):
		doc.set(field, (data.get(field) or "").strip())
	for field in ("diameter", "length"):
		value = flt(data.get(field))
		if value < 0:
			frappe.throw(f"{field.title()} cannot be negative")
		doc.set(field, value)
	doc.project = data["project"]
	doc.enabled = 1 if data.get("enabled", 1) else 0
	doc.material = doc.material or " ".join(part for part in (doc.moc, doc.pressure_rating) if part)


def _pipe(data):
	_check_master_edit_site("master-pipe")
	doc = frappe.new_doc("CMR Pipe")
	_set_pipe_fields(doc, data)
	return doc


def _village(data):
	_check_master_edit_site("master-village")
	_required(data, "village_name", "project", "site", "zone")
	doc = frappe.new_doc("CMR Village")
	for field in ("village_name", "project", "site", "zone", "enabled"):
		doc.set(field, data.get(field))
	return doc


def _site_full(data):
	_required(data, "site_name", "company", "project")
	doc = frappe.new_doc("CMR Site")
	for field in ("site_name", "company", "project", "zone", "village", "site_incharge", "default_warehouse", "address"):
		doc.set(field, data.get(field))
	doc.status = "Active"
	return doc


def _item(data):
	_required(data, "item_code", "item_name", "item_group", "stock_uom")
	doc = frappe.new_doc("Item")
	doc.item_code = data["item_code"]
	doc.item_name = data["item_name"]
	doc.item_group = data["item_group"]
	doc.stock_uom = data["stock_uom"]
	doc.is_stock_item = 1 if data.get("is_stock_item", 1) else 0
	doc.description = data.get("description") or data["item_name"]
	_set_item_classification(doc, data)
	return doc


def _set_item_classification(doc, data):
	for fieldname in ("custom_cmr_material_type", "custom_cmr_sub_category", "custom_cmr_consumable_type", "custom_cmr_moc", "custom_cmr_pressure_rating"):
		if doc.meta.has_field(fieldname):
			doc.set(fieldname, data.get(fieldname))
	size = (data.get("custom_cmr_size") or "").strip()
	if doc.meta.has_field("custom_cmr_size"):
		doc.custom_cmr_size = size
	if doc.meta.has_field("custom_cmr_diameter"):
		doc.custom_cmr_diameter = first_number(size)


def _sync_primary_contact(doc, data):
	"""Mobile and Email on a Supplier are read back from its primary Contact, so an edit has to be written there."""
	mobile = (data.get("mobile_no") or "").strip()
	email = (data.get("email_id") or "").strip()
	if not doc.supplier_primary_contact:
		if mobile or email:
			from erpnext.selling.doctype.customer.customer import make_contact

			doc.mobile_no, doc.email_id = mobile, email
			doc.supplier_primary_contact = make_contact(doc).name
		return
	contact = frappe.get_doc("Contact", doc.supplier_primary_contact)
	changed = False
	if mobile != (contact.mobile_no or ""):
		row = next((entry for entry in contact.phone_nos if entry.is_primary_mobile_no), None)
		if mobile and row:
			row.phone = mobile
		elif mobile:
			contact.append("phone_nos", {"phone": mobile, "is_primary_mobile_no": 1})
		elif row:
			contact.remove(row)
		changed = True
	if email != (contact.email_id or ""):
		row = next((entry for entry in contact.email_ids if entry.is_primary), None)
		if email and row:
			row.email_id = email
		elif email:
			contact.append("email_ids", {"email_id": email, "is_primary": 1})
		elif row:
			contact.remove(row)
		changed = True
	if changed:
		contact.flags.ignore_permissions = True
		contact.save()


def _party(data, party_type):
	_required(data, "supplier_name", "supplier_group")
	_check_party_group(party_type, data["supplier_group"])
	name = (data["supplier_name"] or "").strip()
	existing = frappe.db.get_value("Supplier", {"supplier_name": name}, "name")
	if existing:
		frappe.throw(f"A {_party_type_of(existing)} named {name} already exists")
	doc = frappe.new_doc("Supplier")
	doc.supplier_name = name
	doc.supplier_group = data["supplier_group"]
	doc.supplier_type = data.get("supplier_type") or "Company"
	doc.mobile_no = data.get("mobile_no")
	doc.email_id = data.get("email_id")
	if doc.meta.has_field("custom_cmr_party_type"):
		doc.custom_cmr_party_type = party_type
	if party_type == "Contractor" and doc.meta.has_field("custom_cmr_work_order_no"):
		doc.custom_cmr_work_order_no = (data.get("custom_cmr_work_order_no") or "").strip()
	return doc


def _supplier(data):
	return _party(data, "Supplier")


def _contractor_party(data):
	return _party(data, "Contractor")


def _ensure_unique_store_name(warehouse_name, company, exclude=None):
	filters = {"warehouse_name": (warehouse_name or "").strip(), "company": company}
	if exclude:
		filters["name"] = ["!=", exclude]
	if frappe.db.exists("Warehouse", filters):
		frappe.throw(f"A store named {filters['warehouse_name']} already exists")


def _warehouse(data):
	_required(data, "warehouse_name", "company", "parent_warehouse")
	_ensure_unique_store_name(data["warehouse_name"], data["company"])
	doc = frappe.new_doc("Warehouse")
	doc.warehouse_name = data["warehouse_name"]
	doc.company = data["company"]
	doc.parent_warehouse = data["parent_warehouse"]
	doc.is_group = 0
	return doc


def _ensure_plain_warehouse(contractor, company):
	group_name = f"Contractor Warehouses - {frappe.db.get_value('Company', company, 'abbr')}"
	if not frappe.db.exists("Warehouse", group_name):
		root = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["is", "not set"]}, "name")
		frappe.get_doc({
			"doctype": "Warehouse", "warehouse_name": "Contractor Warehouses",
			"company": company, "parent_warehouse": root, "is_group": 1,
		}).insert(ignore_permissions=True)
	contractor_name = frappe.db.get_value("Supplier", contractor, "supplier_name") or contractor
	existing = frappe.db.get_value("Warehouse", {"warehouse_name": contractor_name, "company": company}, "name")
	if existing:
		return existing
	doc = frappe.get_doc({
		"doctype": "Warehouse", "warehouse_name": contractor_name,
		"company": company, "parent_warehouse": group_name, "is_group": 0,
	}).insert(ignore_permissions=True)
	return doc.name


def _ensure_contractor_warehouse(contractor, company):
	existing_mapping = frappe.db.get_value("CMR Contractor Warehouse", contractor, "warehouse")
	if existing_mapping:
		return existing_mapping
	warehouse_name = _ensure_plain_warehouse(contractor, company)
	if not frappe.db.exists("CMR Contractor Warehouse", contractor):
		frappe.get_doc({
			"doctype": "CMR Contractor Warehouse", "contractor": contractor,
			"company": company, "warehouse": warehouse_name,
		}).insert(ignore_permissions=True)
	return warehouse_name


def _contractor_warehouse(data):
	_required(data, "contractor", "company")
	_require_party(data["contractor"], "Contractor")
	doc = frappe.new_doc("CMR Contractor Warehouse")
	doc.contractor = data["contractor"]
	doc.company = data["company"]
	doc.warehouse = data.get("warehouse") or _ensure_plain_warehouse(data["contractor"], data["company"])
	return doc


def _contractor(data):
	_required(data, "contractor", "company", "project", "site", "work_type")
	_require_party(data["contractor"], "Contractor")
	doc = frappe.new_doc("CMR Contractor Assignment")
	for field in ("contractor", "company", "project", "site", "work_type", "from_date", "to_date"):
		doc.set(field, data.get(field))
	doc.active = 1
	if not doc.contractor_warehouse:
		doc.contractor_warehouse = _ensure_contractor_warehouse(doc.contractor, doc.company)
	return doc


def _attribute_values(values):
	return list(dict.fromkeys(part.strip() for part in (values or "").split(",") if part.strip()))


def _check_values_in_use(label, doctype, fieldname, values):
	"""A value cannot leave a list while items still use it: Frappe would refuse every save of those items."""
	rows = frappe.db.sql(
		f"select `{fieldname}`, count(*) from `tab{doctype}` where ifnull(`{fieldname}`, '') != '' group by `{fieldname}` order by count(*) desc"
	)
	blocked = [f"{value} ({count} items)" for value, count in rows if value not in values]
	if blocked:
		frappe.throw(
			f"{label}: {', '.join(blocked)} still used by items, so it cannot be removed yet. "
			f"Change those items first in Item Library (filter by {label}), then remove it here."
		)


def _item_subcategory(data):
	_required(data, "category", "subcategory_name")
	doc = frappe.new_doc("CMR Item Subcategory")
	doc.category = data["category"]
	doc.subcategory_name = data["subcategory_name"]
	doc.enabled = data.get("enabled", 1)
	return doc


def _attribute(data):
	_required(data, "attribute_name", "values")
	if data["attribute_name"] in SPECIAL_ATTRIBUTES:
		frappe.throw(f"\"{data['attribute_name']}\" is a built-in CMR attribute - edit it from the list instead of creating a new one.")
	doc = frappe.new_doc("Item Attribute")
	doc.attribute_name = data["attribute_name"]
	doc.numeric_values = 0
	for value in _attribute_values(data["values"]):
		doc.append("item_attribute_values", {"attribute_value": value, "abbr": value[:10]})
	return doc
