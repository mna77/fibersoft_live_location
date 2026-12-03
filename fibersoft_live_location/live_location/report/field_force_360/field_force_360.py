# Copyright (c) 2026, Fibersoft and contributors
"""Field Force 360 — one report, ten views."""

from collections import defaultdict
from datetime import datetime, time

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate

from fibersoft_live_location.engine import analytics
from fibersoft_live_location.utils.common import get_settings, is_working_day

VIEWS = [
	"Live Employee Location",
	"Daily Movement History",
	"Employee Route History",
	"Customer Visit",
	"Attendance",
	"Distance Travelled",
	"Idle Time",
	"Territory Coverage",
	"Salesperson Performance",
	"GPS Tracking Compliance",
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	view = filters.get("view") or "Salesperson Performance"
	filters.to_date = getdate(filters.get("to_date"))
	filters.from_date = getdate(filters.get("from_date")) if filters.get("from_date") else add_days(filters.to_date, -6)
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date."))
	fn = {
		"Live Employee Location": live_location,
		"Daily Movement History": daily_movement,
		"Employee Route History": route_history,
		"Customer Visit": customer_visits,
		"Attendance": attendance,
		"Distance Travelled": distance,
		"Idle Time": idle_time,
		"Territory Coverage": coverage,
		"Salesperson Performance": performance,
		"GPS Tracking Compliance": compliance,
	}.get(view)
	if not fn:
		frappe.throw(_("Unknown view {0}").format(view))
	columns, data, chart, summary = fn(filters)
	return columns, data, None, chart, summary


# ----------------------------------------------------------------- helpers
def C(fieldname, label, fieldtype="Data", width=110, options=None):
	d = {"fieldname": fieldname, "label": _(label), "fieldtype": fieldtype, "width": width}
	if options:
		d["options"] = options
	if fieldtype in ("Percent", "Float"):
		d["precision"] = 1 if fieldtype == "Percent" else 2
	return d


EMP_COLS = [C("field_employee", "Employee", "Link", 120, "Field Employee"), C("employee_name", "Name", "Data", 160)]


def emp_names(f):
	return [e.name for e in analytics.get_employees(f.get("territory"), f.get("supervisor"), f.get("field_employee"), fields=["name"], include_disabled=True)]


def _in(names):
	return tuple(names) if names else ("__none__",)


def card(value, label, indicator="Blue", datatype="Data", currency=None):
	d = {"value": value, "label": _(label), "indicator": indicator, "datatype": datatype}
	if currency:
		d["currency"] = currency
	return d


def bar_chart(labels, datasets, kind="bar", colors=None, height=260):
	return {"data": {"labels": labels, "datasets": datasets}, "type": kind, "colors": colors or ["#2563eb", "#9333ea", "#16a34a", "#f59e0b"], "height": height}


def maplink(lat, lng):
	if not lat or not lng:
		return ""
	return f'<a href="https://www.google.com/maps?q={lat},{lng}" target="_blank">{_("Map")}</a>'


# ----------------------------------------------------------------- 1 live
def live_location(f):
	snap = analytics.live_snapshot(f.get("territory"), f.get("supervisor"))
	rows = [e for e in snap["employees"] if not f.get("field_employee") or e["field_employee"] == f.field_employee]
	data = []
	for e in rows:
		data.append({
			"field_employee": e["field_employee"], "employee_name": e["employee_name"], "status": e["live_status"],
			"territory": e.get("territory"), "last_location_time": e.get("last_location_time"),
			"minutes_since_seen": e.get("minutes_since_seen"), "latitude": e.get("last_latitude"), "longitude": e.get("last_longitude"),
			"accuracy": e.get("last_accuracy"), "speed": e.get("last_speed"), "battery": e.get("last_battery"),
			"network": e.get("last_network"), "current_customer": e.get("current_customer"), "distance_km": e.get("distance_km"),
			"visits": f"{e.get('visits_done', 0)}/{e.get('visits_planned') or e.get('visits_total') or 0}",
			"duty_start": e.get("duty_start"), "map": maplink(e.get("last_latitude"), e.get("last_longitude")),
		})
	cols = EMP_COLS + [
		C("status", "Status", "Data", 100), C("territory", "Territory", "Link", 120, "Territory"),
		C("last_location_time", "Last Location", "Datetime", 150), C("minutes_since_seen", "Min Since Seen", "Int", 100),
		C("current_customer", "At Customer", "Data", 150), C("distance_km", "Km Today", "Float", 85),
		C("visits", "Visits (done/plan)", "Data", 110), C("duty_start", "Duty Start", "Datetime", 150),
		C("speed", "Speed km/h", "Float", 85), C("accuracy", "Accuracy m", "Float", 85), C("battery", "Battery %", "Int", 80),
		C("network", "Network", "Data", 80), C("latitude", "Latitude", "Float", 100), C("longitude", "Longitude", "Float", 100),
		C("map", "Map", "Data", 60),
	]
	s = snap["summary"]
	summary = [
		card(s["active"], "On Duty", "Blue"), card(s["moving"], "Moving", "Green"), card(s["stationary"], "Stationary", "Blue"),
		card(s["on_visit"], "On Visit", "Purple"), card(s["on_break"], "On Break", "Orange"), card(s["offline"], "GPS Offline", "Red"),
		card(s["off_duty"], "Off Duty", "Grey"),
	]
	chart = {"data": {"labels": [_("Moving"), _("Stationary"), _("On Visit"), _("On Break"), _("Offline"), _("Off Duty")],
					  "datasets": [{"values": [s["moving"], s["stationary"], s["on_visit"], s["on_break"], s["offline"], s["off_duty"]]}]},
			 "type": "donut", "colors": ["#16a34a", "#2563eb", "#9333ea", "#f59e0b", "#dc2626", "#94a3b8"], "height": 240}
	return cols, data, chart, summary


# ----------------------------------------------------------------- 2 daily movement
def daily_movement(f):
	names = emp_names(f)
	rows = frappe.db.sql(
		"""select ds.name session, ds.session_date, ds.field_employee, ds.employee_name, ds.start_time, ds.end_time,
			ds.total_distance_km, ds.moving_minutes, ds.idle_minutes, ds.working_minutes, ds.break_minutes,
			ds.stops_count, ds.max_speed_kmh, ds.visits_count, ds.location_points, ds.status,
			(select min(recorded_at) from `tabLocation Log` l where l.duty_session = ds.name and l.is_valid=1) first_point,
			(select max(recorded_at) from `tabLocation Log` l where l.duty_session = ds.name and l.is_valid=1) last_point
		from `tabDuty Session` ds where ds.session_date between %s and %s and ds.field_employee in %s
		order by ds.session_date desc, ds.employee_name""",
		(f.from_date, f.to_date, _in(names)), as_dict=True,
	)
	for r in rows:
		r["stationary_minutes"] = max(0, flt(r.working_minutes) - flt(r.moving_minutes))
	cols = [C("session_date", "Date", "Date", 95)] + EMP_COLS + [
		C("start_time", "Duty Start", "Datetime", 145), C("end_time", "Duty End", "Datetime", 145),
		C("first_point", "First GPS", "Datetime", 145), C("last_point", "Last GPS", "Datetime", 145),
		C("total_distance_km", "Km", "Float", 75), C("moving_minutes", "Moving Min", "Float", 90),
		C("stationary_minutes", "Stationary Min", "Float", 100), C("idle_minutes", "Idle Min", "Float", 80),
		C("break_minutes", "Break Min", "Float", 80), C("stops_count", "Stops", "Int", 65), C("max_speed_kmh", "Max km/h", "Float", 80),
		C("visits_count", "Visits", "Int", 65), C("location_points", "GPS Points", "Int", 85), C("status", "Status", "Data", 90),
		C("session", "Duty Session", "Link", 140, "Duty Session"),
	]
	by_day = defaultdict(float)
	for r in rows:
		by_day[str(r.session_date)] += flt(r.total_distance_km)
	days = sorted(by_day)
	chart = bar_chart(days, [{"name": _("Km (team)"), "values": [round(by_day[d], 1) for d in days]}], "line")
	summary = [
		card(len(rows), "Duty Days"), card(round(sum(flt(r.total_distance_km) for r in rows), 1), "Total Km", "Green"),
		card(round(sum(flt(r.moving_minutes) for r in rows) / 60, 1), "Moving Hours", "Blue"),
		card(round(sum(flt(r.idle_minutes) for r in rows) / 60, 1), "Idle Hours", "Orange"),
		card(sum(cint(r.stops_count) for r in rows), "Stops", "Grey"),
	]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 3 route history
def route_history(f):
	cols = [
		C("recorded_at", "Time", "Datetime", 150), C("latitude", "Latitude", "Float", 100), C("longitude", "Longitude", "Float", 100),
		C("speed_kmh", "Speed km/h", "Float", 85), C("accuracy", "Accuracy m", "Float", 85), C("distance_m", "Step m", "Float", 75),
		C("cumulative_km", "Cumulative Km", "Float", 100), C("activity", "Activity", "Data", 85), C("battery", "Battery %", "Int", 75),
		C("network", "Network", "Data", 75), C("source", "Source", "Data", 85), C("is_valid", "Valid", "Check", 55),
		C("reject_reason", "Rejected Because", "Data", 120), C("duty_session", "Duty Session", "Link", 140, "Duty Session"),
		C("map", "Map", "Data", 55),
	]
	if not f.get("field_employee"):
		return cols, [], None, [card(_("Select an Employee"), "Route History needs one employee", "Orange")]
	from fibersoft_live_location.permissions import check_employee_access

	check_employee_access(f.field_employee)
	start, end = datetime.combine(f.from_date, time.min), datetime.combine(f.to_date, time.max)
	rows = frappe.db.sql(
		"""select recorded_at, latitude, longitude, speed_kmh, accuracy, distance_m, activity, battery, network, source,
		is_valid, reject_reason, duty_session from `tabLocation Log`
		where field_employee=%s and recorded_at between %s and %s order by recorded_at limit 20000""",
		(f.field_employee, start, end), as_dict=True,
	)
	cum = 0.0
	for r in rows:
		if cint(r.is_valid):
			cum += flt(r.distance_m)
		r["cumulative_km"] = round(cum / 1000, 3)
		r["map"] = maplink(r.latitude, r.longitude)
	step = max(1, len(rows) // 300)
	sample = [r for i, r in enumerate(rows) if i % step == 0 and cint(r.is_valid)]
	chart = bar_chart([str(r.recorded_at)[5:16] for r in sample], [{"name": _("Speed km/h"), "values": [flt(r.speed_kmh) for r in sample]}], "line") if sample else None
	valid = [r for r in rows if cint(r.is_valid)]
	summary = [
		card(len(rows), "GPS Points"), card(len(rows) - len(valid), "Rejected", "Red"), card(round(cum / 1000, 2), "Km", "Green"),
		card(round(sum(flt(r.accuracy) for r in valid) / len(valid), 1) if valid else 0, "Avg Accuracy m", "Blue"),
		card(round(max([flt(r.speed_kmh) for r in valid] or [0]), 1), "Max km/h", "Orange"),
	]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 4 visits
def customer_visits(f):
	names = emp_names(f)
	cond, vals = "", {"f": f.from_date, "t": f.to_date, "e": _in(names)}
	if f.get("customer"):
		cond = "and cv.customer = %(c)s"
		vals["c"] = f.customer
	rows = frappe.db.sql(
		f"""select cv.name visit, cv.visit_date, cv.field_employee, cv.employee_name, cv.party_type, cv.customer, cv.party_name,
			cv.territory, cv.status, cv.check_in_time, cv.check_out_time, cv.duration_minutes, cv.within_radius,
			cv.distance_from_customer_m, cv.purpose, cv.outcome, cv.order_amount, cv.collection_amount, cv.is_unplanned,
			cv.next_follow_up, cv.contact_person, cv.notes,
			(select count(*) from `tabCustomer Visit Photo` p where p.parent = cv.name) photos
		from `tabCustomer Visit` cv where cv.visit_date between %(f)s and %(t)s and cv.field_employee in %(e)s {cond}
		order by cv.check_in_time desc""",
		vals, as_dict=True,
	)
	cols = [C("visit_date", "Date", "Date", 95)] + EMP_COLS + [
		C("party_name", "Customer / Lead", "Data", 180), C("territory", "Territory", "Link", 110, "Territory"),
		C("status", "Status", "Data", 90), C("check_in_time", "Check-in", "Datetime", 145), C("check_out_time", "Check-out", "Datetime", 145),
		C("duration_minutes", "Minutes", "Float", 75), C("within_radius", "In Radius", "Check", 75),
		C("distance_from_customer_m", "Distance m", "Float", 85), C("purpose", "Purpose", "Data", 120), C("outcome", "Outcome", "Data", 130),
		C("order_amount", "Order", "Currency", 100), C("collection_amount", "Collection", "Currency", 100),
		C("is_unplanned", "Unplanned", "Check", 80), C("photos", "Photos", "Int", 65), C("next_follow_up", "Follow-up", "Date", 95),
		C("contact_person", "Met With", "Data", 110), C("notes", "Notes", "Data", 200), C("visit", "Visit", "Link", 130, "Customer Visit"),
	]
	per_emp = defaultdict(int)
	for r in rows:
		per_emp[r.employee_name or r.field_employee] += 1
	top = sorted(per_emp.items(), key=lambda x: -x[1])[:20]
	chart = bar_chart([t[0] for t in top], [{"name": _("Visits"), "values": [t[1] for t in top]}])
	completed = [r for r in rows if r.status == "Completed"]
	cur = frappe.db.get_default("currency")
	summary = [
		card(len(rows), "Visits"), card(len(completed), "Completed", "Green"),
		card(round(sum(flt(r.duration_minutes) for r in completed) / len(completed), 1) if completed else 0, "Avg Minutes", "Blue"),
		card(sum(flt(r.order_amount) for r in rows), "Orders", "Purple", "Currency", cur),
		card(sum(flt(r.collection_amount) for r in rows), "Collections", "Green", "Currency", cur),
		card(sum(1 for r in rows if not cint(r.within_radius) and r.distance_from_customer_m is not None), "Out of Radius", "Red"),
		card(sum(1 for r in rows if cint(r.is_unplanned)), "Unplanned", "Orange"),
	]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 5 attendance
def attendance(f):
	if date_diff(f.to_date, f.from_date) > 62:
		frappe.throw(_("Attendance view supports up to 62 days at a time."))
	s = get_settings()
	emps = analytics.get_employees(f.get("territory"), f.get("supervisor"), f.get("field_employee"), fields=["name", "employee_name", "employee"], include_disabled=True)
	names = [e.name for e in emps]
	sess = defaultdict(list)
	for r in frappe.db.sql(
		"""select field_employee, session_date, start_time, end_time, working_minutes, break_minutes, late_minutes, attendance_status, name
		from `tabDuty Session` where session_date between %s and %s and field_employee in %s order by start_time""",
		(f.from_date, f.to_date, _in(names)), as_dict=True,
	):
		sess[(r.field_employee, str(r.session_date))].append(r)
	leaves = set()
	if frappe.db.exists("DocType", "Leave Application"):
		emp_ids = [e.employee for e in emps]
		for la in frappe.get_all("Leave Application", filters={"employee": ["in", emp_ids or ["__none__"]], "status": "Approved", "docstatus": 1,
															   "from_date": ["<=", f.to_date], "to_date": [">=", f.from_date]}, fields=["employee", "from_date", "to_date"]):
			for i in range(date_diff(la.to_date, la.from_date) + 1):
				leaves.add((la.employee, str(add_days(la.from_date, i))))
	data = []
	counts = defaultdict(int)
	day_status = defaultdict(lambda: defaultdict(int))
	for e in emps:
		for i in range(date_diff(f.to_date, f.from_date) + 1):
			d = add_days(f.from_date, i)
			ds = str(d)
			ss = sess.get((e.name, ds))
			row = {"date": d, "field_employee": e.name, "employee_name": e.employee_name}
			if ss:
				row.update({
					"duty_start": ss[0].start_time, "duty_end": ss[-1].end_time,
					"working_hours": round(sum(flt(x.working_minutes) for x in ss) / 60, 2),
					"break_minutes": sum(flt(x.break_minutes) for x in ss), "late_minutes": cint(ss[0].late_minutes),
					"status": ss[-1].attendance_status or "Present", "sessions": len(ss), "duty_session": ss[0].name,
				})
			elif (e.employee, ds) in leaves:
				row["status"] = "On Leave"
			elif not is_working_day(d, s):
				row["status"] = "Weekly Off"
			elif d > getdate():
				continue
			else:
				row["status"] = "Absent"
			counts[row["status"]] += 1
			day_status[ds][row["status"]] += 1
			data.append(row)
	cols = [C("date", "Date", "Date", 95)] + EMP_COLS + [
		C("status", "Attendance", "Data", 100), C("duty_start", "Duty Start", "Datetime", 145), C("duty_end", "Duty End", "Datetime", 145),
		C("working_hours", "Working Hours", "Float", 105), C("break_minutes", "Break Min", "Float", 80), C("late_minutes", "Late Min", "Int", 75),
		C("sessions", "Sessions", "Int", 70), C("duty_session", "Duty Session", "Link", 140, "Duty Session"),
	]
	days = sorted(day_status)
	present_like = ("Present", "Late", "Half Day", "Short Day")
	chart = {"data": {"labels": days, "datasets": [
		{"name": _("Present"), "values": [sum(day_status[d][k] for k in present_like) for d in days]},
		{"name": _("Absent"), "values": [day_status[d]["Absent"] for d in days]},
		{"name": _("On Leave"), "values": [day_status[d]["On Leave"] for d in days]},
	]}, "type": "bar", "barOptions": {"stacked": 1}, "colors": ["#16a34a", "#dc2626", "#f59e0b"], "height": 250}
	worked = [r for r in data if r.get("working_hours")]
	summary = [
		card(sum(counts[k] for k in present_like), "Present Days", "Green"), card(counts["Late"], "Late", "Orange"),
		card(counts["Absent"], "Absent", "Red"), card(counts["On Leave"], "On Leave", "Blue"),
		card(counts["Half Day"] + counts["Short Day"], "Half / Short", "Orange"),
		card(round(sum(r["working_hours"] for r in worked) / len(worked), 1) if worked else 0, "Avg Hours", "Blue"),
	]
	return cols, data, chart, summary


# ----------------------------------------------------------------- 6 distance
def distance(f):
	rows = analytics.performance(f.from_date, f.to_date, f.get("territory"), f.get("supervisor"), f.get("field_employee"))
	names = [r.field_employee for r in rows]
	maxday = {r.field_employee: r for r in frappe.db.sql(
		"""select field_employee, max(km) max_km from (select field_employee, session_date, sum(total_distance_km) km
		from `tabDuty Session` where session_date between %s and %s and field_employee in %s group by field_employee, session_date) x
		group by field_employee""", (f.from_date, f.to_date, _in(names)), as_dict=True)}
	data = []
	for r in sorted(rows, key=lambda x: -x.distance_km):
		data.append({"field_employee": r.field_employee, "employee_name": r.employee_name, "territory": r.territory,
					 "days_present": r.days_present, "distance_km": r.distance_km,
					 "avg_km": round(r.distance_km / r.days_present, 2) if r.days_present else 0,
					 "max_day_km": round(flt((maxday.get(r.field_employee) or {}).get("max_km")), 2),
					 "completed_visits": r.completed_visits, "km_per_visit": r.km_per_visit, "allowance": r.allowance})
	cols = EMP_COLS + [
		C("territory", "Territory", "Link", 120, "Territory"), C("days_present", "Days", "Int", 65), C("distance_km", "Total Km", "Float", 90),
		C("avg_km", "Avg Km / Day", "Float", 100), C("max_day_km", "Max Day Km", "Float", 95), C("completed_visits", "Visits", "Int", 70),
		C("km_per_visit", "Km / Visit", "Float", 85), C("allowance", "Travel Allowance", "Currency", 120),
	]
	chart = bar_chart([d["employee_name"] for d in data[:20]], [{"name": _("Km"), "values": [d["distance_km"] for d in data[:20]]}], colors=["#0d9488"])
	summary = [card(round(sum(d["distance_km"] for d in data), 1), "Total Km", "Green"),
			   card(round(sum(d["avg_km"] for d in data) / len(data), 1) if data else 0, "Avg Km / Person-Day", "Blue"),
			   card(sum(d["allowance"] for d in data), "Allowance", "Purple", "Currency", frappe.db.get_default("currency"))]
	return cols, data, chart, summary


# ----------------------------------------------------------------- 7 idle
def idle_time(f):
	names = emp_names(f)
	rows = frappe.db.sql(
		"""select ds.name duty_session, ds.session_date, ds.field_employee, ds.employee_name, ds.working_minutes, ds.idle_minutes,
			ds.longest_idle_minutes, ds.stops_count, ds.break_minutes,
			(select count(*) from `tabField Alert` fa where fa.field_employee = ds.field_employee and fa.alert_type='Idle'
				and fa.reference_name = ds.name) idle_alerts
		from `tabDuty Session` ds where ds.session_date between %s and %s and ds.field_employee in %s
		order by ds.idle_minutes desc""",
		(f.from_date, f.to_date, _in(names)), as_dict=True,
	)
	for r in rows:
		r["idle_pct"] = round(100 * flt(r.idle_minutes) / flt(r.working_minutes), 1) if flt(r.working_minutes) else 0
	cols = [C("session_date", "Date", "Date", 95)] + EMP_COLS + [
		C("working_minutes", "Working Min", "Float", 95), C("idle_minutes", "Idle Min", "Float", 80), C("idle_pct", "Idle %", "Percent", 80),
		C("longest_idle_minutes", "Longest Idle", "Float", 95), C("stops_count", "Stops", "Int", 65), C("break_minutes", "Break Min", "Float", 80),
		C("idle_alerts", "Idle Alerts", "Int", 80), C("duty_session", "Duty Session", "Link", 140, "Duty Session"),
	]
	agg = defaultdict(lambda: [0.0, 0.0])
	for r in rows:
		agg[r.employee_name][0] += flt(r.idle_minutes)
		agg[r.employee_name][1] += flt(r.working_minutes)
	top = sorted(((k, round(100 * v[0] / v[1], 1) if v[1] else 0) for k, v in agg.items()), key=lambda x: -x[1])[:20]
	chart = bar_chart([t[0] for t in top], [{"name": _("Idle %"), "values": [t[1] for t in top]}], colors=["#ea580c"])
	tw = sum(flt(r.working_minutes) for r in rows)
	ti = sum(flt(r.idle_minutes) for r in rows)
	summary = [card(round(ti / 60, 1), "Idle Hours", "Orange"), card(round(100 * ti / tw, 1) if tw else 0, "Idle % of Work", "Red"),
			   card(sum(cint(r.idle_alerts) for r in rows), "Idle Alerts", "Orange"), card(round(max([flt(r.longest_idle_minutes) for r in rows] or [0])), "Longest Idle Min", "Red")]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 8 coverage
def coverage(f):
	rows = analytics.territory_coverage(f.from_date, f.to_date, f.get("territory"))
	for r in rows:
		r["coverage_pct"] = round(100 * cint(r.visited) / cint(r.customers), 1) if cint(r.customers) else 0
		r["gps_pct"] = round(100 * cint(r.with_gps) / cint(r.customers), 1) if cint(r.customers) else 0
		r["territory"] = r.territory or _("Not Set")
	cols = [
		C("territory", "Territory", "Link", 160, "Territory"), C("customers", "Customers", "Int", 90), C("with_gps", "With GPS", "Int", 85),
		C("gps_pct", "GPS %", "Percent", 75), C("visited", "Visited", "Int", 80), C("coverage_pct", "Coverage %", "Percent", 95),
		C("visits", "Visits", "Int", 70), C("employees", "Employees", "Int", 85), C("stale_30", "Not Visited 30d+", "Int", 120),
	]
	top = rows[:20]
	chart = bar_chart([r["territory"] for r in top], [{"name": _("Coverage %"), "values": [r["coverage_pct"] for r in top]},
													  {"name": _("GPS %"), "values": [r["gps_pct"] for r in top]}], colors=["#16a34a", "#2563eb"])
	tc = sum(cint(r.customers) for r in rows)
	tv = sum(cint(r.visited) for r in rows)
	summary = [card(tc, "Customers"), card(tv, "Visited", "Green"), card(round(100 * tv / tc, 1) if tc else 0, "Coverage %", "Green"),
			   card(sum(cint(r.with_gps) for r in rows), "With GPS", "Blue"), card(sum(cint(r.stale_30) for r in rows), "Not Visited 30d+", "Red")]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 9 performance
def performance(f):
	rows = analytics.performance(f.from_date, f.to_date, f.get("territory"), f.get("supervisor"), f.get("field_employee"))
	cols = [C("rank", "Rank", "Int", 55)] + EMP_COLS + [
		C("score", "Score", "Float", 70), C("territory", "Territory", "Link", 110, "Territory"),
		C("completed_visits", "Visits", "Int", 65), C("visit_target", "Visit Target", "Int", 90), C("visit_achievement", "Visit Achv %", "Percent", 95),
		C("unique_customers", "Customers", "Int", 85), C("plan_adherence", "Plan Adherence %", "Percent", 115), C("missed_visits", "Missed", "Int", 70),
		C("sales_amount", "Sales", "Currency", 110), C("sales_target", "Sales Target", "Currency", 110), C("sales_achievement", "Sales Achv %", "Percent", 95),
		C("order_amount", "Orders (Visits)", "Currency", 110), C("collection_amount", "Collections", "Currency", 105),
		C("conversion_pct", "Conversion %", "Percent", 95), C("distance_km", "Km", "Float", 70), C("working_hours", "Hours", "Float", 70),
		C("idle_pct", "Idle %", "Percent", 70), C("gps_compliance", "GPS %", "Percent", 70), C("days_present", "Days", "Int", 60),
		C("late_days", "Late Days", "Int", 75),
	]
	top = rows[:20]
	chart = bar_chart([r.employee_name for r in top], [{"name": _("Score"), "values": [r.score for r in top]},
													   {"name": _("Visit Achv %"), "values": [min(150, r.visit_achievement or 0) for r in top]}])
	cur = frappe.db.get_default("currency")
	summary = [card(rows[0].employee_name if rows else "-", "Top Performer", "Green"),
			   card(round(sum(r.score for r in rows) / len(rows), 1) if rows else 0, "Avg Score", "Blue"),
			   card(sum(r.completed_visits for r in rows), "Visits", "Purple"),
			   card(sum(r.sales_amount for r in rows), "Sales", "Green", "Currency", cur),
			   card(sum(r.collection_amount for r in rows), "Collections", "Green", "Currency", cur)]
	return cols, rows, chart, summary


# ----------------------------------------------------------------- 10 compliance
def compliance(f):
	names = emp_names(f)
	rows = analytics.performance(f.from_date, f.to_date, f.get("territory"), f.get("supervisor"), f.get("field_employee"))
	start, end = datetime.combine(f.from_date, time.min), datetime.combine(f.to_date, time.max)
	alerts = defaultdict(lambda: defaultdict(int))
	for r in frappe.db.sql(
		"""select field_employee, alert_type, count(*) n from `tabField Alert` where alert_time between %s and %s
		and field_employee in %s group by field_employee, alert_type""", (start, end, _in(names)), as_dict=True):
		alerts[r.field_employee][r.alert_type] = cint(r.n)
	acc = {r.field_employee: flt(r.a) for r in frappe.db.sql(
		"""select field_employee, avg(accuracy) a from `tabLocation Log` where recorded_at between %s and %s and is_valid=1
		and field_employee in %s group by field_employee""", (start, end, _in(names)), as_dict=True)}
	data = []
	for r in rows:
		a = alerts[r.field_employee]
		rej_pct = round(100 * r.rejected_points / r.points, 1) if r.points else 0
		score = r.gps_compliance - 5 * a["Fake GPS"] - 2 * a["GPS Disabled"] - 1 * a["GPS Offline"]
		grade = "A" if score >= 95 else "B" if score >= 85 else "C" if score >= 70 else "D" if r.days_present else "-"
		data.append({"field_employee": r.field_employee, "employee_name": r.employee_name, "days_present": r.days_present,
					 "working_hours": r.working_hours, "points": r.points, "rejected_points": r.rejected_points, "rejected_pct": rej_pct,
					 "gps_compliance": r.gps_compliance, "avg_accuracy": round(acc.get(r.field_employee, 0), 1),
					 "offline_alerts": a["GPS Offline"], "gps_disabled": a["GPS Disabled"], "fake_gps": a["Fake GPS"],
					 "low_battery": a["Low Battery"], "out_of_radius": r.out_of_radius, "grade": grade})
	data.sort(key=lambda x: x["gps_compliance"])
	cols = EMP_COLS + [
		C("grade", "Grade", "Data", 60), C("gps_compliance", "GPS Coverage %", "Percent", 110), C("days_present", "Days", "Int", 60),
		C("working_hours", "Hours", "Float", 70), C("points", "GPS Points", "Int", 85), C("rejected_points", "Rejected", "Int", 80),
		C("rejected_pct", "Rejected %", "Percent", 85), C("avg_accuracy", "Avg Accuracy m", "Float", 110),
		C("offline_alerts", "Offline Alerts", "Int", 100), C("gps_disabled", "GPS Switched Off", "Int", 115),
		C("fake_gps", "Fake GPS", "Int", 75), C("low_battery", "Low Battery", "Int", 90), C("out_of_radius", "Out-of-Radius Check-ins", "Int", 150),
	]
	chart = bar_chart([d["employee_name"] for d in data[:20]], [{"name": _("GPS Coverage %"), "values": [d["gps_compliance"] for d in data[:20]]}], colors=["#16a34a"])
	active = [d for d in data if d["days_present"]]
	summary = [card(round(sum(d["gps_compliance"] for d in active) / len(active), 1) if active else 0, "Avg GPS Coverage %", "Green"),
			   card(sum(d["offline_alerts"] for d in data), "Offline Alerts", "Red"), card(sum(d["fake_gps"] for d in data), "Fake GPS", "Red"),
			   card(sum(d["gps_disabled"] for d in data), "GPS Switched Off", "Orange"), card(sum(1 for d in active if d["grade"] in ("C", "D")), "Need Attention", "Orange")]
	return cols, data, chart, summary
