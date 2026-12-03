"""Read-side analytics used by the live dashboard and the Field Force 360 report."""

import statistics
from collections import defaultdict
from datetime import datetime, time, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, get_datetime, getdate, now_datetime

from fibersoft_live_location.engine.ingest import LIVE_FIELDS, classify_status
from fibersoft_live_location.permissions import allowed_employees
from fibersoft_live_location.utils.common import STOP_RADIUS_M, get_settings, is_working_day
from fibersoft_live_location.utils.geo import detect_stops, simplify


# ----------------------------------------------------------------- helpers
def employee_filters(territory=None, supervisor=None, field_employee=None, include_disabled=False):
	filters = {}
	if not include_disabled:
		filters["tracking_enabled"] = 1
	allowed = allowed_employees()
	names = None
	if allowed is not None:
		names = set(allowed)
	if field_employee:
		names = {field_employee} if names is None else names & {field_employee}
	if names is not None:
		filters["name"] = ["in", list(names) or ["__none__"]]
	if territory:
		from fibersoft_live_location.engine.planner import _territory_with_children

		filters["territory"] = ["in", _territory_with_children(territory)]
	if supervisor:
		filters["supervisor"] = supervisor
	return filters


def get_employees(territory=None, supervisor=None, field_employee=None, fields=None, include_disabled=False):
	return frappe.get_all(
		"Field Employee",
		filters=employee_filters(territory, supervisor, field_employee, include_disabled),
		fields=fields or LIVE_FIELDS,
		order_by="employee_name asc",
	)


def day_bounds(d):
	d = getdate(d)
	return datetime.combine(d, time.min), datetime.combine(d, time.max)


def _in(names):
	return tuple(names) if names else ("__none__",)


def _iso(v):
	return v.isoformat(sep=" ") if hasattr(v, "isoformat") else v


