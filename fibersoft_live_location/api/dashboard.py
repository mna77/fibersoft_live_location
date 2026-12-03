"""Desk dashboard API (managers & supervisors)."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime

from fibersoft_live_location.engine import analytics, planner
from fibersoft_live_location.permissions import (
	check_dashboard_access,
	check_employee_access,
	is_manager,
)
from fibersoft_live_location.utils.common import get_settings


@frappe.whitelist()
def get_config():
	check_dashboard_access()
	s = get_settings()
	return {
		"tile_url": s.tile_url,
		"tile_attribution": s.tile_attribution,
		"center": [flt(s.default_latitude), flt(s.default_longitude)],
		"zoom": cint(s.default_zoom),
		"refresh_seconds": cint(s.dashboard_refresh_seconds) or 45,
		"offline_minutes": cint(s.offline_minutes),
		"idle_minutes": cint(s.idle_minutes),
		"app_title": s.app_title,
		"brand_color": s.brand_color,
		"is_manager": is_manager(),
		"currency": frappe.db.get_default("currency"),
		"supervisors": frappe.get_all("Field Employee", filters={"supervisor": ["is", "set"]}, pluck="supervisor", distinct=True) if is_manager() else [],
	}


@frappe.whitelist()
def get_live(territory=None, supervisor=None):
	check_dashboard_access()
	return analytics.live_snapshot(territory or None, supervisor or None)


@frappe.whitelist()
def get_route(field_employee, date=None):
	check_dashboard_access()
	check_employee_access(field_employee)
	return analytics.route(field_employee, date or getdate())


@frappe.whitelist()
def get_performance(from_date=None, to_date=None, territory=None, supervisor=None):
	check_dashboard_access()
	to_date = getdate(to_date)
	from_date = getdate(from_date) if from_date else add_days(to_date, -6)
	return analytics.performance(from_date, to_date, territory or None, supervisor or None)


@frappe.whitelist()
def get_heatmap(from_date=None, to_date=None, mode="visits", territory=None, field_employee=None):
	check_dashboard_access()
	to_date = getdate(to_date)
	from_date = getdate(from_date) if from_date else add_days(to_date, -29)
	if field_employee:
		check_employee_access(field_employee)
	return analytics.heatmap(from_date, to_date, mode, territory or None, field_employee or None)


@frappe.whitelist()
def get_insights(from_date=None, to_date=None, territory=None, supervisor=None):
	check_dashboard_access()
	to_date = getdate(to_date)
	from_date = getdate(from_date) if from_date else add_days(to_date, -6)
	return analytics.insights(from_date, to_date, territory or None, supervisor or None)


@frappe.whitelist()
def get_alerts(status=None, days=1, limit=100):
	check_dashboard_access()
	filters = {"alert_time": [">=", add_days(now_datetime(), -max(1, cint(days)))]}
	if status:
		filters["status"] = status
	return frappe.get_list(
		"Field Alert", filters=filters,
		fields=["name", "field_employee", "employee_name", "alert_type", "severity", "alert_time", "status", "message", "latitude", "longitude", "reference_doctype", "reference_name"],
		order_by="alert_time desc", limit_page_length=min(cint(limit) or 100, 500),
	)


@frappe.whitelist(methods=["POST"])
def acknowledge_alert(name=None, names=None):
	check_dashboard_access()
	targets = json.loads(names) if names else [name]
	for n in [x for x in targets if x]:
		doc = frappe.get_doc("Field Alert", n)
		doc.check_permission("write")
		if doc.status == "Open":
			doc.status = "Acknowledged"
			doc.acknowledged_by = frappe.session.user
			doc.acknowledged_on = now_datetime()
			doc.save()
	return {"ok": True}


@frappe.whitelist()
def get_zones():
	check_dashboard_access()
	from fibersoft_live_location.engine.zones import get_zones as gz

	return gz()


@frappe.whitelist()
def get_customers_geo(territory=None, limit=5000):
	check_dashboard_access()
	filters = {"disabled": 0, "fll_latitude": ["!=", 0]}
	if territory:
		filters["territory"] = ["in", planner._territory_with_children(territory)]
	return frappe.get_all(
		"Customer", filters=filters,
		fields=["name", "customer_name", "territory", "fll_latitude as lat", "fll_longitude as lng", "fll_last_visit_date as last_visit", "fll_location_verified as verified"],
		limit=min(cint(limit) or 5000, 20000),
	)


@frappe.whitelist()
def suggest_plan(field_employee, plan_date=None, max_visits=None, territory=None):
	check_dashboard_access()
	check_employee_access(field_employee)
	return planner.suggest_plan(field_employee, plan_date or add_days(getdate(), 1), max_visits, territory or None)


@frappe.whitelist(methods=["POST"])
def save_plan(field_employee, plan_date, customers, notes=None):
	check_dashboard_access()
	check_employee_access(field_employee)
	customers = json.loads(customers) if isinstance(customers, str) else customers
	return planner.create_plan(field_employee, plan_date, customers, notes)


@frappe.whitelist(methods=["POST"])
def optimize_plan(plan):
	doc = frappe.get_doc("Visit Plan", plan)
	doc.check_permission("write")
	return planner.optimize_plan(plan)


@frappe.whitelist(methods=["POST"])
def recompute_session(session):
	from fibersoft_live_location.engine.ingest import rebuild_session_distances
	from fibersoft_live_location.engine.session import recompute_session as rc

	doc = frappe.get_doc("Duty Session", session)
	doc.check_permission("write")
	rebuild_session_distances(session)
	return rc(session, final=doc.status not in ("Active", "On Break"))


@frappe.whitelist(methods=["POST"])
def reset_device(field_employee, revoke_access=0):
	"""Unlock the employee's phone binding; optionally revoke the phone's API token."""
	if not is_manager():
		frappe.throw(_("Only Live Location Managers can reset devices."), frappe.PermissionError)
	user = frappe.db.get_value("Field Employee", field_employee, "user")
	frappe.db.set_value("Field Employee", field_employee, {"device_id": None, "device_model": None}, update_modified=False)
	if cint(revoke_access) and user:
		u = frappe.get_doc("User", user)
		u.api_secret = frappe.generate_hash(length=15)
		u.save(ignore_permissions=True)
	frappe.get_doc("Field Employee", field_employee).add_comment(
		"Info", _("Device reset by {0}{1}").format(frappe.session.user, _(" (phone access revoked)") if cint(revoke_access) else "")
	)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def set_customer_location(customer, lat, lng, verified=1):
	"""Office user pins a customer on the map."""
	check_dashboard_access()
	frappe.get_doc("Customer", customer).check_permission("write")
	frappe.db.set_value("Customer", customer, {"fll_latitude": flt(lat), "fll_longitude": flt(lng), "fll_location_source": "Map", "fll_location_verified": cint(verified)})
	return {"ok": True}


@frappe.whitelist()
def get_coverage(from_date=None, to_date=None, territory=None):
	check_dashboard_access()
	to_date = getdate(to_date)
	from_date = getdate(from_date) if from_date else add_days(to_date, -29)
	return analytics.territory_coverage(from_date, to_date, territory or None)


@frappe.whitelist()
def build_route(field_employee, customers, plan_date=None):
	"""Re-order a hand-picked list of customers into the shortest route."""
	check_dashboard_access()
	check_employee_access(field_employee)
	names = json.loads(customers) if isinstance(customers, str) else customers
	fe = frappe.get_doc("Field Employee", field_employee)
	rows = {
		c.name: c
		for c in frappe.get_all(
			"Customer", filters={"name": ["in", names]},
			fields=["name", "customer_name", "fll_latitude", "fll_longitude"],
		)
	}
	from fibersoft_live_location.utils.geo import valid_coord

	with_gps = [(rows[n], "") for n in names if n in rows and valid_coord(rows[n].fll_latitude, rows[n].fll_longitude)]
	result = planner.build_route(fe, with_gps, plan_date or add_days(getdate(), 1))
	for n in names:
		if n in rows and not valid_coord(rows[n].fll_latitude, rows[n].fll_longitude):
			result["items"].append({"customer": n, "customer_name": rows[n].customer_name, "remarks": _("No GPS location"), "sequence": len(result["items"]) + 1})
	return result


@frappe.whitelist()
def get_map_settings():
	"""Minimal map settings for forms (any desk user)."""
	s = get_settings()
	return {
		"tile_url": s.tile_url,
		"tile_attribution": s.tile_attribution,
		"center": [flt(s.default_latitude), flt(s.default_longitude)],
		"zoom": cint(s.default_zoom),
		"checkin_radius": cint(s.checkin_radius_meters),
	}


# ------------------------------------------------------------------ v1.1 features
@frappe.whitelist()
def get_team_timeline(date=None, territory=None, supervisor=None):
	"""Gantt rows for one day: duty sessions, breaks and visits per employee."""
	check_dashboard_access()
	from fibersoft_live_location.engine.analytics import get_employees

	date = getdate(date)
	emps = get_employees(territory or None, supervisor or None, fields=["name", "employee_name", "image", "territory", "current_status"])
	names = [e.name for e in emps] or ["__none__"]
	sessions = frappe.get_all(
		"Duty Session", filters={"session_date": date, "field_employee": ["in", names]},
		fields=["name", "field_employee", "start_time", "end_time", "status", "total_distance_km", "working_minutes", "idle_minutes", "late_minutes"],
		order_by="start_time",
	)
	breaks = frappe.get_all(
		"Duty Break", filters={"parent": ["in", [s.name for s in sessions] or ["__none__"]], "parenttype": "Duty Session"},
		fields=["parent", "break_type", "break_start", "break_end"],
	)
	visits = frappe.get_all(
		"Customer Visit", filters={"visit_date": date, "field_employee": ["in", names], "status": ["!=", "Cancelled"]},
		fields=["name", "field_employee", "party_name", "check_in_time", "check_out_time", "outcome", "within_radius", "order_amount"],
		order_by="check_in_time",
	)
	by_session = {s.name: s.field_employee for s in sessions}
	now = str(now_datetime()) if getdate() == date else None
	rows = []
	for e in emps:
		es = [s for s in sessions if s.field_employee == e.name]
		rows.append({
			"field_employee": e.name, "employee_name": e.employee_name, "image": e.image, "territory": e.territory,
			"km": round(sum(flt(s.total_distance_km) for s in es), 2),
			"working_minutes": sum(flt(s.working_minutes) for s in es),
			"late_minutes": max([cint(s.late_minutes) for s in es] or [0]),
			"sessions": [{"start": str(s.start_time), "end": str(s.end_time) if s.end_time else now, "status": s.status} for s in es],
			"breaks": [{"start": str(b.break_start), "end": str(b.break_end) if b.break_end else now, "type": b.break_type}
					   for b in breaks if by_session.get(b.parent) == e.name and b.break_start],
			"visits": [{"start": str(v.check_in_time), "end": str(v.check_out_time) if v.check_out_time else now, "party": v.party_name,
						"outcome": v.outcome, "in_radius": v.within_radius, "order": flt(v.order_amount), "name": v.name}
					   for v in visits if v.field_employee == e.name and v.check_in_time],
		})
	rows.sort(key=lambda r: (not r["sessions"], r["sessions"][0]["start"] if r["sessions"] else "", r["employee_name"]))
	return {"date": str(date), "rows": rows, "now": now}


@frappe.whitelist()
def get_team_trails(date=None, territory=None, supervisor=None, max_points=250):
	"""Simplified routes of everyone who worked on the day (for the 'show all trails' map option)."""
	check_dashboard_access()
	from fibersoft_live_location.engine.analytics import day_bounds, get_employees
	from fibersoft_live_location.utils.geo import simplify

	start, end = day_bounds(date or getdate())
	emps = [e.name for e in get_employees(territory or None, supervisor or None, fields=["name"])]
	if not emps:
		return {}
	rows = frappe.db.sql(
		"""select field_employee, latitude, longitude from `tabLocation Log`
		where is_valid=1 and recorded_at between %s and %s and field_employee in %s order by field_employee, recorded_at""",
		(start, end, tuple(emps)),
	)
	out = {}
	for emp, lat, lng in rows:
		out.setdefault(emp, []).append((flt(lat), flt(lng)))
	limit = min(cint(max_points) or 250, 1000)
	for emp, pts in out.items():
		tol = 8
		s = simplify(pts, tolerance_m=tol)
		while len(s) > limit and tol < 500:
			tol *= 2
			s = simplify(pts, tolerance_m=tol)
		out[emp] = [[round(a, 6), round(b, 6)] for a, b in s]
	return out


@frappe.whitelist()
def nearest_employees(customer=None, lat=None, lng=None, limit=10):
	"""Dispatch helper: on-duty salespeople ranked by straight-line distance to a customer or point."""
	check_dashboard_access()
	from fibersoft_live_location.engine.analytics import get_employees
	from fibersoft_live_location.engine.ingest import classify_status
	from fibersoft_live_location.utils.geo import haversine, valid_coord

	target_name = None
	if customer:
		c = frappe.db.get_value("Customer", customer, ["customer_name", "fll_latitude", "fll_longitude"], as_dict=True)
		if not c or not valid_coord(c.fll_latitude, c.fll_longitude):
			frappe.throw(_("This customer has no GPS location yet. Set it on the Customer form first."))
		lat, lng, target_name = c.fll_latitude, c.fll_longitude, c.customer_name
	if not valid_coord(lat, lng):
		frappe.throw(_("Pick a customer or a point on the map."))
	lat, lng = flt(lat), flt(lng)
	s = get_settings()
	rows = []
	for e in get_employees():
		if e.current_status == "Off Duty" or not valid_coord(e.last_latitude, e.last_longitude):
			continue
		d = haversine(lat, lng, e.last_latitude, e.last_longitude)
		rows.append({
			"field_employee": e.name, "employee_name": e.employee_name, "image": e.image, "mobile_no": e.mobile_no,
			"live_status": classify_status(e, s), "distance_km": round(d / 1000, 2),
			"eta_minutes": round(d / 1000 / 25 * 60), "latitude": e.last_latitude, "longitude": e.last_longitude,
		})
	rows.sort(key=lambda r: (r["live_status"] == "Offline", r["distance_km"]))
	return {"target": {"lat": lat, "lng": lng, "name": target_name}, "employees": rows[: cint(limit) or 10]}
