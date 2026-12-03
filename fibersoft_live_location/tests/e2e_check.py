"""End-to-end functional check (run on a TEST site only):

	bench --site test.local execute fibersoft_live_location.tests.e2e_check.run

Creates demo users/employees/customers, simulates a full field day through the real mobile
`sync` API (offline batches out of order, GPS jitter, a fake-GPS point, an impossible jump,
a low-accuracy point, visits with photos, a break, an idle stop), then verifies distance,
idle, attendance, alerts, permissions, planner, dashboard APIs and all report views.
"""

import json
import random
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import add_days, getdate, now_datetime

from fibersoft_live_location.utils.geo import haversine

TZ = None
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
RESULTS = []


def check(cond, label, detail=""):
	RESULTS.append((bool(cond), label, detail))
	print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail else ""))


# ----------------------------------------------------------------- fixtures
def ensure_user(email, first, roles=()):
	if not frappe.db.exists("User", email):
		u = frappe.get_doc({"doctype": "User", "email": email, "first_name": first, "send_welcome_email": 0, "new_password": "Field@12345"})
		u.insert(ignore_permissions=True)
	u = frappe.get_doc("User", email)
	if roles:
		u.add_roles(*roles)
	return email


def ensure_territory(name):
	if not frappe.db.exists("Territory", name):
		frappe.get_doc({"doctype": "Territory", "territory_name": name, "parent_territory": "All Territories"}).insert(ignore_permissions=True)
	return name


def ensure_employee(first, last, user):
	name = frappe.db.get_value("Employee", {"user_id": user})
	if name:
		return name
	company = frappe.db.get_value("Company", {}, "name")
	e = frappe.get_doc({
		"doctype": "Employee", "first_name": first, "last_name": last, "gender": "Male", "company": company,
		"date_of_birth": "1990-01-01", "date_of_joining": "2024-01-01", "status": "Active", "user_id": user,
		"cell_number": "03001234567",
	})
	e.insert(ignore_permissions=True)
	return e.name


def ensure_sales_person(name, employee):
	if not frappe.db.exists("Sales Person", name):
		frappe.get_doc({"doctype": "Sales Person", "sales_person_name": name, "parent_sales_person": "Sales Team", "employee": employee}).insert(ignore_permissions=True)
	return name


def ensure_field_employee(employee, user, territory, sales_person, supervisor=None, home=None):
	name = frappe.db.get_value("Field Employee", {"employee": employee})
	if name:
		frappe.db.set_value("Field Employee", name, {"device_id": None, "current_status": "Off Duty", "current_session": None, "current_visit": None, "current_zones": None,
													  "last_latitude": 0, "last_longitude": 0, "last_location_time": None, "last_ping": None})
		return name
	doc = frappe.get_doc({
		"doctype": "Field Employee", "employee": employee, "user": user, "territory": territory, "sales_person": sales_person,
		"supervisor": supervisor, "daily_visit_target": 4, "monthly_sales_target": 1500000,
		"home_latitude": home[0] if home else None, "home_longitude": home[1] if home else None,
	})
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_customer(name, territory, lat=None, lng=None):
	if not frappe.db.exists("Customer", name):
		frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
						"territory": territory, "fll_latitude": lat, "fll_longitude": lng}).insert(ignore_permissions=True)
	else:
		frappe.db.set_value("Customer", name, {"fll_latitude": lat or 0, "fll_longitude": lng or 0, "fll_last_visit_date": None, "fll_location_source": None, "territory": territory})
	return name


def wipe_activity(fes):
	for dt in ("Location Log", "Duty Session", "Customer Visit", "Visit Plan", "Field Alert"):
		for n in frappe.get_all(dt, filters={"field_employee": ["in", fes]}, pluck="name"):
			frappe.delete_doc(dt, n, ignore_permissions=True, force=True)
	frappe.db.delete("Geo Zone", {"zone_name": "Test Market Zone"})


# ----------------------------------------------------------------- point generators
def ms(dt):
	return int(dt.replace(tzinfo=TZ).timestamp() * 1000)