# ----------------------------------------------------------------- live
def live_snapshot(territory=None, supervisor=None):
	s = get_settings()
	now = now_datetime()
	today = getdate()
	emps = get_employees(territory, supervisor)
	names = [e.name for e in emps]
	sess = defaultdict(lambda: {"km": 0.0, "work": 0.0, "start": None})
	for r in frappe.db.sql(
		"""select field_employee, sum(total_distance_km) km, sum(working_minutes) work, min(start_time) start
		from `tabDuty Session` where session_date=%s and field_employee in %s group by field_employee""",
		(today, _in(names)), as_dict=True,
	):
		sess[r.field_employee] = {"km": flt(r.km), "work": flt(r.work), "start": r.start}
	visits = defaultdict(lambda: {"done": 0, "total": 0})
	for r in frappe.db.sql(
		"""select field_employee, count(*) total, sum(status='Completed') done from `tabCustomer Visit`
		where visit_date=%s and status != 'Cancelled' and field_employee in %s group by field_employee""",
		(today, _in(names)), as_dict=True,
	):
		visits[r.field_employee] = {"done": cint(r.done), "total": cint(r.total)}
	planned = defaultdict(int)
	for r in frappe.db.sql(
		"""select vp.field_employee, count(vpi.name) n from `tabVisit Plan` vp
		join `tabVisit Plan Item` vpi on vpi.parent = vp.name and vpi.parenttype='Visit Plan'
		where vp.plan_date=%s and vp.status != 'Cancelled' and vp.field_employee in %s group by vp.field_employee""",
		(today, _in(names)), as_dict=True,
	):
		planned[r.field_employee] = cint(r.n)
	open_visits = {
		r.field_employee: r.party_name
		for r in frappe.get_all("Customer Visit", filters={"status": "Checked In", "field_employee": ["in", names or ["__none__"]]}, fields=["field_employee", "party_name"])
	}
	alerts_open = defaultdict(int)
	for r in frappe.db.sql(
		"""select field_employee, count(*) n from `tabField Alert` where status='Open' and alert_time >= %s
		and field_employee in %s group by field_employee""",
		(datetime.combine(today, time.min), _in(names)), as_dict=True,
	):
		alerts_open[r.field_employee] = cint(r.n)

	out = []
	kpi = defaultdict(int)
	kpi_float = defaultdict(float)
	for e in emps:
		st = classify_status(e, s, now)
		row = {k: _iso(v) for k, v in e.items()}
		row["field_employee"] = e.name
		row["live_status"] = st
		row["distance_km"] = round(sess[e.name]["km"], 2)
		row["working_minutes"] = sess[e.name]["work"]
		if sess[e.name]["start"]:
			row["duty_start"] = _iso(sess[e.name]["start"])
			if e.current_session and e.current_status != "Off Duty":
				row["working_minutes"] = round((now - get_datetime(sess[e.name]["start"])).total_seconds() / 60)
		row["visits_done"] = visits[e.name]["done"]
		row["visits_total"] = visits[e.name]["total"]
		row["visits_planned"] = planned[e.name]
		row["current_customer"] = open_visits.get(e.name)
		row["open_alerts"] = alerts_open[e.name]
		row["minutes_since_seen"] = round((now - get_datetime(e.last_ping)).total_seconds() / 60) if e.last_ping else None
		out.append(row)
		kpi["total"] += 1
		kpi[st] += 1
		if st != "Off Duty":
			kpi["active"] += 1
		kpi_float["distance_km"] += row["distance_km"]
		kpi["visits_done"] += row["visits_done"]
		kpi["visits_total"] += row["visits_total"]
		kpi["visits_planned"] += row["visits_planned"]
		kpi["open_alerts"] += row["open_alerts"]
		if row["working_minutes"]:
			kpi_float["work_minutes"] += flt(row["working_minutes"])
			kpi["worked"] += 1
	summary = {
		"total": kpi["total"],
		"active": kpi["active"],
		"moving": kpi["Moving"],
		"stationary": kpi["Stationary"],
		"on_visit": kpi["On Visit"],
		"on_break": kpi["On Break"],
		"offline": kpi["Offline"],
		"off_duty": kpi["Off Duty"],
		"distance_km": round(kpi_float["distance_km"], 1),
		"visits_done": kpi["visits_done"],
		"visits_total": kpi["visits_total"],
		"visits_planned": kpi["visits_planned"],
		"open_alerts": kpi["open_alerts"],
		"avg_hours": round(kpi_float["work_minutes"] / kpi["worked"] / 60, 1) if kpi["worked"] else 0,
	}
	return {"employees": out, "summary": summary, "server_time": _iso(now)}


