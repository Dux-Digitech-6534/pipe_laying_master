import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from cmr_pipe_laying_master.services.sizes import item_size_text


class CMRMaterialRequest(Document):
	def validate(self):
		self._apply_contractor_assignment()
		self._validate_dates()
		self._validate_items()
		if not self.requested_by:
			self.requested_by = frappe.session.user

	def before_cancel(self):
		from cmr_pipe_laying_master.api.material_requests import live_links

		live = live_links(self.name)
		if live:
			frappe.throw(
				"Material Issue / Inward {0} is still linked to this request. Cancel or delete it first, "
				"or close the request instead.".format(", ".join(row["name"] for row in live))
			)

	def _apply_contractor_assignment(self):
		assignment = frappe.db.get_value(
			"CMR Contractor Assignment", self.contractor_assignment,
			["contractor", "company", "project", "site", "contractor_warehouse", "active"], as_dict=True,
		)
		if not assignment:
			frappe.throw("Select a valid Contractor")
		if assignment.company != self.company or assignment.project != self.project:
			frappe.throw("The selected Contractor works under another Company / Project")
		if self.docstatus < 2 and not cint(assignment.active):
			frappe.throw("The selected Contractor assignment is not active")
		if not assignment.contractor_warehouse:
			frappe.throw("The selected Contractor has no Contractor Warehouse. Set it in the Contractor at Site master first.")
		self.contractor = assignment.contractor
		self.contractor_warehouse = assignment.contractor_warehouse
		self.site = assignment.site

	def _validate_dates(self):
		if self.required_by and getdate(self.required_by) < getdate(self.request_date):
			frappe.throw("Required By cannot be before the Request Date")

	def _validate_items(self):
		if not self.items:
			frappe.throw("Add at least one item")
		seen = set()
		for row in self.items:
			if flt(row.qty) <= 0:
				frappe.throw(f"Row {row.idx}: Quantity must be greater than zero")
			if row.item_code in seen:
				frappe.throw(f"Row {row.idx}: {row.item_code} is added more than once. Combine the quantities in one row.")
			seen.add(row.item_code)
			item = frappe.get_cached_doc("Item", row.item_code)
			if item.disabled or not item.is_stock_item:
				frappe.throw(f"Row {row.idx}: {row.item_code} is not an active stock item")
			subcategory = item.get("custom_cmr_sub_category")
			row.item_name = item.item_name
			row.uom = item.stock_uom
			row.size = item_size_text(item)
			row.sub_category = frappe.db.get_value("CMR Item Subcategory", subcategory, "subcategory_name") if subcategory else ""