def pt(lat, lng, dt, acc=8.0, spd=0.0, bat=80, mock=False, src="Background"):
	return {"uuid": str(uuid.uuid4()), "ts": ms(dt), "lat": lat, "lng": lng, "acc": acc, "spd": spd, "bat": bat, "chg": 0, "net": "Mobile", "mock": mock, "src": src}


def jitter(lat, lng, metres, rnd):
	d = rnd.uniform(-metres, metres) / 111320.0
	e = rnd.uniform(-metres, metres) / (111320.0 * 0.85)
	return lat + d, lng + e


def drive(a, b, t0, rnd, kmh=30, every=30, j=3):
	dist = haversine(a[0], a[1], b[0], b[1])
	secs = dist / (kmh / 3.6)
	n = max(2, int(secs // every))
	pts = []
	for i in range(1, n + 1):
		f = i / n
		lat, lng = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
		if i < n:
			lat, lng = jitter(lat, lng, j, rnd)
		pts.append(pt(lat, lng, t0 + timedelta(seconds=secs * f), spd=kmh / 3.6))
	return pts, dist, t0 + timedelta(seconds=secs)


def stay(at, t0, minutes, rnd, every=180, j=6):
	pts = []
	t = t0
	end = t0 + timedelta(minutes=minutes)
	while t + timedelta(seconds=every) <= end:
		t += timedelta(seconds=every)
		lat, lng = jitter(at[0], at[1], j, rnd)
		pts.append(pt(lat, lng, t, spd=0))
	return pts, t0 + timedelta(minutes=minutes)


def ev(type_, dt, **data):
	return {"uuid": str(uuid.uuid4()), "type": type_, "ts": ms(dt), "data": data}


# ----------------------------------------------------------------- main
def run():
	global TZ
	TZ = ZoneInfo(frappe.utils.get_system_timezone())
	frappe.flags.mute_emails = True
	rnd = random.Random(42)
	RESULTS.clear()
	from fibersoft_live_location.api import dashboard, mobile
	from fibersoft_live_location.engine import analytics, planner, session
	from fibersoft_live_location.utils.common import get_settings

	frappe.set_user("Administrator")
	s = frappe.get_single("Live Location Settings")
	s.create_employee_checkin = 1
	s.save()
	frappe.local.fll_settings = None

	north, south = ensure_territory("Test North"), ensure_territory("Test South")
	sup = ensure_user("sup@fll.test", "Sara Supervisor", ["Live Location Supervisor"])
	mgr = ensure_user("mgr@fll.test", "Mona Manager", ["Live Location Manager"])
	u1, u2, u3 = ensure_user("ali@fll.test", "Ali"), ensure_user("bilal@fll.test", "Bilal"), ensure_user("kamran@fll.test", "Kamran")
	e1, e2, e3 = ensure_employee("Ali", "Raza", u1), ensure_employee("Bilal", "Ahmed", u2), ensure_employee("Kamran", "Shah", u3)
	sp1, sp2, sp3 = ensure_sales_person("Ali Raza", e1), ensure_sales_person("Bilal Ahmed", e2), ensure_sales_person("Kamran Shah", e3)
	HOME = (32.1550, 74.1700)
	f1 = ensure_field_employee(e1, u1, north, sp1, sup, HOME)
	f2 = ensure_field_employee(e2, u2, north, sp2, sup)
	f3 = ensure_field_employee(e3, u3, south, sp3)
	wipe_activity([f1, f2, f3])

	C1, C2, C3_ = (32.1700, 74.1850), (32.1800, 74.2000), (32.1900, 74.2100)
	ensure_customer("Al Noor Traders", north, *C1)
	ensure_customer("City Electronics", north, *C2)
	ensure_customer("New Star Mobiles", north, None, None)
	for i in range(12):
		ensure_customer(f"North Shop {i + 1:02d}", north, 32.15 + rnd.uniform(0, 0.06), 74.16 + rnd.uniform(0, 0.07))
	ensure_customer("South Shop 01", south, 32.10, 74.15)

	zone = frappe.get_doc({"doctype": "Geo Zone", "zone_name": "Test Market Zone", "zone_type": "Sales Territory", "alert_on_entry": 1, "alert_on_exit": 1, "shape": "Polygon",
						   "geojson": json.dumps({"type": "Polygon", "coordinates": [[[74.183, 32.168], [74.187, 32.168], [74.187, 32.172], [74.183, 32.172], [74.183, 32.168]]]})})
	zone.insert(ignore_permissions=True)
	check(abs(zone.area_sq_km - 0.168) < 0.03, "Geo Zone area computed", f"{zone.area_sq_km} sq km")

	yday = add_days(getdate(), -1)
	plan = frappe.get_doc({"doctype": "Visit Plan", "field_employee": f1, "plan_date": yday,
						   "items": [{"customer": "Al Noor Traders"}, {"customer": "North Shop 05"}]})
	plan.insert(ignore_permissions=True)
	frappe.db.commit()

	# ------------------------------------------------------------ simulate Ali's day (yesterday)
	base = datetime.combine(yday, datetime.min.time())
	t = base + timedelta(hours=9, minutes=5)
	A_pts, A_ev, B_pts, C_pts, D_ev, B_ev = [], [], [], [], [], []
	true_km = 0.0
	A_ev.append(ev("duty_start", t, lat=HOME[0], lng=HOME[1], acc=6, bat=95))
	A_pts.append(pt(HOME[0], HOME[1], t, src="Duty Start"))
	p, d, t = drive(HOME, C1, t, rnd); A_pts += p; true_km += d
	A_ev.append(ev("check_in", t, customer="Al Noor Traders", lat=C1[0] + 0.0003, lng=C1[1], acc=7))
	visit1 = A_ev[-1]["uuid"]
	A_ev.append(ev("photo", t + timedelta(minutes=2), visit_uuid=visit1, data=PNG, caption="Shelf display", lat=C1[0], lng=C1[1]))
	p, t = stay(C1, t, 25, rnd); A_pts += p
	A_ev.append(ev("check_out", t, visit_uuid=visit1, outcome="Order Received", purpose="Order Booking", order_amount=50000, notes="Ordered 20 units", rating=4, lat=C1[0], lng=C1[1]))
	IDLE = (32.1750, 74.1950)
	p, d, t = drive(C1, IDLE, t, rnd); B_pts += p; true_km += d
	idle_start = t
	p, t = stay(IDLE, t, 35, rnd); B_pts += p
	B_pts.append(pt(32.2600, 74.3000, idle_start + timedelta(minutes=10, seconds=20)))  # impossible jump
	B_pts.append(pt(32.1760, 74.1990, idle_start + timedelta(minutes=12, seconds=20), mock=True))  # fake gps
	B_pts.append(pt(32.1790, 74.1900, idle_start + timedelta(minutes=14, seconds=20), acc=350))  # low accuracy
	C2_off = (C2[0] + 0.0023, C2[1])  # ~255 m away from customer
	p, d, t = drive(IDLE, C2_off, t, rnd); B_pts += p; true_km += d
	B_ev.append(ev("check_in", t, customer="City Electronics", lat=C2_off[0], lng=C2_off[1], acc=9))
	visit2 = B_ev[-1]["uuid"]
	p, t = stay(C2_off, t, 15, rnd); B_pts += p
	B_ev.append(ev("check_out", t, visit_uuid=visit2, outcome="Follow-up Needed", collection_amount=12000, lat=C2_off[0], lng=C2_off[1]))
	p, t = stay(C2_off, t, 10, rnd); B_pts += p
	B_ev.append(ev("break_start", t, break_type="Lunch", lat=C2_off[0], lng=C2_off[1]))
	p, t = stay(C2_off, t, 30, rnd); C_pts += p
	B_ev.append(ev("break_end", t))
	p, d, t = drive(C2_off, C3_, t, rnd); C_pts += p; true_km += d
	D_ev.append(ev("check_in", t, customer="New Star Mobiles", lat=C3_[0], lng=C3_[1], acc=10))
	visit3 = D_ev[-1]["uuid"]
	p, t = stay(C3_, t, 12, rnd); C_pts += p
	D_ev.append(ev("check_out", t, visit_uuid=visit3, outcome="Order Received", order_amount=30000, lat=C3_[0], lng=C3_[1]))
	p, t = stay(C3_, t, 5, rnd); C_pts += p
	D_ev.append(ev("duty_end", t, lat=C3_[0], lng=C3_[1], bat=41))
	end_time = t

	frappe.set_user(u1)
	r1 = mobile.sync(locations=A_pts, events=A_ev, heartbeat={"bat": 90, "net": "WiFi", "gps": 1, "app_version": "1.0.0"})
	check(all(e["ok"] for e in r1["events"]), "Sync 1: duty start + visit + photo events accepted", str([e.get("error") for e in r1["events"] if not e["ok"]]))
	check(r1["locations"]["accepted"] == len(A_pts), "Sync 1: all points stored", f'{r1["locations"]["accepted"]}/{len(A_pts)}')
	# out of order: lunch/afternoon points (C) arrive before the idle/visit-2 points (B)
	r2 = mobile.sync(locations=C_pts, events=[])
	r3 = mobile.sync(locations=B_pts, events=B_ev)
	check(all(e["ok"] for e in r3["events"]), "Sync 3: visit 2 + break events accepted", str([e.get("error") for e in r3["events"] if not e["ok"]]))
	check(r3["locations"]["rejected"] == 3, "Jump, fake GPS and low-accuracy points rejected", f'rejected={r3["locations"]["rejected"]}')
	r4 = mobile.sync(locations=[], events=D_ev)
	frappe.db.commit()
	check(all(e["ok"] for e in r4["events"]), "Sync 4: visit 3 + duty end accepted", str([e.get("error") for e in r4["events"] if not e["ok"]]))

	# idempotency: phone retries everything
	r5 = mobile.sync(locations=A_pts + B_pts, events=A_ev + B_ev + D_ev)
	check(r5["locations"]["accepted"] == 0 and r5["locations"]["duplicates"] == len(A_pts) + len(B_pts), "Retried batch creates no duplicate points")
	check(frappe.db.count("Customer Visit", {"field_employee": f1}) == 3 and frappe.db.count("Duty Session", {"field_employee": f1}) == 1, "Retried events create no duplicate visits/sessions")
	frappe.set_user("Administrator")

	ds = frappe.get_doc("Duty Session", frappe.db.get_value("Duty Session", {"field_employee": f1}))
	err = abs(ds.total_distance_km - true_km / 1000) / (true_km / 1000) * 100
	check(err < 3, "Distance accurate despite jitter, outliers and out-of-order upload", f"{ds.total_distance_km:.3f} km vs true {true_km / 1000:.3f} km ({err:.2f}% off)")
	check(ds.status == "Completed" and abs((ds.end_time - end_time).total_seconds()) < 1, "Duty session closed at phone time (timezone handled)", f"{ds.end_time}")
	check(ds.break_minutes == 30, "Break minutes", str(ds.break_minutes))
	check(30 <= ds.idle_minutes <= 40, "Idle stop detected (35 min, outside visits/break)", f"idle={ds.idle_minutes} longest={ds.longest_idle_minutes}")
	check(ds.visits_count == 3, "Visits counted on session", str(ds.visits_count))
	check(ds.gps_compliance >= 90, "GPS compliance computed", f"{ds.gps_compliance}%")
	check(ds.rejected_points == 3, "Rejected points recorded on session", str(ds.rejected_points))
	check(ds.attendance_status in ("Short Day", "Half Day"), "Attendance status computed", ds.attendance_status)

	v1 = frappe.get_doc("Customer Visit", {"client_uuid": visit1})
	v2 = frappe.get_doc("Customer Visit", {"client_uuid": visit2})
	v3 = frappe.get_doc("Customer Visit", {"client_uuid": visit3})
	check(v1.within_radius == 1 and v1.duration_minutes == 25 and len(v1.photos) == 1 and v1.order_amount == 50000, "Visit 1: in radius, 25 min, photo, order", f"dist={v1.distance_from_customer_m:.0f}m")
	check(frappe.db.exists("File", {"file_url": v1.photos[0].photo, "is_private": 1}), "Visit photo stored as private file")
	check(v1.visit_plan == plan.name and v1.is_unplanned == 0, "Visit 1 linked to the visit plan")
	check(v2.within_radius == 0 and 230 < v2.distance_from_customer_m < 280, "Visit 2 flagged out of radius", f"{v2.distance_from_customer_m:.0f} m")
	check(v3.location_tagged == 1 and frappe.db.get_value("Customer", "New Star Mobiles", "fll_latitude"), "Visit 3 auto-saved GPS of customer with no location")
	check(abs(v1.customer_rating - 0.8) < 0.01, "Star rating stored", str(v1.customer_rating))
	if frappe.db.table_exists("Employee Checkin"):
		check(frappe.db.count("Employee Checkin", {"employee": e1}) >= 2, "HR Employee Checkin IN/OUT created")

	alerts = {a.alert_type for a in frappe.get_all("Field Alert", filters={"field_employee": f1}, fields=["alert_type"])}
	check("Out Of Radius Check-in" in alerts, "Out-of-radius alert raised")
	check("Fake GPS" in alerts, "Fake GPS alert raised")
	check("Zone Entry" in alerts and "Zone Exit" in alerts, "Geo zone entry/exit alerts raised", str(alerts))

	# ------------------------------------------------------------ Bilal is on duty right now
	now = now_datetime()
	frappe.set_user(u2)
	st = now - timedelta(minutes=70)
	evs = [ev("duty_start", st, lat=32.16, lng=74.18)]
	pts, tt = stay((32.16, 74.18), st, 55, rnd)
	p2, _, tt = drive((32.16, 74.18), (32.19, 74.21), tt, rnd, kmh=25, every=30)
	pts = [p for p in pts + p2 if p["ts"] <= ms(now)]
	r = mobile.sync(locations=pts, events=evs, heartbeat={"bat": 12, "chg": 0, "net": "Mobile", "gps": 1})
	check(r["state"]["active_session"] is not None, "Bilal: live duty session active in phone state")
	check(r["state"]["settings"]["tracking_interval_seconds"] == 30, "Phone receives tracking settings")
	frappe.set_user("Administrator")
	snap = analytics.live_snapshot()
	b = next(x for x in snap["employees"] if x["field_employee"] == f2)
	check(b["live_status"] == "Moving", "Live snapshot shows Bilal moving", b["live_status"])
	check(snap["summary"]["active"] >= 1 and snap["summary"]["total"] >= 3, "Live KPIs", json.dumps(snap["summary"]))
	check("Low Battery" in {a.alert_type for a in frappe.get_all("Field Alert", filters={"field_employee": f2}, fields=["alert_type"])}, "Low battery alert raised (12%)")

	# ------------------------------------------------------------ scheduler
	from fibersoft_live_location import tasks

	frappe.db.set_value("Field Employee", f2, "last_ping", now - timedelta(minutes=40))
	tasks.every_five_minutes()
	check(frappe.db.exists("Field Alert", {"field_employee": f2, "alert_type": "GPS Offline"}), "GPS Offline alert from scheduler")
	frappe.db.set_value("Field Employee", f2, "last_ping", now)
	tasks.end_of_day()
	from fibersoft_live_location.engine.planner import mark_missed

	mark_missed(yday)
	pl = frappe.get_doc("Visit Plan", plan.name)
	check([i.status for i in pl.items] == ["Visited", "Missed"], "Visit plan: visited + missed marked", str([i.status for i in pl.items]))
	check(frappe.db.exists("Field Alert", {"field_employee": f1, "alert_type": "Missed Visit"}), "Missed visit alert")

	# ------------------------------------------------------------ dashboard APIs
	rt = dashboard.get_route(f1, str(yday))
	check(len(rt["points"]) > 50 and len(rt["visits"]) == 3 and any(s_["idle"] for s_ in rt["stops"]), "Route playback data: points, visits, idle stop", f'points={len(rt["points"])} stops={len(rt["stops"])}')
	perf = dashboard.get_performance(str(add_days(yday, -1)), str(getdate()))
	ali = next(x for x in perf if x.field_employee == f1)
	check(ali.completed_visits == 3 and ali.order_amount == 80000 and ali.score > 0, "Leaderboard metrics", f"score={ali.score} conv={ali.conversion_pct}%")
	ins = dashboard.get_insights(str(add_days(yday, -1)), str(getdate()))
	check(len(ins) >= 2, "Insights generated", "; ".join(i["title"] for i in ins[:4]))
	hm = dashboard.get_heatmap(str(yday), str(getdate()), "coverage")
	check(len(hm["customers"]) >= 14, "Coverage map data", str(len(hm["customers"])))
	check(len(dashboard.get_heatmap(str(yday), str(getdate()), "movement")["points"]) > 50, "Movement heatmap data")
	check(len(dashboard.get_coverage(str(yday), str(getdate()))) >= 2, "Territory coverage table")
	sug = dashboard.suggest_plan(f1, str(add_days(getdate(), 1)), 6)
	check(len(sug["items"]) == 6 and sug["planned_distance_km"] > 0, "Visit planner suggests and optimises a route", f'{sug["planned_distance_km"]} km')
	naive = 0
	prev = HOME
	for it in sorted(sug["items"], key=lambda x: x["customer"]):
		naive += haversine(prev[0], prev[1], it["latitude"], it["longitude"])
		prev = (it["latitude"], it["longitude"])
	check(sug["planned_distance_km"] <= naive / 1000 + 0.01, "Optimised route shorter than alphabetical order", f'{sug["planned_distance_km"]} vs {naive / 1000:.2f} km')
	pname = dashboard.save_plan(f1, str(add_days(getdate(), 1)), json.dumps([{"customer": i["customer"]} for i in sug["items"]]))
	check(frappe.db.get_value("Visit Plan", pname, "route_optimized") == 1, "Saved plan optimised", pname)
	al = dashboard.get_alerts(days=3)
	dashboard.acknowledge_alert(names=json.dumps([al[0]["name"]]))
	check(frappe.db.get_value("Field Alert", al[0]["name"], "status") == "Acknowledged", "Alert acknowledged")

	# ------------------------------------------------------------ report: all 10 views
	from fibersoft_live_location.live_location.report.field_force_360.field_force_360 import VIEWS, execute

	for view in VIEWS:
		try:
			cols, data, _m, chart, summary = execute({"view": view, "from_date": str(add_days(yday, -1)), "to_date": str(getdate()), "field_employee": f1 if view == "Employee Route History" else None})
			check(cols and data is not None and (data or view in ()), f"Report view: {view}", f"{len(data)} rows")
		except Exception as e:
			check(False, f"Report view: {view}", repr(e))

	# ------------------------------------------------------------ permissions
	from fibersoft_live_location.permissions import allowed_employees

	frappe.set_user(sup)
	frappe.local.fll_scope_cache = {}
	snap = analytics.live_snapshot()
	names = {x["field_employee"] for x in snap["employees"]}
	check(names == {f1, f2}, "Supervisor sees only own team on dashboard", str(names))
	check(set(frappe.get_list("Duty Session", pluck="field_employee")) <= {f1, f2}, "Supervisor list view restricted")
	try:
		dashboard.get_route(f3, str(getdate()))
		check(False, "Supervisor blocked from other team's route")
	except frappe.PermissionError:
		check(True, "Supervisor blocked from other team's route")
	frappe.set_user(u1)
	frappe.local.fll_scope_cache = {}
	check(allowed_employees() == [f1], "Field user scoped to self")
	try:
		dashboard.get_live()
		check(False, "Field user blocked from dashboard API")
	except frappe.PermissionError:
		check(True, "Field user blocked from dashboard API")
	frappe.set_user(mgr)
	frappe.local.fll_scope_cache = {}
	check(len(analytics.live_snapshot()["employees"]) >= 3, "Manager sees everyone")
	frappe.set_user("Administrator")

	# end Bilal's duty so the site is tidy, keep data for demo
	frappe.db.commit()
	passed = sum(1 for r in RESULTS if r[0])
	print(f"\n==== {passed}/{len(RESULTS)} checks passed ====")
	return {"passed": passed, "total": len(RESULTS), "failed": [r[1] + " " + r[2] for r in RESULTS if not r[0]]}