# ----------------------------------------------------------------- route / playback
def route(field_employee, date=None, max_points=4000):
	s = get_settings()
	date = getdate(date)
	start, end = day_bounds(date)
	pts = frappe.db.sql(
		"""select recorded_at t, latitude lat, longitude lng, speed_kmh spd, accuracy acc, distance_m d,
		battery bat, activity act, source src
		from `tabLocation Log` where field_employee=%s and is_valid=1 and recorded_at between %s and %s
		order by recorded_at""",
		(field_employee, start, end), as_dict=True,
	)
	rejected = frappe.db.count("Location Log", {"field_employee": field_employee, "is_valid": 0, "recorded_at": ["between", [start, end]]})
	stops = detect_stops(pts, radius_m=STOP_RADIUS_M, min_minutes=cint(s.stop_minutes) or 5)
	display = pts
	if len(pts) > max_points:
		display = simplify(pts, tolerance_m=10, key=lambda p: (p.lat, p.lng))
		if len(display) > max_points:
			step = len(display) / max_points
			display = [display[int(i * step)] for i in range(max_points)] + [display[-1]]
	visits = frappe.get_all(
		"Customer Visit",
		filters={"field_employee": field_employee, "visit_date": date, "status": ["!=", "Cancelled"]},
		fields=["name", "party_name", "customer", "status", "check_in_time", "check_out_time", "check_in_latitude",
				"check_in_longitude", "duration_minutes", "within_radius", "distance_from_customer_m", "outcome",
				"order_amount", "collection_amount", "is_unplanned"],
		order_by="check_in_time",
	)
	sessions = frappe.get_all(
		"Duty Session",
		filters={"field_employee": field_employee, "session_date": date},
		fields=["name", "status", "start_time", "end_time", "total_distance_km", "working_minutes", "break_minutes",
				"idle_minutes", "moving_minutes", "gps_compliance", "attendance_status", "late_minutes",
				"start_latitude", "start_longitude", "end_latitude", "end_longitude", "max_speed_kmh"],
		order_by="start_time",
	)
	breaks = []
	for sname in [x.name for x in sessions]:
		breaks += frappe.get_all("Duty Break", filters={"parent": sname, "parenttype": "Duty Session"},
								 fields=["break_type", "break_start", "break_end", "minutes", "latitude", "longitude"], order_by="idx")
	# mark idle stops (outside visits & breaks)
	from fibersoft_live_location.utils.geo import overlap_minutes

	busy = [(get_datetime(v.check_in_time), get_datetime(v.check_out_time) if v.check_out_time else end) for v in visits if v.check_in_time]
	busy += [(get_datetime(b.break_start), get_datetime(b.break_end) if b.break_end else end) for b in breaks if b.break_start]
	for st in stops:
		excl = sum(overlap_minutes(st["start"], st["end"], a, b) for a, b in busy)
		st["idle"] = (st["minutes"] - excl) >= cint(s.idle_minutes)
		st["start"], st["end"] = _iso(st["start"]), _iso(st["end"])
	plan = frappe.db.get_value("Visit Plan", {"field_employee": field_employee, "plan_date": date, "status": ["!=", "Cancelled"]}, "name")
	plan_items = []
	if plan:
		plan_items = frappe.get_all("Visit Plan Item", filters={"parent": plan, "parenttype": "Visit Plan"},
									fields=["sequence", "customer", "customer_name", "status", "latitude", "longitude", "planned_time"], order_by="sequence")
		for it in plan_items:
			it["planned_time"] = str(it.planned_time) if it.planned_time else None
	distance = round(sum(flt(p.d) for p in pts) / 1000, 2)
	return {
		"field_employee": field_employee,
		"employee_name": frappe.db.get_value("Field Employee", field_employee, "employee_name"),
		"date": str(date),
		"points": [[p.lat, p.lng, _iso(p.t), flt(p.spd), flt(p.acc), cint(p.bat), p.act] for p in display],
		"total_points": len(pts),
		"rejected_points": rejected,
		"stops": stops,
		"visits": [{k: _iso(v) for k, v in x.items()} for x in visits],
		"sessions": [{k: _iso(v) for k, v in x.items()} for x in sessions],
		"breaks": [{k: _iso(v) for k, v in x.items()} for x in breaks],
		"plan": plan,
		"plan_items": plan_items,
		"summary": {
			"distance_km": distance,
			"working_minutes": sum(flt(x.working_minutes) for x in sessions),
			"break_minutes": sum(flt(x.break_minutes) for x in sessions),
			"idle_minutes": sum(flt(x.idle_minutes) for x in sessions),
			"moving_minutes": sum(flt(x.moving_minutes) for x in sessions),
			"stops": len(stops),
			"idle_stops": sum(1 for x in stops if x["idle"]),
			"visits": len(visits),
			"max_speed_kmh": max([flt(x.max_speed_kmh) for x in sessions] or [0]),
			"first_point": _iso(pts[0].t) if pts else None,
			"last_point": _iso(pts[-1].t) if pts else None,
		},
	}


