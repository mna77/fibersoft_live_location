"""Mobile app API.

Auth: the phone calls `login` once with username/password and receives an API key/secret.
Every later call sends `Authorization: token <key>:<secret>`.

Everything the phone does offline is queued and sent through `sync`, which is idempotent
(each event and point carries a client UUID), so retries never create duplicates.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime
from frappe.utils.password import get_decrypted_password

from fibersoft_live_location.engine import ingest, planner, session, visits
from fibersoft_live_location.utils.common import get_field_employee_for_user, get_settings, split_lines
from fibersoft_live_location.utils.geo import valid_coord

try:
	from frappe.rate_limiter import rate_limit
except ImportError:  # pragma: no cover
	def rate_limit(*args, **kwargs):
		def wrap(fn):
			return fn
		return wrap

PERMANENT_ERRORS = (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError)


def _parse(value, default=None):
	if value in (None, ""):
		return default
	if isinstance(value, str):
		try:
			return json.loads(value)
		except ValueError:
			return default
	return value


def _me():
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in."), frappe.AuthenticationError)
	name = get_field_employee_for_user()
	if not cint(frappe.db.get_value("Field Employee", name, "tracking_enabled")):
		frappe.throw(_("Tracking is disabled for your account. Contact your manager."), frappe.PermissionError)
	return name


# ----------------------------------------------------------------- auth
@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=300)
def login(usr, pwd, device_id=None, device_model=None, os_version=None, app_version=None):
	from frappe.auth import LoginManager

	lm = LoginManager()
	lm.authenticate(user=usr, pwd=pwd)
	user = lm.user
	fe = frappe.db.get_value("Field Employee", {"user": user}, ["name", "tracking_enabled", "device_id", "device_model"], as_dict=True)
	if not fe:
		frappe.throw(_("This user is not set up as a Field Employee. Ask your manager to add you."), frappe.AuthenticationError)
	if not cint(fe.tracking_enabled):
		frappe.throw(_("Tracking is disabled for your account. Contact your manager."), frappe.AuthenticationError)
	s = get_settings()
	if cint(s.bind_to_device) and fe.device_id and device_id and fe.device_id != device_id:
		frappe.throw(
			_("Your account is locked to another phone ({0}). Ask your manager to reset your device.").format(fe.device_model or fe.device_id[:8]),
			frappe.AuthenticationError,
		)
	frappe.db.set_value(
		"Field Employee", fe.name,
		{"device_id": device_id or fe.device_id, "device_model": (device_model or "")[:100] or fe.device_model,
		 "os_version": (os_version or "")[:50], "app_version": (app_version or "")[:20], "last_login": now_datetime()},
		update_modified=False,
	)
	api_key, api_secret = _ensure_api_credentials(user)
	frappe.db.commit()
	frappe.local.login_manager = None
	return {
		"api_key": api_key,
		"api_secret": api_secret,
		"user": user,
		"full_name": frappe.db.get_value("User", user, "full_name"),
		"bootstrap": _bootstrap(fe.name),
	}


def _ensure_api_credentials(user):
	doc = frappe.get_doc("User", user)
	secret = get_decrypted_password("User", user, "api_secret", raise_exception=False) if doc.api_key else None
	if not doc.api_key or not secret:
		doc.api_key = doc.api_key or frappe.generate_hash(length=15)
		secret = frappe.generate_hash(length=15)
		doc.api_secret = secret
		doc.flags.ignore_permissions = True
		doc.save(ignore_permissions=True)
	return doc.api_key, secret


# ----------------------------------------------------------------- bootstrap / state
def mobile_settings():
	s = get_settings()
	keys = [
		"tracking_interval_seconds", "distance_filter_meters", "heartbeat_interval_seconds", "sync_interval_seconds",
		"sync_batch_size", "track_only_on_duty", "allow_mock_locations", "checkin_radius_meters",
		"enforce_checkin_radius", "require_photo_on_checkout", "max_photos_per_visit", "nearby_radius_km",
		"work_start_time", "work_end_time", "app_title", "brand_color", "settings_version", "tile_url",
		"tile_attribution", "max_accuracy_meters",
	]
	out = {k: (str(s.get(k)) if k.endswith("_time") else s.get(k)) for k in keys}
	out["break_types"] = split_lines(s.break_types)
	out["visit_purposes"] = split_lines(s.visit_purposes)
	out["visit_outcomes"] = split_lines(s.visit_outcomes)
	out["currency"] = frappe.db.get_default("currency")
	return out


def _bootstrap(field_employee):
	fe = frappe.db.get_value(
		"Field Employee", field_employee,
		["name", "employee_name", "employee", "image", "territory", "mobile_no", "current_status", "current_session",
		 "current_visit", "daily_visit_target", "supervisor"],
		as_dict=True,
	)
	active = None
	if fe.current_session:
		d = frappe.get_doc("Duty Session", fe.current_session)
		if d.status in ("Active", "On Break"):
			open_break = next((b for b in d.breaks if not b.break_end), None)
			active = {
				"name": d.name, "status": d.status, "start_time": str(d.start_time), "client_uuid": d.client_uuid,
				"distance_km": round(flt(d.total_distance_km), 2), "visits_count": cint(d.visits_count),
				"open_break": {"break_type": open_break.break_type, "break_start": str(open_break.break_start), "client_uuid": open_break.client_uuid} if open_break else None,
			}
	open_visit = None
	if fe.current_visit:
		v = frappe.db.get_value("Customer Visit", fe.current_visit, ["name", "party_name", "customer", "check_in_time", "client_uuid", "status"], as_dict=True)
		if v and v.status == "Checked In":
			open_visit = {**v, "check_in_time": str(v.check_in_time)}
	today = getdate()
	stats = frappe.db.sql(
		"""select count(*) visits, sum(status='Completed') completed, sum(order_amount) orders, sum(collection_amount) collections
		from `tabCustomer Visit` where field_employee=%s and visit_date=%s and status != 'Cancelled'""",
		(field_employee, today), as_dict=True,
	)[0]
	dist = frappe.db.sql(
		"select sum(total_distance_km), sum(working_minutes) from `tabDuty Session` where field_employee=%s and session_date=%s",
		(field_employee, today),
	)[0]
	return {
		"profile": {k: (str(v) if v is not None and not isinstance(v, (int, float)) else v) for k, v in fe.items()},
		"settings": mobile_settings(),
		"active_session": active,
		"open_visit": open_visit,
		"today": {
			"visits": cint(stats.visits), "completed": cint(stats.completed), "orders": flt(stats.orders),
			"collections": flt(stats.collections), "distance_km": round(flt(dist[0]), 2), "working_minutes": flt(dist[1]),
			"target": cint(fe.daily_visit_target),
		},
		"schedule": _schedule(field_employee, today),
		"server_time": str(now_datetime()),
	}


def _schedule(field_employee, date):
	plan = frappe.db.get_value("Visit Plan", {"field_employee": field_employee, "plan_date": date, "status": ["!=", "Cancelled"]}, ["name", "status", "planned_distance_km", "notes"], as_dict=True)
	if not plan:
		return {"plan": None, "items": []}
	items = frappe.get_all(
		"Visit Plan Item", filters={"parent": plan.name, "parenttype": "Visit Plan"},
		fields=["name", "sequence", "customer", "customer_name", "planned_time", "status", "latitude", "longitude", "purpose", "remarks", "customer_visit", "leg_distance_km"],
		order_by="sequence asc, idx asc",
	)
	for it in items:
		it["planned_time"] = str(it.planned_time)[:5] if it.planned_time else None
		if not valid_coord(it.latitude, it.longitude):
			it.latitude, it.longitude = frappe.db.get_value("Customer", it.customer, ["fll_latitude", "fll_longitude"]) or (None, None)
	return {"plan": plan, "items": items}


@frappe.whitelist(methods=["GET", "POST"])
def bootstrap():
	return _bootstrap(_me())


# ----------------------------------------------------------------- sync
EVENT_ORDER = {"duty_start": 0, "break_start": 1, "check_in": 2, "photo": 3, "check_out": 4, "break_end": 5, "customer_location": 6, "duty_end": 9}


@frappe.whitelist(methods=["POST"])
def sync(locations=None, events=None, heartbeat=None):
	"""Upload queued events and GPS points. Returns per-item results."""
	me = _me()
	events = _parse(events, []) or []
	locations = _parse(locations, []) or []
	heartbeat = _parse(heartbeat, {}) or {}
	if len(events) > 200:
		frappe.throw(_("Too many events in one request."))

	results = []
	# chronological; ties broken so that e.g. check_in comes before its photos and check_out
	events.sort(key=lambda e: (str(e.get("ts") or ""), EVENT_ORDER.get(e.get("type"), 5)))
	for ev in events:
		uuid = str(ev.get("uuid") or "")[:64]
		sp = f"ev_{frappe.generate_hash(length=8)}"
		frappe.db.savepoint(sp)
		try:
			res = _handle_event(me, ev)
			results.append({"uuid": uuid, "ok": True, "result": res})
		except PERMANENT_ERRORS as e:
			frappe.db.rollback(save_point=sp)
			frappe.clear_messages()
			results.append({"uuid": uuid, "ok": False, "permanent": True, "error": _clean(e)})
		except Exception as e:
			frappe.db.rollback(save_point=sp)
			frappe.clear_messages()
			frappe.log_error(title="Live Location: sync event failed", message=frappe.get_traceback())
			results.append({"uuid": uuid, "ok": False, "permanent": False, "error": _clean(e)})

	loc = ingest.ingest_points(me, locations, heartbeat=heartbeat) if locations else None
	if not locations and heartbeat:
		ingest.handle_heartbeat(me, heartbeat)
	return {"events": results, "locations": loc, "state": _bootstrap(me)}


def _clean(e):
	msg = str(e) or e.__class__.__name__
	return frappe.utils.strip_html_tags(msg)[:300]


def _visit_by_uuid(me, data):
	name = data.get("visit")
	if not name and data.get("visit_uuid"):
		name = frappe.db.get_value("Customer Visit", {"client_uuid": data.get("visit_uuid")}, "name")
	if not name:
		frappe.throw(_("The visit for this action was not found (its check-in may have failed)."), frappe.DoesNotExistError)
	return name


def _handle_event(me, ev):
	t = ev.get("type")
	ts = ev.get("ts")
	d = ev.get("data") or {}
	uuid = ev.get("uuid")
	lat, lng = d.get("lat"), d.get("lng")
	if t == "duty_start":
		doc = session.start_duty(me, ts, lat, lng, d.get("acc"), d.get("bat"), d.get("remarks"), client_uuid=uuid)
		return {"session": doc.name}
	if t == "duty_end":
		doc = session.end_duty(me, ts, lat, lng, d.get("bat"), d.get("remarks"))
		return {"session": doc.name if doc else None}
	if t == "break_start":
		session.start_break(me, ts, d.get("break_type"), lat, lng, client_uuid=uuid)
		return {}
	if t == "break_end":
		session.end_break(me, ts, client_uuid=uuid)
		return {}
	if t == "check_in":
		doc = visits.check_in(me, d.get("customer"), d.get("lead"), ts, lat, lng, d.get("acc"), d.get("visit_plan"), d.get("purpose"), client_uuid=uuid)
		return {"visit": doc.name, "within_radius": doc.within_radius, "distance_m": doc.distance_from_customer_m}
	if t == "check_out":
		doc = visits.check_out(
			me, _visit_by_uuid(me, d), ts, lat, lng, d.get("purpose"), d.get("outcome"), d.get("notes"),
			d.get("order_amount"), d.get("collection_amount"), d.get("next_follow_up"), d.get("contact_person"),
			d.get("rating"), enforce_photo=True,
		)
		return {"visit": doc.name, "duration": doc.duration_minutes}
	if t == "photo":
		doc = visits.add_photo(me, _visit_by_uuid(me, d), d.get("data"), d.get("filename"), d.get("caption"), lat, lng, ts, client_uuid=uuid)
		return {"visit": doc.name, "photos": len(doc.photos)}
	if t == "customer_location":
		return save_customer_location(d.get("customer"), lat, lng, d.get("acc"))
	frappe.throw(_("Unknown event type {0}").format(t))


# ----------------------------------------------------------------- lookups
@frappe.whitelist(methods=["GET", "POST"])
def nearby_customers(lat, lng, radius_km=None, search=None, limit=40):
	_me()
	return visits.nearby_customers(flt(lat), flt(lng), radius_km, cint(limit), search=search)


@frappe.whitelist(methods=["GET", "POST"])
def search_customers(q=None, all_territories=0, limit=30):
	me = _me()
	territory = frappe.db.get_value("Field Employee", me, "territory")
	filters = {"disabled": 0}
	if territory and not cint(all_territories):
		filters["territory"] = ["in", planner._territory_with_children(territory)]
	or_filters = None
	if q:
		or_filters = {"customer_name": ["like", f"%{q}%"], "name": ["like", f"%{q}%"], "mobile_no": ["like", f"%{q}%"]}
	return frappe.get_all(
		"Customer", filters=filters, or_filters=or_filters,
		fields=["name", "customer_name", "territory", "customer_group", "mobile_no", "fll_latitude as latitude", "fll_longitude as longitude", "fll_last_visit_date as last_visit"],
		limit=min(cint(limit) or 30, 100), order_by="customer_name asc",
	)


@frappe.whitelist(methods=["GET", "POST"])
def search_leads(q=None, limit=20):
	_me()
	or_filters = {"lead_name": ["like", f"%{q}%"], "company_name": ["like", f"%{q}%"]} if q else None
	return frappe.get_all("Lead", filters={"status": ["not in", ["Converted", "Do Not Contact"]]}, or_filters=or_filters,
						  fields=["name", "lead_name", "company_name", "territory", "mobile_no"], limit=min(cint(limit) or 20, 50))


@frappe.whitelist(methods=["GET", "POST"])
def customer_detail(customer):
	_me()
	c = frappe.db.get_value(
		"Customer", customer,
		["name", "customer_name", "territory", "customer_group", "mobile_no", "email_id", "fll_latitude as latitude",
		 "fll_longitude as longitude", "fll_last_visit_date as last_visit", "fll_location_verified as verified", "customer_primary_address"],
		as_dict=True,
	)
	if not c:
		frappe.throw(_("Customer not found"), frappe.DoesNotExistError)
	if c.customer_primary_address:
		c["address"] = frappe.db.get_value("Address", c.customer_primary_address, ["address_line1", "address_line2", "city"], as_dict=True)
	c["recent_visits"] = frappe.get_all(
		"Customer Visit", filters={"customer": customer, "status": "Completed"},
		fields=["name", "visit_date", "employee_name", "outcome", "order_amount", "collection_amount", "notes"],
		order_by="check_in_time desc", limit=5,
	)
	try:
		from erpnext.accounts.utils import get_balance_on

		company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
		c["outstanding"] = get_balance_on(party_type="Customer", party=customer, company=company)
	except Exception:
		c["outstanding"] = None
	return c


@frappe.whitelist(methods=["POST"])
def save_customer_location(customer, lat, lng, acc=None):
	"""Field user tags a customer's GPS (only when the customer has none, or it is unverified)."""
	me = _me()
	if not valid_coord(lat, lng):
		frappe.throw(_("Invalid GPS location."))
	cur = frappe.db.get_value("Customer", customer, ["fll_latitude", "fll_location_verified"], as_dict=True)
	if not cur:
		frappe.throw(_("Customer not found"), frappe.DoesNotExistError)
	if cur.fll_latitude and cint(cur.fll_location_verified):
		frappe.throw(_("This customer's location is verified and can only be changed from the office."))
	frappe.db.set_value("Customer", customer, {"fll_latitude": flt(lat), "fll_longitude": flt(lng), "fll_location_source": "First Check-in", "fll_location_verified": 0}, update_modified=False)
	frappe.get_doc("Customer", customer).add_comment("Info", _("GPS location set from the mobile app by {0}").format(frappe.db.get_value("Field Employee", me, "employee_name")))
	return {"customer": customer, "saved": True}


