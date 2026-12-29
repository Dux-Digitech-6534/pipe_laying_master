"""Activity of one portal document: who created, edited, submitted or cancelled it, and what changed.

It is read from ERPNext's own version history and the notes written on the document, so the Desk form and the portal
always agree. Only the fields a user can edit are listed; the system's side effects of a save are left out.
"""
import json

import frappe
from frappe.model import no_value_fields, table_fields
from frappe.utils import cint, flt, formatdate, get_fullname, strip_html_tags

from cmr_pipe_laying_master.api import access

ACTIVITY_DOCTYPES = {
	"CMR Material Request", "Purchase Receipt", "Stock Entry", "CMR Pipe Laying Measurement", "CMR Valve Installation",
	"CMR Road Restoration", "Project", "CMR Site", "CMR Zone", "CMR Village", "CMR Pipe", "Item", "CMR Contractor Assignment", "Supplier",
	"Warehouse", "CMR Item Subcategory", "CMR Contractor Warehouse", "Item Attribute",
}
NOTE_TYPES = ("Comment", "Info", "Label", "Workflow", "Attachment", "Attachment Removed")
ROW_KEYS = ("item_code", "pipe_item", "valve_item", "pipe_no", "excavation_type", "material_type")
FIRST_FIELDS = ("qty", "quantity", "uom", "rate")
SKIPPED_FIELDS = {"posting_time", "docstatus", "amended_from", "naming_series", "supplier_primary_contact", "supplier_primary_address", "primary_address"}
STATUS_BY_DOCSTATUS = {(0, 1): "submitted", (1, 2): "cancelled"}
MAX_CHANGES = 10
MAX_EVENTS = 200


def _empty(value):
	if value is None or value == "":
		return True
	try:
		return float(value) == 0
	except (TypeError, ValueError):
		return False


def _same(old, new):
	if _empty(old) and _empty(new):
		return True
	try:
		return abs(float(old) - float(new)) < 0.0000001
	except (TypeError, ValueError):
		return str("" if old is None else old) == str("" if new is None else new)


def _shown_field(df):
	"""A field a user can edit (system-calculated and hidden fields are not activity)."""
	return bool(df) and df.fieldtype not in no_value_fields and df.fieldtype not in table_fields and not df.hidden and not df.read_only and df.fieldname not in SKIPPED_FIELDS


def _label(df):
	return df.label or df.fieldname.replace("_", " ").title()


def _number(value):
	number = flt(value)
	return str(int(number)) if number == int(number) else f"{number:.3f}".rstrip("0").rstrip(".")


def _format(df, value):
	if value is None or value == "":
		return "(empty)"
	kind = df.fieldtype
	if kind == "Check":
		return "Yes" if cint(value) else "No"
	if kind == "Date":
		return formatdate(value)
	if kind == "Datetime":
		return str(value)[:16]
	if kind in ("Int", "Float", "Currency", "Percent"):
		return _number(value)
	if kind == "Link" and df.options == "Warehouse":
		return frappe.db.get_value("Warehouse", value, "warehouse_name") or str(value)
	if kind in ("Attach", "Attach Image"):
		return str(value).rsplit("/", 1)[-1]
	text = strip_html_tags(str(value)).strip()
	return text if len(text) <= 80 else text[:79] + "…"


def _row_key(row):
	for field in ROW_KEYS:
		if row.get(field):
			return field, row.get(field)
	return None, None


def _row_text(row, fields):
	key_field, key_value = _row_key(row)
	name = row.get("item_name") or key_value
	parts = [str(name)] if name else []
	ordered = sorted(fields, key=lambda df: (FIRST_FIELDS.index(df.fieldname) if df.fieldname in FIRST_FIELDS else len(FIRST_FIELDS)))
	for df in ordered:
		if df.fieldname in (key_field, "item_name") or _empty(row.get(df.fieldname)):
			continue
		parts.append(f"{_label(df)} {_format(df, row.get(df.fieldname))}")
		if len(parts) >= 4:
			break
	return " · ".join(parts) or "a row"


def _field_changes(meta, changed):
	changes = []
	for fieldname, old, new in changed:
		df = meta.get_field(fieldname)
		if _shown_field(df) and not _same(old, new):
			changes.append({"label": _label(df), "from": _format(df, old), "to": _format(df, new)})
	return changes