# ----------------------------------------------------------------- performance
def performance(from_date, to_date, territory=None, supervisor=None, field_employee=None):
	s = get_settings()
	from_date, to_date = getdate(from_date), getdate(to_date)
	emps = get_employees(territory, supervisor, field_employee, fields=["name", "employee_name", "image", "territory", "sales_person", "daily_visit_target", "monthly_sales_target"])
	names = [e.name for e in emps]
	if not names:
		return []
	sess = {r.field_employee: r for r in frappe.db.sql(
		"""select field_employee, count(distinct session_date) days, sum(total_distance_km) km,
		sum(working_minutes) work, sum(idle_minutes) idle, sum(break_minutes) brk, avg(gps_compliance) gps,
		sum(late_minutes > 0) late_days, sum(location_points) points, sum(rejected_points) rejected
		from `tabDuty Session` where session_date between %s and %s and field_employee in %s group by field_employee""",
		(from_date, to_date, _in(names)), as_dict=True)}
	vis = {r.field_employee: r for r in frappe.db.sql(
		"""select field_employee, count(*) visits, sum(status='Completed') completed,
		count(distinct ifnull(customer, lead)) uniq, sum(order_amount) orders, sum(collection_amount) collections,
		sum(outcome='Order Received') order_visits, avg(duration_minutes) avg_dur, sum(within_radius=0 and distance_from_customer_m is not null) out_radius,
		sum(is_unplanned) unplanned
		from `tabCustomer Visit` where visit_date between %s and %s and status != 'Cancelled' and field_employee in %s
		group by field_employee""",
		(from_date, to_date, _in(names)), as_dict=True)}
	planned = {r.field_employee: r for r in frappe.db.sql(
		"""select vp.field_employee, count(vpi.name) planned, sum(vpi.status='Visited') visited, sum(vpi.status='Missed') missed
		from `tabVisit Plan` vp join `tabVisit Plan Item` vpi on vpi.parent=vp.name and vpi.parenttype='Visit Plan'
		where vp.plan_date between %s and %s and vp.field_employee in %s group by vp.field_employee""",
		(from_date, to_date, _in(names)), as_dict=True)}
	sp_names = [e.sales_person for e in emps if e.sales_person]
	sales = {}
	if sp_names:
		for r in frappe.db.sql(
			"""select st.sales_person, sum(si.base_net_total * st.allocated_percentage / 100) amount, count(distinct si.name) invoices
			from `tabSales Team` st join `tabSales Invoice` si on si.name = st.parent
			where st.parenttype='Sales Invoice' and si.docstatus=1 and si.posting_date between %s and %s
			and st.sales_person in %s group by st.sales_person""",
			(from_date, to_date, _in(sp_names)), as_dict=True,
		):
			sales[r.sales_person] = r
	days_in_range = date_diff(to_date, from_date) + 1
	working_days = sum(1 for i in range(days_in_range) if is_working_day(add_days(from_date, i), s)) or 1
	rows = []
	for e in emps:
		ss = sess.get(e.name) or frappe._dict()
		vv = vis.get(e.name) or frappe._dict()
		pp = planned.get(e.name) or frappe._dict()
		sl = sales.get(e.sales_person) or frappe._dict()
		days = cint(ss.days)
		work_h = flt(ss.work) / 60
		visit_target = cint(e.daily_visit_target) * (days or working_days)
		sales_target = flt(e.monthly_sales_target) * days_in_range / 30.0
		completed = cint(vv.completed)
		row = frappe._dict(
			field_employee=e.name, employee_name=e.employee_name, image=e.image, territory=e.territory,
			sales_person=e.sales_person, days_present=days, working_days=working_days,
			absent_days=max(0, working_days - days), late_days=cint(ss.late_days),
			distance_km=round(flt(ss.km), 2), working_hours=round(work_h, 1),
			avg_hours=round(work_h / days, 1) if days else 0, idle_minutes=round(flt(ss.idle)),
			idle_pct=round(100 * flt(ss.idle) / flt(ss.work), 1) if flt(ss.work) else 0,
			gps_compliance=round(flt(ss.gps), 1), points=cint(ss.points), rejected_points=cint(ss.rejected),
			visits=cint(vv.visits), completed_visits=completed, unique_customers=cint(vv.uniq),
			unplanned_visits=cint(vv.unplanned), out_of_radius=cint(vv.out_radius),
			avg_visit_minutes=round(flt(vv.avg_dur), 1), order_visits=cint(vv.order_visits),
			conversion_pct=round(100 * cint(vv.order_visits) / completed, 1) if completed else 0,
			order_amount=flt(vv.orders), collection_amount=flt(vv.collections),
			planned_visits=cint(pp.planned), planned_visited=cint(pp.visited), missed_visits=cint(pp.missed),
			plan_adherence=round(100 * cint(pp.visited) / cint(pp.planned), 1) if cint(pp.planned) else None,
			visit_target=visit_target,
			visit_achievement=round(100 * completed / visit_target, 1) if visit_target else None,
			sales_amount=flt(sl.amount), invoices=cint(sl.invoices), sales_target=round(sales_target, 2),
			sales_achievement=round(100 * flt(sl.amount) / sales_target, 1) if sales_target else None,
			km_per_visit=round(flt(ss.km) / completed, 2) if completed else None,
			allowance=round(flt(ss.km) * flt(s.allowance_per_km), 2),
		)
		rows.append(row)
	max_sales = max([r.sales_amount for r in rows] or [0]) or 1
	full_day = flt(s.full_day_hours) or 8
	for r in rows:
		visit_part = min(100, r.visit_achievement if r.visit_achievement is not None else 0)
		sales_part = min(100, r.sales_achievement) if r.sales_achievement is not None else 100 * r.sales_amount / max_sales
		hours_part = min(100, 100 * r.avg_hours / full_day) if r.days_present else 0
		r.score = round(
			0.30 * visit_part + 0.25 * sales_part + 0.15 * (r.gps_compliance or 0) + 0.15 * hours_part + 0.15 * max(0, 100 - r.idle_pct)
			if r.days_present else 0,
			1,
		)
	rows.sort(key=lambda r: -r.score)
	for i, r in enumerate(rows, start=1):
		r.rank = i
	return rows


