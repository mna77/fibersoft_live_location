"""Scheduled jobs."""

from datetime import datetime, time, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime

from fibersoft_live_location.engine.alerts import raise_alert
from fibersoft_live_location.utils.common import STOP_RADIUS_M, get_settings, is_working_day, time_to_minutes
from fibersoft_live_location.utils.geo import haversine


def _safe(fn, *args):
	try:
		fn(*args)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Live Location: {fn.__name__} failed")


def every_five_minutes():
	if not frappe.db.exists("DocType", "Field Employee"):
		return
	s = get_settings()
	_safe(check_offline_and_idle, s)
	_safe(check_late_start, s)
	_safe(check_long_visits, s)
	from fibersoft_live_location.engine.session import auto_close_stale_sessions, today_sessions_recompute

	_safe(auto_close_stale_sessions)
	_safe(today_sessions_recompute)


def check_offline_and_idle(s):
	now = now_datetime()
	offline_cut = now - timedelta(minutes=cint(s.offline_minutes) or 15)
	idle_min = cint(s.idle_minutes) or 25
	for fe in frappe.get_all(
		"Field Employee",
		filters={"tracking_enabled": 1, "current_status": ["!=", "Off Duty"]},
		fields=["name", "employee_name", "current_status", "current_session", "last_ping", "last_latitude", "last_longitude"],
	):
		last_ping = get_datetime(fe.last_ping) if fe.last_ping else None
		if not last_ping or last_ping < offline_cut:
			mins = int((now - last_ping).total_seconds() / 60) if last_ping else None
			raise_alert(
				fe.name, "GPS Offline",
				_("No GPS from {0} for {1} minutes. Phone may be off, without internet, or tracking was stopped.").format(
					fe.employee_name or fe.name, mins if mins is not None else "?"),
				latitude=fe.last_latitude, longitude=fe.last_longitude,
				reference_doctype="Duty Session", reference_name=fe.current_session, dedupe=fe.current_session,
			)
			continue
		if fe.current_status != "On Duty":
			continue
		since = now - timedelta(minutes=idle_min + 5)
		pts = frappe.db.sql(
			"""select recorded_at t, latitude lat, longitude lng from `tabLocation Log`
			where field_employee=%s and is_valid=1 and recorded_at >= %s order by recorded_at""",
			(fe.name, since), as_dict=True,
		)
		if len(pts) < 2:
			continue
		last = pts[-1]
		window = [p for p in pts if p.t >= last.t - timedelta(minutes=idle_min)]
		if (last.t - window[0].t) < timedelta(minutes=idle_min - 1):
			continue
		if all(haversine(p.lat, p.lng, last.lat, last.lng) <= STOP_RADIUS_M for p in window):
			raise_alert(
				fe.name, "Idle",
				_("{0} has been stationary for {1}+ minutes without a customer check-in or break.").format(fe.employee_name or fe.name, idle_min),
				latitude=last.lat, longitude=last.lng, reference_doctype="Duty Session", reference_name=fe.current_session,
				dedupe=f"{fe.current_session}-{round(last.lat, 3)},{round(last.lng, 3)}",
			)


def _on_leave_or_holiday(employee, date):
	try:
		from erpnext.setup.doctype.employee.employee import is_holiday

		if is_holiday(employee, date, raise_exception=False):
			return True
	except Exception:
		pass
	if frappe.db.exists("DocType", "Leave Application"):
		if frappe.db.exists("Leave Application", {"employee": employee, "status": "Approved", "docstatus": 1, "from_date": ["<=", date], "to_date": [">=", date]}):
			return True
	return False


def check_late_start(s):
	now = now_datetime()
	today = getdate()
	if not is_working_day(today, s):
		return
	mins = now.hour * 60 + now.minute
	start = time_to_minutes(s.work_start_time) + cint(s.late_grace_minutes)
	if not (start <= mins <= time_to_minutes(s.work_end_time)):
		return
	with_session = set(frappe.get_all("Duty Session", filters={"session_date": today}, pluck="field_employee"))
	for fe in frappe.get_all("Field Employee", filters={"tracking_enabled": 1}, fields=["name", "employee", "employee_name"]):
		if fe.name in with_session or _on_leave_or_holiday(fe.employee, today):
			continue
		raise_alert(
			fe.name, "Late Duty Start",
			_("{0} has not started duty yet (work starts at {1}).").format(fe.employee_name or fe.name, str(s.work_start_time)[:5]),
			dedupe=str(today), cooldown_minutes=24 * 60,
		)


def check_long_visits(s):
	limit = cint(s.long_visit_minutes) or 90
	cut = now_datetime() - timedelta(minutes=limit)
	for v in frappe.get_all(
		"Customer Visit", filters={"status": "Checked In", "check_in_time": ["<", cut]},
		fields=["name", "field_employee", "employee_name", "party_name", "check_in_time", "check_in_latitude", "check_in_longitude"],
	):
		raise_alert(
			v.field_employee, "Long Visit",
			_("{0} has been checked in at {1} for more than {2} minutes.").format(v.employee_name or v.field_employee, v.party_name, limit),
			latitude=v.check_in_latitude, longitude=v.check_in_longitude, reference_doctype="Customer Visit",
			reference_name=v.name, dedupe=v.name, cooldown_minutes=24 * 60,
		)


def end_of_day():
	from fibersoft_live_location.engine.planner import mark_missed
	from fibersoft_live_location.engine.session import auto_close_stale_sessions

	_safe(mark_missed, getdate())
	_safe(auto_close_stale_sessions)


def purge_old_locations():
	s = get_settings()
	days = cint(s.location_retention_days)
	if days <= 0:
		return
	cutoff = datetime.combine(add_days(getdate(), -days), time.min)
	while True:
		names = frappe.db.sql_list("select name from `tabLocation Log` where recorded_at < %s limit 10000", cutoff)
		if not names:
			break
		frappe.db.sql("delete from `tabLocation Log` where name in %s", (tuple(names),))
		frappe.db.commit()
