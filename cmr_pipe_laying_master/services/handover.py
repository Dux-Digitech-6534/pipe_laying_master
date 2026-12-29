"""Material Inward additions for cmr.waterhsc.in: Client Handover and the pipe unloading location.

Client Handover: material the client (Jal Nigam / an earlier contractor) hands over on site. It is received through Material Inward like any
other stock, but without a supplier, PO, invoice or challan, and every report can tell it from a Purchase.
Unloading location: a GPS button on the Material Inward form records where the pipes were unloaded (latitude, longitude, accuracy).
Only cmr.waterhsc.in uses them; the Custom Fields they need are created by migrate (setup/install.py).
"""
import frappe

PURCHASE_SOURCE = "Purchase"
HANDOVER_SOURCE = "Client Handover"
HANDOVER_PARTY = "Client Handover"  # the Supplier every handover receipt is booked against
UNKNOWN_CLASS = "Unknown"  # Class of the class-unknown twins of the Pipe items (deploy/items/cmr_item_unknown_class.py)
HANDOVER_SITES = {"cmr.waterhsc.in"}


def has_source_field():
	return frappe.get_meta("Purchase Receipt").has_field("custom_cmr_receipt_source")


def handover_enabled():
	"""The site uses Client Handover and its Custom Fields exist (until migrate has run, nothing about it shows or saves)."""
	return frappe.local.site in HANDOVER_SITES and has_source_field()


def location_enabled():
	"""Material Inward records the unloading location on this site and its Custom Fields exist."""
	return frappe.local.site in HANDOVER_SITES and frappe.get_meta("Purchase Receipt").has_field("custom_cmr_unloading_latitude")


def handover_supplier(create=False):
	"""Name of the Supplier that stands for 'handed over by the client'; made once when create is set."""
	name = frappe.db.get_value("Supplier", {"supplier_name": HANDOVER_PARTY})
	if name or not create:
		return name
	values = {"doctype": "Supplier", "supplier_name": HANDOVER_PARTY, "supplier_type": "Company", "supplier_group": _supplier_group()}
	if frappe.get_meta("Supplier").has_field("custom_cmr_party_type"):
		values["custom_cmr_party_type"] = "Supplier"
	return frappe.get_doc(values).insert(ignore_permissions=True).name


def _supplier_group():
	"""Its own Supplier Group, so the party never sits among the real suppliers or the contractor categories."""
	if not frappe.db.exists("Supplier Group", HANDOVER_PARTY):
		root = frappe.db.get_value("Supplier Group", {"is_group": 1, "parent_supplier_group": ["is", "not set"]}, "name") or "All Supplier Groups"
		frappe.get_doc({"doctype": "Supplier Group", "supplier_group_name": HANDOVER_PARTY, "parent_supplier_group": root, "is_group": 0}).insert(ignore_permissions=True)
	return HANDOVER_PARTY