# ----------------------------------------------------------------- heatmap / coverage
def heatmap(from_date, to_date, mode="visits", territory=None, field_employee=None):
	from_date, to_date = getdate(from_date), getdate(to_date)
	emps = [e.name for e in get_employees(territory, None, field_employee, fields=["name"], include_disabled=True)]
	if mode == "movement":
		start, end = datetime.combine(from_date, time.min), datetime.combine(to_date, time.max)
		count = frappe.db.sql(
			"select count(*) from `tabLocation Log` where is_valid=1 and recorded_at between %s and %s and field_employee in %s",
			(start, end, _in(emps)),
		)[0][0]
		step = max(1, int(count / 15000))
		rows = frappe.db.sql(
			f"""select latitude, longitude from (
				select latitude, longitude, row_number() over (order by recorded_at) rn from `tabLocation Log`
				where is_valid=1 and recorded_at between %s and %s and field_employee in %s) x where rn %% {step} = 0""",
			(start, end, _in(emps)),
		)
		return {"mode": mode, "points": [[r[0], r[1], 0.4] for r in rows]}
	if mode == "coverage":
		from fibersoft_live_location.engine.planner import _territory_with_children

		filters = {"disabled": 0, "fll_latitude": ["!=", 0]}
		if territory:
			filters["territory"] = ["in", _territory_with_children(territory)]
		customers = frappe.get_all("Customer", filters=filters, fields=["name", "customer_name", "territory", "fll_latitude", "fll_longitude", "fll_last_visit_date"], limit=20000)
		visited = defaultdict(int)
		for r in frappe.db.sql(
			"""select customer, count(*) n from `tabCustomer Visit` where visit_date between %s and %s and status != 'Cancelled'
			and customer is not null and field_employee in %s group by customer""",
			(from_date, to_date, _in(emps)),
		):
			visited[r[0]] = r[1]
		return {
			"mode": mode,
			"customers": [[c.fll_latitude, c.fll_longitude, c.name, c.customer_name, visited.get(c.name, 0), str(c.fll_last_visit_date or "")]
						  for c in customers if c.fll_latitude and c.fll_longitude],
		}
	rows = frappe.db.sql(
		"""select check_in_latitude, check_in_longitude, count(*) n from `tabCustomer Visit`
		where visit_date between %s and %s and status != 'Cancelled' and check_in_latitude is not null and field_employee in %s
		group by round(check_in_latitude, 4), round(check_in_longitude, 4)""",
		(from_date, to_date, _in(emps)),
	)
	mx = max([r[2] for r in rows] or [1])
	return {"mode": "visits", "points": [[r[0], r[1], 0.3 + 0.7 * r[2] / mx] for r in rows]}


