"""Duty sessions: start/end duty, breaks, totals, attendance."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime

from fibersoft_live_location.engine import realtime
from fibersoft_live_location.utils.common import (
	STOP_RADIUS_M,
	get_settings,
	is_working_day,
	time_to_minutes,
	to_system_datetime,
)
from fibersoft_live_location.utils.geo import detect_stops, overlap_minutes

ACTIVE = ("Active", "On Break")


def get_active_session(field_employee):
	return frappe.db.get_value(
		"Duty Session",
		{"field_employee": field_employee, "status": ["in", ACTIVE]},
		"name",
		order_by="start_time desc",
	)


def session_for_time(field_employee, ts, cache=None):
	"""Duty Session that covers timestamp ts (used to attach late-synced points)."""
	key = (field_employee, ts.date())
	if cache is not None and key in cache:
		sessions = cache[key]
	else:
		sessions = frappe.db.sql(
			"""select name, start_time, end_time from `tabDuty Session`
			where field_employee=%s and start_time <= %s
			and (end_time is null or end_time >= %s)
			and start_time >= %s
			order by start_time""",
			(field_employee, ts + timedelta(days=1), ts - timedelta(days=1), ts - timedelta(days=2)),
			as_dict=True,
		)
		if cache is not None:
			cache[key] = sessions
	for s in sessions:
		if s.start_time <= ts and (s.end_time is None or ts <= s.end_time + timedelta(minutes=2)):
			return s.name
	return None


def _set_employee_status(field_employee, **values):
	frappe.db.set_value("Field Employee", field_employee, values, update_modified=False)
	realtime.publish("fll_status", {"field_employee": field_employee, **{k: str(v) if v is not None else None for k, v in values.items()}}, field_employee)


def start_duty(field_employee, client_time=None, latitude=None, longitude=None, accuracy=None, battery=None, remarks=None, client_uuid=None):
	if client_uuid:
		existing = frappe.db.get_value("Duty Session", {"client_uuid": client_uuid}, "name")
		if existing:
			return frappe.get_doc("Duty Session", existing)
	active = get_active_session(field_employee)
	if active:
		return frappe.get_doc("Duty Session", active)

	s = get_settings()
	ts = to_system_datetime(client_time)
	late = 0
	if is_working_day(ts, s):
		start_m = ts.hour * 60 + ts.minute
		allowed = time_to_minutes(s.work_start_time) + cint(s.late_grace_minutes)
		if start_m > allowed:
			late = int(start_m - time_to_minutes(s.work_start_time))

	doc = frappe.get_doc(
		{
			"doctype": "Duty Session",
			"field_employee": field_employee,
			"session_date": ts.date(),
			"status": "Active",
			"start_time": ts,
			"start_latitude": latitude,
			"start_longitude": longitude,
			"start_battery": battery,
			"start_remarks": remarks,
			"late_minutes": late,
			"client_uuid": client_uuid or None,
			"last_point_time": ts,
		}
	)
	doc.insert(ignore_permissions=True)
	_set_employee_status(field_employee, current_status="On Duty", current_session=doc.name, current_visit=None, last_ping=now_datetime())
	_employee_checkin(field_employee, ts, "IN", latitude, longitude)
	return doc


def end_duty(field_employee, client_time=None, latitude=None, longitude=None, battery=None, remarks=None, session=None, auto=False):
	name = session or get_active_session(field_employee)
	if not name:
		return None
	doc = frappe.get_doc("Duty Session", name)
	if doc.status not in ACTIVE:
		return doc
	ts = to_system_datetime(client_time) if client_time else now_datetime()
	if ts < doc.start_time:
		ts = doc.start_time
	for b in doc.breaks:
		if not b.break_end:
			b.break_end = ts
			b.minutes = flt((get_datetime(b.break_end) - get_datetime(b.break_start)).total_seconds() / 60, 1)

	# close an open visit
	open_visit = frappe.db.get_value(
		"Customer Visit", {"field_employee": field_employee, "status": "Checked In"}, "name"
	)
	if open_visit:
		from fibersoft_live_location.engine.visits import check_out

		check_out(field_employee, open_visit, client_time=ts, notes_append=_("Auto checked-out at duty end."))

	doc.end_time = ts
	doc.end_latitude = latitude
	doc.end_longitude = longitude
	doc.end_battery = battery
	doc.end_remarks = remarks
	doc.status = "Auto Closed" if auto else "Completed"
	doc.save(ignore_permissions=True)
	from fibersoft_live_location.engine.ingest import rebuild_session_distances

	rebuild_session_distances(doc.name)
	recompute_session(doc.name, final=True)
	_set_employee_status(field_employee, current_status="Off Duty", current_session=None, current_visit=None)
	_employee_checkin(field_employee, ts, "OUT", latitude, longitude)
	return frappe.get_doc("Duty Session", doc.name)


def start_break(field_employee, client_time=None, break_type=None, latitude=None, longitude=None, client_uuid=None):
	name = get_active_session(field_employee)
	if not name:
		frappe.throw(_("Start duty before taking a break."))
	doc = frappe.get_doc("Duty Session", name)
	if client_uuid and any(b.client_uuid == client_uuid for b in doc.breaks):
		return doc
	if any(not b.break_end for b in doc.breaks):
		return doc
	ts = to_system_datetime(client_time)
	doc.append(
		"breaks",
		{
			"break_type": break_type or "Break",
			"break_start": max(ts, doc.start_time),
			"latitude": latitude,
			"longitude": longitude,
			"client_uuid": client_uuid,
		},
	)
	doc.status = "On Break"
	doc.save(ignore_permissions=True)
	_set_employee_status(field_employee, current_status="On Break")
	return doc


def end_break(field_employee, client_time=None, client_uuid=None):
	name = get_active_session(field_employee)
	if not name:
		return None
	doc = frappe.get_doc("Duty Session", name)
	ts = to_system_datetime(client_time)
	changed = False
	for b in doc.breaks:
		if not b.break_end:
			b.break_end = max(ts, get_datetime(b.break_start))
			b.minutes = flt((get_datetime(b.break_end) - get_datetime(b.break_start)).total_seconds() / 60, 1)
			changed = True
	if changed or doc.status == "On Break":
		doc.status = "Active"
		doc.save(ignore_permissions=True)
	visit = frappe.db.get_value("Field Employee", field_employee, "current_visit")
	_set_employee_status(field_employee, current_status="On Visit" if visit else "On Duty")
	return doc


# ----------------------------------------------------------------- totals
def _intervals(rows, start_key, end_key, default_end):
	out = []
	for r in rows:
		s = get_datetime(r.get(start_key)) if r.get(start_key) else None
		e = get_datetime(r.get(end_key)) if r.get(end_key) else default_end
		if s and e and e > s:
			out.append((s, e))
	return out


def compute_session_metrics(doc, s=None, points=None):
	"""Return dict of computed totals for a Duty Session document (does not save)."""
	s = s or get_settings()
	end = get_datetime(doc.end_time) if doc.end_time else now_datetime()
	start = get_datetime(doc.start_time)
	if points is None:
		points = frappe.db.sql(
			"""select recorded_at as t, latitude as lat, longitude as lng, distance_m, speed_kmh, is_valid
			from `tabLocation Log` where duty_session=%s order by recorded_at""",
			doc.name,
			as_dict=True,
		)
	valid = [p for p in points if cint(p.is_valid)]
	breaks = _intervals([b.as_dict() for b in doc.breaks], "break_start", "break_end", end)
	break_minutes = sum((e - s_).total_seconds() / 60 for s_, e in breaks)
	total_minutes = max(0.0, (end - start).total_seconds() / 60)
	working = max(0.0, total_minutes - break_minutes)

	visits = frappe.db.sql(
		"""select check_in_time, check_out_time from `tabCustomer Visit`
		where field_employee=%s and status != 'Cancelled' and check_in_time between %s and %s""",
		(doc.field_employee, start, end),
		as_dict=True,
	)
	visit_iv = _intervals(visits, "check_in_time", "check_out_time", end)

	stops = detect_stops(valid, radius_m=STOP_RADIUS_M, min_minutes=cint(s.stop_minutes) or 5)
	idle_total, longest = 0.0, 0.0
	for st in stops:
		excluded = sum(overlap_minutes(st["start"], st["end"], a, b) for a, b in visit_iv + breaks)
		remaining = st["minutes"] - excluded
		if remaining >= cint(s.idle_minutes):
			idle_total += remaining
			longest = max(longest, remaining)

	moving = 0.0
	for a, b in zip(valid, valid[1:]):
		gap = (b.t - a.t).total_seconds() / 60
		if 0 < gap <= 10 and flt(b.distance_m) > 0:
			moving += gap

	# GPS compliance = share of 5-minute working buckets (outside breaks) that received a point
	bucket = 5
	times = sorted(p.t for p in points)
	covered = total_buckets = 0
	cursor = start
	ti = 0
	while cursor < end:
		nxt = min(cursor + timedelta(minutes=bucket), end)
		in_break = any(bs <= cursor and nxt <= be for bs, be in breaks)
		while ti < len(times) and times[ti] < cursor:
			ti += 1
		if not in_break and (nxt - cursor).total_seconds() >= 120:
			total_buckets += 1
			if ti < len(times) and times[ti] < nxt:
				covered += 1
		cursor = nxt
	compliance = round(100.0 * covered / total_buckets, 1) if total_buckets else (100.0 if points else 0.0)

	hours = working / 60.0
	if hours < flt(s.half_day_hours):
		att = "Short Day"
	elif hours < flt(s.full_day_hours):
		att = "Half Day"
	elif cint(doc.late_minutes) > 0:
		att = "Late"
	else:
		att = "Present"

	max_speed = max([flt(p.speed_kmh) for p in valid if flt(p.speed_kmh) <= flt(s.max_speed_kmh)] or [0])
	return {
		"total_distance_km": round(sum(flt(p.distance_m) for p in valid) / 1000.0, 3),
		"location_points": len(points),
		"rejected_points": len(points) - len(valid),
		"working_minutes": round(working),
		"break_minutes": round(break_minutes),
		"moving_minutes": round(moving),
		"idle_minutes": round(idle_total),
		"longest_idle_minutes": round(longest),
		"stops_count": len(stops),
		"visits_count": len(visits),
		"max_speed_kmh": round(max_speed, 1),
		"gps_compliance": compliance,
		"attendance_status": att,
		"_stops": stops,
	}


def recompute_session(name, final=False):
	doc = frappe.get_doc("Duty Session", name)
	m = compute_session_metrics(doc)
	m.pop("_stops", None)
	doc.db_set(m, update_modified=final)
	return m


def _employee_checkin(field_employee, ts, log_type, latitude=None, longitude=None):
	s = get_settings()
	if not cint(s.create_employee_checkin) or not frappe.db.table_exists("Employee Checkin"):
		return
	try:
		employee = frappe.db.get_value("Field Employee", field_employee, "employee")
		values = {
			"doctype": "Employee Checkin",
			"employee": employee,
			"time": ts,
			"log_type": log_type,
			"device_id": "Live Location App",
		}
		meta = frappe.get_meta("Employee Checkin")
		if latitude and meta.has_field("latitude"):
			values["latitude"] = latitude
			values["longitude"] = longitude
		frappe.get_doc(values).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Live Location: Employee Checkin failed")


def auto_close_stale_sessions():
	s = get_settings()
	hours = cint(s.auto_close_after_hours) or 16
	cutoff = now_datetime() - timedelta(hours=hours)
	for row in frappe.get_all(
		"Duty Session",
		filters={"status": ["in", ACTIVE], "start_time": ["<", cutoff]},
		fields=["name", "field_employee", "last_point_time", "start_time"],
	):
		end_at = get_datetime(row.last_point_time) if row.last_point_time else get_datetime(row.start_time)
		end_duty(row.field_employee, client_time=end_at, session=row.name, auto=True, remarks=_("Closed automatically"))
		from fibersoft_live_location.engine.alerts import raise_alert

		raise_alert(
			row.field_employee,
			"Duty Auto Closed",
			_("Duty was not ended on the phone and was closed automatically at the last GPS point."),
			reference_doctype="Duty Session",
			reference_name=row.name,
			dedupe=row.name,
		)


def today_sessions_recompute():
	for name in frappe.get_all(
		"Duty Session", filters={"session_date": getdate(), "status": ["in", ACTIVE]}, pluck="name"
	):
		recompute_session(name)
