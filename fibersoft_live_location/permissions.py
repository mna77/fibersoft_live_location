"""Row-level security.

* System Manager / Live Location Manager -> everything
* Live Location Supervisor               -> employees they supervise (Field Employee.supervisor,
                                            or Employee.reports_to = the supervisor's Employee) + self
* Anyone else                            -> only their own Field Employee records
"""

import frappe

FULL_ACCESS_ROLES = {"System Manager", "Live Location Manager"}
SUPERVISOR_ROLE = "Live Location Supervisor"


def get_scope(user=None):
	"""Return ("all", None) or ("some", [field employee names])."""
	user = user or frappe.session.user
	cache = getattr(frappe.local, "fll_scope_cache", None)
	if cache is None:
		cache = frappe.local.fll_scope_cache = {}
	if user in cache:
		return cache[user]

	roles = set(frappe.get_roles(user))
	if user == "Administrator" or roles & FULL_ACCESS_ROLES:
		result = ("all", None)
	else:
		names = set(frappe.get_all("Field Employee", filters={"user": user}, pluck="name"))
		if SUPERVISOR_ROLE in roles:
			names.update(frappe.get_all("Field Employee", filters={"supervisor": user}, pluck="name"))
			my_employee = frappe.db.get_value("Employee", {"user_id": user}, "name")
			if my_employee:
				reports = frappe.get_all("Employee", filters={"reports_to": my_employee}, pluck="name")
				if reports:
					names.update(
						frappe.get_all("Field Employee", filters={"employee": ["in", reports]}, pluck="name")
					)
		result = ("some", sorted(names))
	cache[user] = result
	return result


def allowed_employees(user=None):
	"""None means unrestricted, otherwise a list (possibly empty)."""
	kind, names = get_scope(user)
	return None if kind == "all" else names


def is_manager(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(frappe.get_roles(user)) & FULL_ACCESS_ROLES)


def can_view_dashboard(user=None):
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	return user == "Administrator" or bool(roles & (FULL_ACCESS_ROLES | {SUPERVISOR_ROLE}))


def check_dashboard_access():
	if not can_view_dashboard():
		frappe.throw(frappe._("You are not allowed to view live locations."), frappe.PermissionError)


def check_employee_access(field_employee, user=None):
	names = allowed_employees(user)
	if names is not None and field_employee not in names:
		frappe.throw(frappe._("You are not allowed to view this employee."), frappe.PermissionError)


def _condition(column, user):
	names = allowed_employees(user)
	if names is None:
		return ""
	if not names:
		return "1=0"
	return f"{column} in ({', '.join(frappe.db.escape(n) for n in names)})"


def field_employee_query(user=None):
	return _condition("`tabField Employee`.`name`", user)


def duty_session_query(user=None):
	return _condition("`tabDuty Session`.`field_employee`", user)


def location_log_query(user=None):
	return _condition("`tabLocation Log`.`field_employee`", user)


def customer_visit_query(user=None):
	return _condition("`tabCustomer Visit`.`field_employee`", user)


def visit_plan_query(user=None):
	return _condition("`tabVisit Plan`.`field_employee`", user)


def field_alert_query(user=None):
	return _condition("`tabField Alert`.`field_employee`", user)


def has_permission(doc, ptype=None, user=None):
	names = allowed_employees(user)
	if names is None:
		return True
	emp = doc.name if doc.doctype == "Field Employee" else doc.get("field_employee")
	if not emp:  # new unsaved document
		return True
	return emp in names