def territory_coverage(from_date, to_date, territory=None):
	from_date, to_date = getdate(from_date), getdate(to_date)
	from fibersoft_live_location.engine.planner import _territory_with_children

	cond, vals = "", {"f": from_date, "t": to_date}
	if territory:
		cond = "and c.territory in %(terr)s"
		vals["terr"] = tuple(_territory_with_children(territory))
	return frappe.db.sql(
		f"""select c.territory,
			count(*) customers,
			sum(c.fll_latitude is not null and c.fll_latitude != 0) with_gps,
			count(distinct v.customer) visited,
			sum(c.fll_last_visit_date is null or c.fll_last_visit_date < date_sub(%(t)s, interval 30 day)) stale_30,
			(select count(*) from `tabCustomer Visit` cv join `tabCustomer` cc on cc.name = cv.customer
				where cc.territory = c.territory and cv.visit_date between %(f)s and %(t)s and cv.status != 'Cancelled') visits,
			(select count(distinct cv.field_employee) from `tabCustomer Visit` cv join `tabCustomer` cc on cc.name = cv.customer
				where cc.territory = c.territory and cv.visit_date between %(f)s and %(t)s) employees
		from `tabCustomer` c
		left join (select distinct customer from `tabCustomer Visit`
			where visit_date between %(f)s and %(t)s and status != 'Cancelled' and customer is not null) v on v.customer = c.name
		where c.disabled = 0 {cond}
		group by c.territory order by customers desc""",
		vals, as_dict=True,
	)


