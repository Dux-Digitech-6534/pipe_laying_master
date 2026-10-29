"""Project Users: one entry per user and project.

An entry is a Frappe User Permission on Project, so Desk's own User Permission list shows the same rows. The Project
Users list and form in the portal create, change and remove them (admins only). See access.py for what an entry
limits: a user with at least one entry sees only those projects, a user with none sees every project.
"""
import json

import frappe

from cmr_pipe_laying_master.api import access

PORTAL_ROLE = "CMR Pipe Laying User"


def _as_list(value):
	value = json.loads(value) if isinstance(value, str) else (value or [])
	return list(dict.fromkeys(str(entry).strip() for entry in value if str(entry).strip()))


def _entries(project="", user=""):
	"""Project assignments, oldest first (a User Permission limited to one doctype is not one)."""
	filters = {"allow": "Project"}
	if project:
		filters["for_value"] = project
	if user:
		filters["user"] = user
	rows = frappe.get_all(
		"User Permission", filters=filters, fields=["name", "user", "for_value", "creation", "applicable_for"],
		order_by="creation asc", limit_page_length=0,
	)
	return [row for row in rows if not row.applicable_for]


def _entry(name):
	row = frappe.db.get_value("User Permission", name, ["name", "user", "for_value", "allow", "applicable_for"], as_dict=True)
	if not row or row.allow != "Project" or row.applicable_for:
		frappe.throw("Project user entry not found")
	return row


def _project_names():
	return {row.name: row.project_name or row.name for row in frappe.get_all("Project", fields=["name", "project_name"], limit_page_length=0)}


def _full_names(users):
	users = sorted(set(users))
	if not users:
		return {}
	rows = frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"], limit_page_length=0)
	return {row.name: (row.full_name or row.name).strip() for row in rows}


def _eligible_users():
	"""Enabled field users. Admins always see every project, so they are never assigned."""
	names = frappe.get_all("Has Role", filters={"parenttype": "User", "role": PORTAL_ROLE}, pluck="parent", limit_page_length=0)
	names = sorted(set(names) - {"Administrator", "Guest"})
	if not names:
		return []
	rows = frappe.get_all("User", filters={"name": ["in", names], "enabled": 1}, fields=["name", "full_name"], order_by="full_name asc", limit_page_length=0)
	return [row for row in rows if not access.is_admin(row.name)]


def _note(user, text):
	frappe.get_doc("User", user).add_comment("Info", f"{text} by {frappe.utils.get_fullname()}")


def _require_project(project):
	if not project or not frappe.db.exists("Project", project):
		frappe.throw("Select a Project")


@frappe.whitelist()
def get_project_user_entries(search="", project=""):
	"""Every entry for the list page, by user name."""
	access.require_admin()
	rows = _entries(project)
	names, projects = _full_names(row.user for row in rows), _project_names()
	query = (search or "").strip().lower()
	records = []
	for row in rows:
		full_name, project_name = names.get(row.user, row.user), projects.get(row.for_value, row.for_value)
		if query and not any(query in text.lower() for text in (full_name, row.user, project_name, row.for_value)):
			continue
		records.append({
			"name": row.name, "user": row.user, "full_name": full_name, "project": row.for_value, "project_name": project_name,
			"added": str(row.creation)[:10], "is_admin": access.is_admin(row.user),
		})
	records.sort(key=lambda record: (record["full_name"].lower(), record["project_name"].lower()))
	return {"records": records, "total": len(records)}


@frappe.whitelist()
def get_project_user_options():
	"""Open projects and the users who can be assigned, each with the projects they already have."""
	access.require_admin()
	projects = frappe.get_all("Project", filters={"status": "Open"}, fields=["name", "project_name"], order_by="project_name asc", limit_page_length=0)
	labels = _project_names()
	assigned = {}
	for row in _entries():
		assigned.setdefault(row.user, []).append(row.for_value)
	users = []
	for user in _eligible_users():
		names = sorted(assigned.get(user.name, []), key=lambda name: labels.get(name, name).lower())
		users.append({
			"user": user.name, "full_name": (user.full_name or user.name).strip(),
			"projects": [{"name": name, "project_name": labels.get(name, name)} for name in names],
		})
	return {"projects": projects, "users": users}


@frappe.whitelist()
def add_project_users(project, users):
	"""Assign several users to one project: a separate entry per user (a user already on the project is skipped)."""
	access.require_admin()
	_require_project(project)
	names = _as_list(users)
	if not names:
		frappe.throw("Select at least one user")
	eligible = {user.name for user in _eligible_users()}
	refused = [name for name in names if name not in eligible]
	if refused:
		frappe.throw(f"These users cannot be assigned to a project: {', '.join(refused)}")
	have = {row.user for row in _entries(project)}
	label = _project_names().get(project, project)
	created, skipped = [], []
	for user in names:
		if user in have:
			skipped.append(user)
			continue
		frappe.get_doc({"doctype": "User Permission", "user": user, "allow": "Project", "for_value": project, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
		_note(user, f"Added to project {label}")
		created.append(user)
	access.clear_cache()
	return {"project": project, "project_name": label, "created": created, "skipped": skipped}


@frappe.whitelist()
def get_project_user(name):
	"""One entry for the edit form, with the user's other projects and the projects it can move to."""
	access.require_admin()
	row = _entry(name)
	labels = _project_names()
	others = [entry.for_value for entry in _entries(user=row.user) if entry.name != row.name]
	projects = frappe.get_all("Project", filters=[["status", "=", "Open"]], fields=["name", "project_name"], order_by="project_name asc", limit_page_length=0)
	if row.for_value not in {project.name for project in projects}:
		projects.append(frappe._dict(name=row.for_value, project_name=labels.get(row.for_value, row.for_value)))
	return {
		"name": row.name, "user": row.user, "full_name": _full_names([row.user]).get(row.user, row.user),
		"project": row.for_value, "project_name": labels.get(row.for_value, row.for_value),
		"other_projects": [labels.get(name, name) for name in others], "projects": projects,
	}


@frappe.whitelist()
def update_project_user(name, project):
	"""Move an entry to another project."""
	access.require_admin()
	row = _entry(name)
	_require_project(project)
	labels = _project_names()
	if project != row.for_value:
		if any(entry.user == row.user for entry in _entries(project)):
			frappe.throw(f"{_full_names([row.user]).get(row.user, row.user)} is already assigned to {labels.get(project, project)}")
		doc = frappe.get_doc("User Permission", name)
		doc.for_value = project
		doc.save(ignore_permissions=True)
		_note(row.user, f"Project changed from {labels.get(row.for_value, row.for_value)} to {labels.get(project, project)}")
		access.clear_cache()
	return {"name": name, "user": row.user, "project": project, "project_name": labels.get(project, project)}


@frappe.whitelist()
def delete_project_user(name):
	"""Remove an entry. A user left with no entry sees every project again."""
	access.require_admin()
	row = _entry(name)
	label = _project_names().get(row.for_value, row.for_value)
	frappe.delete_doc("User Permission", name, ignore_permissions=True, delete_permanently=True)
	_note(row.user, f"Removed from project {label}")
	access.clear_cache()
	return {"name": name, "deleted": True, "sees_all_projects": not _entries(user=row.user)}
