"""Visit planning: smart suggestions + route optimisation (nearest neighbour + 2-opt)."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate

from fibersoft_live_location.utils.common import get_settings, time_to_minutes
from fibersoft_live_location.utils.geo import haversine, optimize_route, valid_coord

AVG_SPEED_KMH = 25.0
MINUTES_PER_VISIT = 20


def _territory_with_children(territory):
	if not territory:
		return []
	lft, rgt = frappe.db.get_value("Territory", territory, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return [territory]
	return frappe.get_all("Territory", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name")


def _start_point(fe):
	if valid_coord(fe.home_latitude, fe.home_longitude):
		return (fe.home_latitude, fe.home_longitude)
	if valid_coord(fe.last_latitude, fe.last_longitude):
		return (fe.last_latitude, fe.last_longitude)
	return None


def suggest_plan(field_employee, plan_date=None, max_visits=None, territory=None):
	"""Pick the customers most worth visiting and order them into an efficient route."""
	plan_date = getdate(plan_date)
	fe = frappe.get_doc("Field Employee", field_employee)
	n = cint(max_visits) or cint(fe.daily_visit_target) or 8
	territories = _territory_with_children(territory or fe.territory)
	filters = {"disabled": 0, "fll_latitude": ["!=", 0], "fll_longitude": ["!=", 0]}
	if territories:
		filters["territory"] = ["in", territories]
	customers = frappe.get_all(
		"Customer", filters=filters,
		fields=["name", "customer_name", "territory", "fll_latitude", "fll_longitude", "fll_last_visit_date"],
		limit=3000,
	)
	follow_ups = set(
		frappe.get_all(
			"Customer Visit",
			filters={"next_follow_up": ["between", [add_days(plan_date, -30), plan_date]], "customer": ["is", "set"]},
			pluck="customer",
		)
	)
	scored = []
	for c in customers:
		if not valid_coord(c.fll_latitude, c.fll_longitude):
			continue
		days = date_diff(plan_date, c.fll_last_visit_date) if c.fll_last_visit_date else 365
		score = days + (1000 if c.name in follow_ups else 0)
		reason = _("Follow-up due") if c.name in follow_ups else (_("Never visited") if not c.fll_last_visit_date else _("{0} days since last visit").format(days))
		scored.append((score, c, reason))
	scored.sort(key=lambda x: -x[0])
	picked = scored[:n]
	return build_route(fe, [(c, reason) for _, c, reason in picked], plan_date)


def build_route(fe, customers_with_reason, plan_date=None):
	s = get_settings()
	start = _start_point(fe)
	stops = [(c.fll_latitude, c.fll_longitude) for c, _ in customers_with_reason]
	order, total_m = optimize_route(stops, start=start)
	minutes = time_to_minutes(s.work_start_time) + 15
	items = []
	prev = start
	for seq, idx in enumerate(order, start=1):
		c, reason = customers_with_reason[idx]
		leg = haversine(prev[0], prev[1], c.fll_latitude, c.fll_longitude) / 1000 if prev else 0
		minutes += (leg / AVG_SPEED_KMH) * 60
		items.append(
			{
				"sequence": seq,
				"customer": c.name,
				"customer_name": c.customer_name,
				"latitude": c.fll_latitude,
				"longitude": c.fll_longitude,
				"leg_distance_km": round(leg, 2),
				"planned_time": f"{int(minutes // 60) % 24:02d}:{int(minutes % 60):02d}:00",
				"remarks": reason,
			}
		)
		minutes += MINUTES_PER_VISIT
		prev = (c.fll_latitude, c.fll_longitude)
	return {
		"field_employee": fe.name,
		"plan_date": str(getdate(plan_date)),
		"start": start,
		"items": items,
		"planned_distance_km": round(total_m / 1000, 2),
		"estimated_hours": round((len(items) * MINUTES_PER_VISIT + (total_m / 1000 / AVG_SPEED_KMH) * 60) / 60, 1),
	}


def optimize_plan(plan_name):
	plan = frappe.get_doc("Visit Plan", plan_name)
	fe = frappe.get_doc("Field Employee", plan.field_employee)
	with_gps, without = [], []
	for it in plan.items:
		lat, lng = frappe.db.get_value("Customer", it.customer, ["fll_latitude", "fll_longitude"]) or (None, None)
		it.latitude, it.longitude = lat, lng
		(with_gps if valid_coord(lat, lng) else without).append(it)
	if not with_gps:
		frappe.throw(_("None of these customers has a GPS location yet."))
	start = _start_point(fe)
	order, total_m = optimize_route([(i.latitude, i.longitude) for i in with_gps], start=start)
	new_items = [with_gps[i] for i in order] + without
	prev = start
	s = get_settings()
	minutes = time_to_minutes(s.work_start_time) + 15
	for seq, it in enumerate(new_items, start=1):
		it.sequence = seq
		it.idx = seq
		if valid_coord(it.latitude, it.longitude):
			it.leg_distance_km = round(haversine(prev[0], prev[1], it.latitude, it.longitude) / 1000, 2) if prev else 0
			prev = (it.latitude, it.longitude)
			minutes += (flt(it.leg_distance_km) / AVG_SPEED_KMH) * 60
		it.planned_time = f"{int(minutes // 60) % 24:02d}:{int(minutes % 60):02d}:00"
		minutes += MINUTES_PER_VISIT
	plan.items = new_items
	plan.route_optimized = 1
	plan.planned_distance_km = round(total_m / 1000, 2)
	plan.save()
	return {"planned_distance_km": plan.planned_distance_km, "skipped_without_gps": len(without)}


def create_plan(field_employee, plan_date, customers, notes=None, optimize=True):
	plan_date = getdate(plan_date)
	existing = frappe.db.get_value(
		"Visit Plan", {"field_employee": field_employee, "plan_date": plan_date, "status": ["!=", "Cancelled"]}, "name"
	)
	doc = frappe.get_doc("Visit Plan", existing) if existing else frappe.new_doc("Visit Plan")
	doc.field_employee = field_employee
	doc.plan_date = plan_date
	have = {i.customer for i in doc.get("items", [])}
	for c in customers:
		cust = c.get("customer") if isinstance(c, dict) else c
		if cust and cust not in have:
			doc.append("items", {"customer": cust, "purpose": (c.get("purpose") if isinstance(c, dict) else None), "remarks": (c.get("remarks") if isinstance(c, dict) else None)})
			have.add(cust)
	if notes:
		doc.notes = notes
	doc.save()
	if optimize:
		try:
			optimize_plan(doc.name)
		except frappe.ValidationError:
			pass
	return doc.name


def mark_missed(plan_date=None):
	"""End of day: pending planned visits become Missed (+ alert)."""
	from fibersoft_live_location.engine.alerts import raise_alert
	from fibersoft_live_location.engine.visits import update_plan_progress

	plan_date = getdate(plan_date)
	for plan in frappe.get_all(
		"Visit Plan", filters={"plan_date": plan_date, "status": ["in", ["Planned", "In Progress"]]},
		fields=["name", "field_employee", "employee_name"],
	):
		missed = frappe.get_all(
			"Visit Plan Item", filters={"parent": plan.name, "parenttype": "Visit Plan", "status": "Pending"},
			fields=["name", "customer_name", "customer"],
		)
		for it in missed:
			frappe.db.set_value("Visit Plan Item", it.name, "status", "Missed", update_modified=False)
		update_plan_progress(plan.name)
		if missed:
			frappe.db.set_value("Visit Plan", plan.name, "status", "Completed", update_modified=False)
			names = ", ".join((m.customer_name or m.customer) for m in missed[:8])
			raise_alert(
				plan.field_employee, "Missed Visit",
				_("{0} missed {1} planned visit(s): {2}").format(plan.employee_name or plan.field_employee, len(missed), names),
				reference_doctype="Visit Plan", reference_name=plan.name, dedupe=plan.name, cooldown_minutes=0,
			)
