"""Push live updates only to people allowed to see them (never broadcast)."""

import frappe

CACHE_KEY = "fll_dashboard_viewers"


def _manager_users():
	users = frappe.cache().get_value(CACHE_KEY)
	if users is None:
		users = frappe.db.sql_list(
			"""select distinct hr.parent from `tabHas Role` hr
			join `tabUser` u on u.name = hr.parent
			where hr.parenttype = 'User' and hr.role in ('Live Location Manager', 'System Manager')
			and u.enabled = 1 and u.user_type = 'System User'"""
		)
		frappe.cache().set_value(CACHE_KEY, users, expires_in_sec=300)
	return users


def recipients_for(field_employee):
	users = set(_manager_users())
	users.add("Administrator")
	sup = frappe.db.get_value("Field Employee", field_employee, ["supervisor", "employee"], as_dict=True)
	if sup:
		if sup.supervisor:
			users.add(sup.supervisor)
		reports_to = frappe.db.get_value("Employee", sup.employee, "reports_to")
		if reports_to:
			u = frappe.db.get_value("Employee", reports_to, "user_id")
			if u:
				users.add(u)
	return users


def publish(event, payload, field_employee):
	for user in recipients_for(field_employee):
		frappe.publish_realtime(event, payload, user=user, after_commit=True)


def clear_cache():
	frappe.cache().delete_value(CACHE_KEY)
