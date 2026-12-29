"""Project access: a portal user sees only the Projects they are assigned to.

An assignment is a Frappe User Permission on Project, so Desk, list views and every permission check follow it as well
as the portal. System Manager and CMR Admin always see every project. A user with no assignment keeps seeing every
project (Frappe's own User Permission rule) until an admin assigns one under Masters > Project Users.
"""
import frappe

ADMIN_ROLES = ("System Manager", "CMR Admin")
CACHE_KEY = "cmr_project_access"


def clear_cache():
	frappe.local.cache.pop(CACHE_KEY, None)


def is_admin(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(frappe.get_roles(user)) & set(ADMIN_ROLES))


def allowed_projects(user=None):
	"""None when the user sees every project, otherwise the sorted Projects assigned to the user."""
	user = user or frappe.session.user
	cache = frappe.local.cache.setdefault(CACHE_KEY, {})
	if user not in cache:
		if user == "Guest":
			cache[user] = []
		elif is_admin(user):
			cache[user] = None
		else:
			rows = frappe.get_all(
				"User Permission", filters={"user": user, "allow": "Project"},
				fields=["for_value", "applicable_for"], limit_page_length=0,
			)
			cache[user] = sorted({row.for_value for row in rows if not row.applicable_for}) or None
	return cache[user]


def is_restricted(user=None):
	return allowed_projects(user) is not None


def summary():
	"""What the portal needs to know about the signed-in user's project access."""
	return {"restricted": is_restricted(), "can_manage": is_admin()}


def _label(project):
	return frappe.db.get_value("Project", project, "project_name") or project


def check_project(project, user=None):
	allowed = allowed_projects(user)
	if allowed is not None and project and project not in allowed:
		frappe.throw(f"You are not assigned to Project {_label(project)}", frappe.PermissionError)


def check_linked_project(doctype, name):
	"""A record the user picked (such as a Contractor at Site) must belong to one of their projects too."""
	if name and is_restricted():
		check_project(frappe.db.get_value(doctype, name, "project"))


def project_scope(filters=None, project="", field="project"):
	"""List filters limited to the user's projects. A restricted user never lists a document that has no project."""
	filters = dict(filters or {})
	if project:
		check_project(project)
		filters[field] = project
	else:
		allowed = allowed_projects()
		if allowed is not None:
			filters[field] = ["in", allowed]
	return filters


def check_document(doc):
	"""A restricted user cannot open another project's document, not even by its name."""
	allowed = allowed_projects()
	if allowed is None:
		return
	if doc.doctype == "Project":
		project = doc.name
	elif doc.meta.has_field("project"):
		project = doc.get("project")
	else:
		return
	if project not in allowed:
		frappe.throw(f"You are not assigned to the Project of this {doc.doctype}", frappe.PermissionError)


def prepare_project(data):
	"""The Project a saved document uses: it must be one the user is assigned to; blank means their only project."""
	project = data.get("project") or ""
	allowed = allowed_projects()
	if allowed is None:
		return project
	if not project:
		if len(allowed) != 1:
			frappe.throw("Select a Project")
		project = allowed[0]
	check_project(project)
	data["project"] = project
	return project


def require_admin():
	if not is_admin():
		frappe.throw("Only an admin can manage project access", frappe.PermissionError)


def project_warehouses():
	"""None when every store is visible, otherwise the stores the user's projects work with.

	Stock is kept per store, not per project, so a project's stores are the ones named on its sites, contractor
	assignments, receipts and issues.
	"""
	allowed = allowed_projects()
	if allowed is None:
		return None
	by_project = {"project": ["in", allowed]}
	live = {**by_project, "docstatus": ["<", 2]}
	names = set(frappe.get_all("CMR Site", filters=by_project, pluck="default_warehouse", limit_page_length=0))
	names.update(frappe.get_all("CMR Contractor Assignment", filters=by_project, pluck="contractor_warehouse", limit_page_length=0))
	names.update(frappe.get_all("Purchase Receipt", filters=live, pluck="set_warehouse", limit_page_length=0))
	for entry in frappe.get_all("Stock Entry", filters=live, fields=["from_warehouse", "to_warehouse"], limit_page_length=0):
		names.update((entry.from_warehouse, entry.to_warehouse))
	names.discard(None)
	names.discard("")
	return names