def _row_changes(meta, added, removed, row_changed):
	"""Rows are rebuilt on every portal save, so an unchanged row shows up as removed + added: pair them back up."""
	changes, buckets = [], {}
	for table, row in added:
		buckets.setdefault(table, ([], []))[0].append(row)
	for table, row in removed:
		buckets.setdefault(table, ([], []))[1].append(row)
	for table, (new_rows, old_rows) in buckets.items():
		table_df = meta.get_field(table)
		if not table_df:
			continue
		fields = [df for df in frappe.get_meta(table_df.options).fields if _shown_field(df)]
		old_rows = list(old_rows)
		for row in new_rows:
			key_field, key_value = _row_key(row)
			match = next((old for old in old_rows if key_field and old.get(key_field) == key_value), None)
			if match is None and not key_field and old_rows:
				match = old_rows[0]
			if match is None:
				changes.append({"label": _label(table_df), "kind": "added", "to": _row_text(row, fields)})
				continue
			old_rows.remove(match)
			for df in fields:
				if df.fieldname != key_field and not _same(match.get(df.fieldname), row.get(df.fieldname)):
					where = f"{_label(table_df)} · {key_value}" if key_value else _label(table_df)
					changes.append({"label": f"{where}: {_label(df)}", "from": _format(df, match.get(df.fieldname)), "to": _format(df, row.get(df.fieldname))})
		for old in old_rows:
			changes.append({"label": _label(table_df), "kind": "removed", "from": _row_text(old, fields)})
	for table, index, _row_name, diffs in row_changed:
		table_df = meta.get_field(table)
		if not table_df:
			continue
		child_meta = frappe.get_meta(table_df.options)
		for fieldname, old, new in diffs:
			df = child_meta.get_field(fieldname)
			if _shown_field(df) and not _same(old, new):
				changes.append({"label": f"{_label(table_df)} row {cint(index) + 1}: {_label(df)}", "from": _format(df, old), "to": _format(df, new)})
	return changes


def _version_events(meta, version):
	try:
		data = json.loads(version.data or "{}")
	except ValueError:
		return []
	changed, added, removed, row_changed = (data.get(key) or [] for key in ("changed", "added", "removed", "row_changed"))
	if not (changed or added or removed or row_changed):
		return []  # the marker row written when a document is first saved
	kind = "edited"
	for fieldname, old, new in changed:
		if fieldname == "docstatus":
			kind = STATUS_BY_DOCSTATUS.get((cint(old), cint(new)), kind)
	changes = _field_changes(meta, changed) + _row_changes(meta, added, removed, row_changed)
	if kind == "edited" and not changes:
		return []
	return [{
		"time": str(version.creation), "user": version.owner, "kind": kind, "text": f"{kind} this document",
		"changes": changes[:MAX_CHANGES], "more": max(len(changes) - MAX_CHANGES, 0),
	}]


def _note_events(doctype, name):
	events = []
	for note in frappe.get_all(
		"Comment", filters={"reference_doctype": doctype, "reference_name": name, "comment_type": ["in", NOTE_TYPES]},
		fields=["creation", "owner", "comment_email", "comment_type", "content"], limit_page_length=0,
	):
		text = strip_html_tags(note.content or "").strip()
		kind = {"Comment": "comment", "Attachment": "attachment", "Attachment Removed": "attachment"}.get(note.comment_type, "note")
		prefix = {"Attachment": "attached ", "Attachment Removed": "removed attachment ", "Label": "marked as "}.get(note.comment_type, "")
		events.append({
			"time": str(note.creation), "user": note.comment_email or note.owner, "kind": kind,
			"text": (prefix + text) if text else note.comment_type, "changes": [], "more": 0,
		})
	return events


@frappe.whitelist()
def get_activity(doctype, name):
	"""Newest-first activity of one document the user is allowed to read."""
	if frappe.session.user == "Guest":
		frappe.throw("Please sign in to view activity", frappe.PermissionError)
	if doctype not in ACTIVITY_DOCTYPES:
		frappe.throw("Activity is not available for this document type")
	doc = frappe.get_doc(doctype, name)
	access.check_document(doc)
	doc.check_permission("read")
	meta = frappe.get_meta(doctype)
	text = "created this document" + (f" (amended from {doc.amended_from})" if doc.get("amended_from") else "")
	events = [{"time": str(doc.creation), "user": doc.owner, "kind": "created", "text": text, "changes": [], "more": 0}]
	for version in frappe.get_all(
		"Version", filters={"ref_doctype": doctype, "docname": name}, fields=["creation", "owner", "data"],
		order_by="creation asc", limit_page_length=0,
	):
		events.extend(_version_events(meta, version))
	events.extend(_note_events(doctype, name))
	names = {}
	for event in events:
		if event["user"] not in names:
			names[event["user"]] = get_fullname(event["user"]) or event["user"]
		event["user_name"] = names[event["user"]]
	events.sort(key=lambda event: event["time"], reverse=True)
	return {"events": events[:MAX_EVENTS], "tracked": bool(meta.track_changes)}