@frappe.whitelist(methods=["GET", "POST"])
def my_history(days=7):
	me = _me()
	days = min(cint(days) or 7, 62)
	since = add_days(getdate(), -days + 1)
	sessions = frappe.get_all(
		"Duty Session", filters={"field_employee": me, "session_date": [">=", since]},
		fields=["name", "session_date", "start_time", "end_time", "total_distance_km", "working_minutes", "break_minutes", "visits_count", "attendance_status", "status"],
		order_by="start_time desc",
	)
	vis = frappe.get_all(
		"Customer Visit", filters={"field_employee": me, "visit_date": [">=", since]},
		fields=["name", "visit_date", "party_name", "check_in_time", "check_out_time", "duration_minutes", "outcome", "order_amount", "collection_amount", "status"],
		order_by="check_in_time desc", limit=200,
	)
	return {"sessions": [{k: str(v) if v is not None and not isinstance(v, (int, float)) else v for k, v in x.items()} for x in sessions],
			"visits": [{k: str(v) if v is not None and not isinstance(v, (int, float)) else v for k, v in x.items()} for x in vis]}


@frappe.whitelist(methods=["GET", "POST"])
def my_route(date=None):
	from fibersoft_live_location.engine.analytics import route

	me = _me()
	data = route(me, date or getdate(), max_points=1500)
	return {"points": [[p[0], p[1]] for p in data["points"]], "visits": data["visits"], "summary": data["summary"]}