# ----------------------------------------------------------------- insights
def insights(from_date, to_date, territory=None, supervisor=None):
	"""Statistics-based insights (team comparisons, trends, coverage gaps)."""
	from_date, to_date = getdate(from_date), getdate(to_date)
	rows = [r for r in performance(from_date, to_date, territory, supervisor) if r.days_present]
	out = []
	if not rows:
		return [{"level": "info", "title": _("Not enough data yet"), "text": _("Insights appear once employees have completed duty days in this period.")}]

	top = rows[0]
	out.append({"level": "success", "title": _("Top performer: {0}").format(top.employee_name),
				"text": _("Score {0}/100 with {1} completed visits, {2} km and {3}% GPS compliance.").format(top.score, top.completed_visits, top.distance_km, top.gps_compliance),
				"field_employee": top.field_employee})

	span = date_diff(to_date, from_date) + 1
	prev = performance(add_days(from_date, -span), add_days(from_date, -1), territory, supervisor)
	cur_v, prev_v = sum(r.completed_visits for r in rows), sum(r.completed_visits for r in prev)
	cur_s, prev_s = sum(r.sales_amount for r in rows), sum(r.sales_amount for r in prev)
	if prev_v:
		ch = round(100 * (cur_v - prev_v) / prev_v, 1)
		out.append({"level": "success" if ch >= 0 else "warning", "title": _("Visits {0} {1}% vs previous period").format("up" if ch >= 0 else "down", abs(ch)),
					"text": _("{0} completed visits now vs {1} in the previous {2} days.").format(cur_v, prev_v, span)})
	if prev_s:
		ch = round(100 * (cur_s - prev_s) / prev_s, 1)
		out.append({"level": "success" if ch >= 0 else "warning", "title": _("Sales {0} {1}% vs previous period").format("up" if ch >= 0 else "down", abs(ch)),
					"text": _("Invoiced sales by the field team: {0} vs {1}.").format(frappe.format(cur_s, "Currency"), frappe.format(prev_s, "Currency"))})

	idle = [r for r in rows if r.idle_pct >= 25]
	for r in sorted(idle, key=lambda x: -x.idle_pct)[:3]:
		out.append({"level": "warning", "title": _("High idle time: {0}").format(r.employee_name),
					"text": _("{0}% of working time was idle ({1} min) outside visits and breaks.").format(r.idle_pct, r.idle_minutes), "field_employee": r.field_employee})

	for r in [x for x in rows if x.gps_compliance < 80][:3]:
		out.append({"level": "danger", "title": _("GPS gaps: {0}").format(r.employee_name),
					"text": _("Only {0}% of working time had GPS. Check battery saver / location permission on the phone.").format(r.gps_compliance), "field_employee": r.field_employee})

	for r in [x for x in rows if x.late_days >= 3][:3]:
		out.append({"level": "warning", "title": _("Frequent late starts: {0}").format(r.employee_name),
					"text": _("Started duty late on {0} of {1} days.").format(r.late_days, r.days_present), "field_employee": r.field_employee})

	for r in [x for x in rows if x.visit_achievement is not None and x.visit_achievement < 60][:3]:
		out.append({"level": "warning", "title": _("Below visit target: {0}").format(r.employee_name),
					"text": _("{0} of {1} target visits ({2}%).").format(r.completed_visits, r.visit_target, r.visit_achievement), "field_employee": r.field_employee})

	kpv = [r.km_per_visit for r in rows if r.km_per_visit]
	if len(kpv) >= 3:
		med = statistics.median(kpv)
		for r in [x for x in rows if x.km_per_visit and x.km_per_visit > 2 * med and x.km_per_visit > 3][:3]:
			out.append({"level": "info", "title": _("Route efficiency: {0}").format(r.employee_name),
						"text": _("{0} km per visit vs team median {1} km. Use the Visit Planner's route optimisation.").format(r.km_per_visit, round(med, 1)), "field_employee": r.field_employee})

	conv = [r for r in rows if r.completed_visits >= 5]
	if len(conv) >= 2:
		best = max(conv, key=lambda r: r.conversion_pct)
		worst = min(conv, key=lambda r: r.conversion_pct)
		if best.conversion_pct - worst.conversion_pct >= 20:
			out.append({"level": "info", "title": _("Order conversion gap"),
						"text": _("{0} converts {1}% of visits into orders; {2} converts {3}%. Pair them for coaching.").format(best.employee_name, best.conversion_pct, worst.employee_name, worst.conversion_pct)})

	missed = sum(r.missed_visits for r in rows)
	if missed:
		out.append({"level": "warning", "title": _("{0} planned visits missed").format(missed), "text": _("See the Customer Visit view of Field Force 360 for details.")})

	for t in territory_coverage(from_date, to_date, territory)[:20]:
		if cint(t.customers) >= 10 and cint(t.stale_30) / cint(t.customers) >= 0.5:
			out.append({"level": "info", "title": _("Coverage gap: {0}").format(t.territory or _("No Territory")),
						"text": _("{0} of {1} customers not visited in 30+ days. Generate a visit plan for this area.").format(cint(t.stale_30), cint(t.customers))})
			if len(out) > 18:
				break
	return out
