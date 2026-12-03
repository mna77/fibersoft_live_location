from datetime import timedelta

import frappe
from frappe.utils import cint, now_datetime

from fibersoft_live_location.engine import realtime
from fibersoft_live_location.utils.common import get_settings

CRITICAL = {"GPS Offline", "GPS Disabled", "Fake GPS"}
INFO = {"Zone Entry", "Zone Exit", "Duty Auto Closed"}


def raise_alert(
	field_employee,
	alert_type,
	message,
	severity=None,
	latitude=None,
	longitude=None,
	reference_doctype=None,
	reference_name=None,
	dedupe=None,
	cooldown_minutes=None,
	alert_time=None,
):
	"""Create a Field Alert unless the same alert was raised within the cooldown."""
	s = get_settings()
	if not cint(s.enable_alerts):
		return None
	key = f"{field_employee}|{alert_type}|{dedupe or ''}"[:140]
	cooldown = cint(cooldown_minutes if cooldown_minutes is not None else s.alert_cooldown_minutes)
	if cooldown > 0 and frappe.db.exists(
		"Field Alert",
		{"dedupe_key": key, "alert_time": [">=", now_datetime() - timedelta(minutes=cooldown)]},
	):
		return None

	severity = severity or ("Critical" if alert_type in CRITICAL else "Info" if alert_type in INFO else "Warning")
	doc = frappe.get_doc(
		{
			"doctype": "Field Alert",
			"field_employee": field_employee,
			"alert_type": alert_type,
			"severity": severity,
			"alert_time": alert_time or now_datetime(),
			"status": "Open",
			"message": message,
			"latitude": latitude,
			"longitude": longitude,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"dedupe_key": key,
		}
	)
	doc.insert(ignore_permissions=True)
	_notify(doc, s)
	return doc.name


def _notify(doc, s):
	payload = {
		"name": doc.name,
		"field_employee": doc.field_employee,
		"employee_name": doc.employee_name,
		"alert_type": doc.alert_type,
		"severity": doc.severity,
		"message": doc.message,
		"alert_time": str(doc.alert_time),
		"latitude": doc.latitude,
		"longitude": doc.longitude,
	}
	realtime.publish("fll_alert", payload, doc.field_employee)

	users = set()
	if cint(s.notify_supervisor):
		sup = frappe.db.get_value("Field Employee", doc.field_employee, "supervisor")
		if sup:
			users.add(sup)
	if cint(s.notify_managers):
		users.update(
			frappe.db.sql_list(
				"""select distinct hr.parent from `tabHas Role` hr join `tabUser` u on u.name = hr.parent
				where hr.parenttype='User' and hr.role='Live Location Manager' and u.enabled=1"""
			)
		)
	for user in users:
		try:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"for_user": user,
					"type": "Alert",
					"document_type": "Field Alert",
					"document_name": doc.name,
					"subject": f"{doc.alert_type}: {doc.employee_name or doc.field_employee}",
					"email_content": doc.message,
				}
			).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Live Location: notification failed")
