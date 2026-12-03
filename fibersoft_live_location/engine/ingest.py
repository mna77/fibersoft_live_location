"""GPS point ingestion: validation, jitter filtering, distance, dedupe, live push.

Filtering rules (all configurable in Live Location Settings):
* fake/mock GPS                        -> rejected (unless allowed)
* accuracy worse than max_accuracy     -> rejected
* impossible jump (> max_speed_kmh)    -> rejected; after 3 consistent jumps the new place is accepted
* movement below the drift threshold   -> kept as "Stationary", distance 0 (anchor stays put, so slow
                                          real movement is still counted once it exceeds the threshold)
"""

import json
from datetime import timedelta

import frappe
from frappe.utils import cint, flt, get_datetime, now_datetime

from fibersoft_live_location.engine import realtime
from fibersoft_live_location.utils.common import get_settings, to_system_datetime
from fibersoft_live_location.utils.geo import haversine, valid_coord

MAX_POINTS_PER_CALL = 1000
LOG_FIELDS = [
	"name", "creation", "modified", "owner", "modified_by", "docstatus", "idx",
	"field_employee", "duty_session", "recorded_at", "received_at", "latitude", "longitude",
	"accuracy", "altitude", "speed_kmh", "heading", "distance_m", "activity", "battery",
	"is_charging", "network", "is_mock", "is_valid", "reject_reason", "source", "client_uuid",
]


# ----------------------------------------------------------------- evaluation
def evaluate(anchor, p, s):
	"""Pure function. anchor: dict(lat, lng, t, lt, acc, jumps) or None. p: normalised point.

	anchor lat/lng = last position where real movement was confirmed (kept while standing still,
	so GPS drift never accumulates); anchor lt = time of the last accepted point (used for the
	speed sanity check, so a long stationary period cannot hide a GPS jump).
	Returns (is_valid, reason, distance_m, activity, new_anchor)."""
	if p["mock"] and not cint(s.allow_mock_locations):
		return 0, "Fake GPS", 0.0, "Stationary", anchor
	if p["acc"] is not None and flt(p["acc"]) > flt(s.max_accuracy_meters):
		return 0, "Low accuracy", 0.0, "Stationary", anchor
	fresh = {"lat": p["lat"], "lng": p["lng"], "t": p["t"], "lt": p["t"], "acc": p["acc"], "jumps": 0}
	if not anchor:
		return 1, None, 0.0, "Stationary", fresh

	d = haversine(anchor["lat"], anchor["lng"], p["lat"], p["lng"])
	last_t = anchor.get("lt") or anchor.get("t")
	dt = (p["t"] - last_t).total_seconds() if last_t else 0
	tolerance = max(flt(p["acc"] or 0), flt(anchor.get("acc") or 0), 30)
	if 0 < dt <= 900 and d > 2 * tolerance and (d / dt) * 3.6 > flt(s.max_speed_kmh):
		jumps = cint(anchor.get("jumps")) + 1
		if jumps < 3:
			new_anchor = dict(anchor)
			new_anchor["jumps"] = jumps
			return 0, "Impossible jump", 0.0, "Stationary", new_anchor
		# three consecutive "jumps" agree with each other -> the old anchor was wrong; restart here
		return 1, None, 0.0, "Stationary", fresh

	threshold = max(flt(s.min_movement_meters), 0.6 * flt(p["acc"] or 0))
	if d < threshold:
		new_anchor = dict(anchor)
		new_anchor["jumps"] = 0
		if last_t is None or p["t"] > last_t:
			new_anchor["lt"] = p["t"]
		return 1, None, 0.0, "Stationary", new_anchor
	return 1, None, d, "Moving", fresh


def normalise(raw):
	"""Phone payload -> internal point dict, or None if unusable."""
	lat, lng = raw.get("lat", raw.get("latitude")), raw.get("lng", raw.get("longitude"))
	if not valid_coord(lat, lng):
		return None
	spd = raw.get("spd", raw.get("speed"))
	speed_kmh = None if spd in (None, "") or flt(spd) < 0 else flt(spd) * 3.6  # phone sends m/s
	bat = raw.get("bat", raw.get("battery"))
	return {
		"uuid": str(raw.get("uuid") or raw.get("client_uuid") or frappe.generate_hash(length=20))[:64],
		"t": to_system_datetime(raw.get("ts") or raw.get("timestamp")),
		"lat": round(float(lat), 7),
		"lng": round(float(lng), 7),
		"acc": None if raw.get("acc") in (None, "") else round(flt(raw.get("acc")), 1),
		"alt": None if raw.get("alt") in (None, "") else round(flt(raw.get("alt")), 1),
		"spd": None if speed_kmh is None else round(speed_kmh, 1),
		"hdg": None if raw.get("hdg") in (None, "") else round(flt(raw.get("hdg"))),
		"bat": None if bat in (None, "") else max(0, min(100, cint(bat))),
		"chg": 1 if raw.get("chg") in (1, True, "1", "true") else 0,
		"net": str(raw.get("net") or "")[:20],
		"mock": 1 if raw.get("mock") in (1, True, "1", "true") else 0,
		"src": str(raw.get("src") or "Background")[:20],
	}


def _load_anchor(session_name, fe):
	if session_name:
		raw = frappe.db.get_value("Duty Session", session_name, "last_anchor")
		if raw:
			try:
				a = json.loads(raw)
				a["t"] = get_datetime(a["t"])
				a["lt"] = get_datetime(a["lt"]) if a.get("lt") else a["t"]
				return a
			except Exception:
				pass
	if fe.last_latitude and fe.last_location_time:
		t = get_datetime(fe.last_location_time)
		return {"lat": fe.last_latitude, "lng": fe.last_longitude, "t": t, "lt": t, "acc": fe.last_accuracy, "jumps": 0}
	return None


def _dump_anchor(a):
	if not a:
		return None
	return json.dumps({**a, "t": str(a["t"]), "lt": str(a.get("lt") or a["t"])})


# ----------------------------------------------------------------- main entry
def ingest_points(field_employee, raw_points, heartbeat=None):
	"""Store a batch of points. Returns dict with processed uuids (safe for the phone to delete)."""
	from fibersoft_live_location.engine.session import session_for_time

	s = get_settings()
	raw_points = (raw_points or [])[:MAX_POINTS_PER_CALL]
	fe = frappe.db.get_value(
		"Field Employee",
		field_employee,
		["name", "employee_name", "tracking_enabled", "last_latitude", "last_longitude", "last_accuracy",
		 "last_location_time", "current_zones", "current_session", "current_status", "current_visit"],
		as_dict=True,
	)
	processed, points = [], []
	for raw in raw_points:
		p = normalise(raw or {})
		if p is None:
			if raw and raw.get("uuid"):
				processed.append(str(raw.get("uuid"))[:64])
			continue
		points.append(p)
	if not cint(fe.tracking_enabled):
		return {"processed": processed + [p["uuid"] for p in points], "accepted": 0, "duplicates": 0, "rejected": len(points), "tracking_enabled": 0}

	uuids = [p["uuid"] for p in points]
	existing = set()
	for i in range(0, len(uuids), 500):
		existing.update(frappe.get_all("Location Log", filters={"client_uuid": ["in", uuids[i:i + 500]]}, pluck="client_uuid"))
	new_points = sorted([p for p in points if p["uuid"] not in existing], key=lambda x: x["t"])
	processed.extend(uuids)

	if not new_points:
		_touch(fe, heartbeat)
		return {"processed": processed, "accepted": 0, "duplicates": len(existing), "rejected": 0, "tracking_enabled": 1}

	now = now_datetime()
	session_cache = {}
	anchors = {}
	rows = []
	per_session = {}
	trail = []
	latest_valid = None
	mock_seen = None
	for p in new_points:
		sess = session_for_time(field_employee, p["t"], session_cache)
		if sess not in anchors:
			anchors[sess] = _load_anchor(sess, fe)
		ok, reason, dist, activity, anchors[sess] = evaluate(anchors[sess], p, s)
		if p["mock"]:
			mock_seen = p
		rows.append(
			(
				frappe.generate_hash(length=12), now, now, frappe.session.user, frappe.session.user, 0, 0,
				field_employee, sess, p["t"], now, p["lat"], p["lng"], p["acc"] or 0, p["alt"] or 0, p["spd"] or 0,
				p["hdg"] or 0, round(dist, 1), activity, p["bat"] or 0, p["chg"], p["net"], p["mock"], ok, reason,
				p["src"], p["uuid"],
			)
		)
		if sess:
			agg = per_session.setdefault(sess, {"dist": 0.0, "n": 0, "rej": 0, "max": 0.0, "last": None})
			agg["n"] += 1
			agg["dist"] += dist if ok else 0
			agg["rej"] += 0 if ok else 1
			if ok and p["spd"] and p["spd"] <= flt(s.max_speed_kmh):
				agg["max"] = max(agg["max"], p["spd"])
			agg["last"] = p["t"] if not agg["last"] or p["t"] > agg["last"] else agg["last"]
		if ok:
			latest_valid = p
			trail.append([p["lat"], p["lng"]])

	frappe.db.bulk_insert("Location Log", LOG_FIELDS, rows, ignore_duplicates=True)

	for sess, agg in per_session.items():
		frappe.db.sql(
			"""update `tabDuty Session` set
				total_distance_km = ifnull(total_distance_km,0) + %(km)s,
				location_points = ifnull(location_points,0) + %(n)s,
				rejected_points = ifnull(rejected_points,0) + %(rej)s,
				max_speed_kmh = greatest(ifnull(max_speed_kmh,0), %(mx)s),
				last_point_time = greatest(ifnull(last_point_time, start_time), %(last)s),
				last_anchor = %(anchor)s
			where name = %(name)s""",
			{"km": round(agg["dist"] / 1000.0, 4), "n": agg["n"], "rej": agg["rej"], "mx": agg["max"],
			 "last": agg["last"], "anchor": _dump_anchor(anchors.get(sess)), "name": sess},
		)

	last_any = new_points[-1]
	values = {"last_ping": now, "gps_enabled": 1}
	if last_any["bat"] is not None:
		values.update({"last_battery": last_any["bat"], "last_is_charging": last_any["chg"]})
	if last_any["net"]:
		values["last_network"] = last_any["net"]
	if latest_valid and (not fe.last_location_time or latest_valid["t"] >= get_datetime(fe.last_location_time)):
		values.update(
			{
				"last_latitude": latest_valid["lat"],
				"last_longitude": latest_valid["lng"],
				"last_accuracy": latest_valid["acc"] or 0,
				"last_speed": latest_valid["spd"] or 0,
				"last_location_time": latest_valid["t"],
			}
		)
		zones = None
		try:
			from fibersoft_live_location.engine.zones import check_transitions

			zones = check_transitions(field_employee, fe.employee_name, latest_valid["lat"], latest_valid["lng"], fe.current_zones, latest_valid["t"])
		except Exception:
			frappe.log_error(title="Live Location: zone check failed")
		if zones is not None:
			values["current_zones"] = zones
	if heartbeat:
		values.update(_heartbeat_values(heartbeat))
	frappe.db.set_value("Field Employee", field_employee, values, update_modified=False)

	effective = dict(last_any)
	if heartbeat and heartbeat.get("bat") is not None:  # the heartbeat is the freshest battery reading
		effective["bat"] = max(0, min(100, cint(heartbeat.get("bat"))))
		effective["chg"] = 1 if heartbeat.get("chg") in (1, True, "1", "true") else 0
	_battery_and_mock_alerts(fe, effective, mock_seen, s)

	accepted = len(rows)
	payload = live_payload(field_employee)
	payload["trail"] = trail[-200:]
	realtime.publish("fll_location", payload, field_employee)
	return {"processed": processed, "accepted": accepted, "duplicates": len(existing), "rejected": sum(1 for r in rows if not r[23]), "tracking_enabled": 1}


def _heartbeat_values(hb):
	v = {"last_ping": now_datetime()}
	if hb.get("bat") is not None:
		v["last_battery"] = max(0, min(100, cint(hb.get("bat"))))
		v["last_is_charging"] = 1 if hb.get("chg") in (1, True, "1", "true") else 0
	if hb.get("net"):
		v["last_network"] = str(hb.get("net"))[:20]
	if hb.get("gps") is not None:
		v["gps_enabled"] = 1 if hb.get("gps") in (1, True, "1", "true") else 0
	if hb.get("app_version"):
		v["app_version"] = str(hb.get("app_version"))[:20]
	return v


def _touch(fe, heartbeat):
	values = {"last_ping": now_datetime()}
	if heartbeat:
		values.update(_heartbeat_values(heartbeat))
	frappe.db.set_value("Field Employee", fe.name, values, update_modified=False)


def _battery_and_mock_alerts(fe, last_point, mock_point, s):
	from fibersoft_live_location.engine.alerts import raise_alert

	if fe.current_status == "Off Duty":
		return
	today = str(last_point["t"].date())
	if last_point["bat"] is not None and not last_point["chg"] and last_point["bat"] <= cint(s.low_battery_percent):
		raise_alert(
			fe.name, "Low Battery",
			frappe._("{0}'s phone battery is at {1}%").format(fe.employee_name or fe.name, last_point["bat"]),
			latitude=last_point["lat"], longitude=last_point["lng"], dedupe=today, cooldown_minutes=240,
		)
	if mock_point and not cint(s.allow_mock_locations):
		raise_alert(
			fe.name, "Fake GPS",
			frappe._("A fake (mock) GPS location was detected on {0}'s phone. Those points were rejected.").format(fe.employee_name or fe.name),
			latitude=mock_point["lat"], longitude=mock_point["lng"], dedupe=today, cooldown_minutes=120,
		)


def handle_heartbeat(field_employee, hb):
	"""Status ping without a location (battery/network/GPS switch)."""
	from fibersoft_live_location.engine.alerts import raise_alert

	values = _heartbeat_values(hb or {})
	frappe.db.set_value("Field Employee", field_employee, values, update_modified=False)
	fe = frappe.db.get_value("Field Employee", field_employee, ["employee_name", "current_status"], as_dict=True)
	if values.get("gps_enabled") == 0 and fe.current_status != "Off Duty":
		raise_alert(
			field_employee, "GPS Disabled",
			frappe._("{0} switched off location (GPS) on the phone while on duty.").format(fe.employee_name or field_employee),
			cooldown_minutes=30,
		)
	realtime.publish("fll_location", live_payload(field_employee), field_employee)


# ----------------------------------------------------------------- live payload
def classify_status(fe, s=None, now=None):
	"""Dashboard status: Off Duty / Offline / On Break / On Visit / Moving / Stationary."""
	s = s or get_settings()
	now = now or now_datetime()
	status = fe.get("current_status") or "Off Duty"
	if status == "Off Duty":
		return "Off Duty"
	seen = get_datetime(fe.get("last_ping")) if fe.get("last_ping") else None
	if not seen or (now - seen) > timedelta(minutes=cint(s.offline_minutes) or 15) or not cint(fe.get("gps_enabled", 1)):
		return "Offline"
	if status == "On Break":
		return "On Break"
	if status == "On Visit":
		return "On Visit"
	loc_t = get_datetime(fe.get("last_location_time")) if fe.get("last_location_time") else None
	if loc_t and (now - loc_t) <= timedelta(minutes=5) and flt(fe.get("last_speed")) >= 3:
		return "Moving"
	return "Stationary"


LIVE_FIELDS = [
	"name", "employee_name", "image", "territory", "supervisor", "mobile_no", "current_status",
	"current_session", "current_visit", "last_latitude", "last_longitude", "last_accuracy", "last_speed",
	"last_location_time", "last_ping", "last_battery", "last_is_charging", "last_network", "gps_enabled",
	"tracking_enabled", "daily_visit_target", "app_version",
]


def live_payload(field_employee, fe=None, s=None):
	fe = fe or frappe.db.get_value("Field Employee", field_employee, LIVE_FIELDS, as_dict=True)
	s = s or get_settings()
	out = {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in fe.items()}
	out["field_employee"] = fe.name
	out["live_status"] = classify_status(fe, s)
	if fe.current_session:
		sess = frappe.db.get_value(
			"Duty Session", fe.current_session, ["total_distance_km", "start_time", "visits_count"], as_dict=True
		)
		if sess:
			out["distance_km"] = round(flt(sess.total_distance_km), 2)
			out["duty_start"] = str(sess.start_time)
	if fe.current_visit:
		out["current_customer"] = frappe.db.get_value("Customer Visit", fe.current_visit, "party_name")
	return out


# ----------------------------------------------------------------- rebuild
def rebuild_session_distances(session_name):
	"""Re-run the filter over a whole session in time order (fixes out-of-order offline uploads)."""
	s = get_settings()
	rows = frappe.db.sql(
		"""select name, recorded_at as t, latitude as lat, longitude as lng, accuracy as acc, is_mock as mock,
		distance_m, is_valid, activity from `tabLocation Log` where duty_session=%s order by recorded_at, creation""",
		session_name,
		as_dict=True,
	)
	anchor = None
	for r in rows:
		p = {"lat": r.lat, "lng": r.lng, "t": r.t, "acc": r.acc, "mock": cint(r.mock)}
		ok, reason, dist, activity, anchor = evaluate(anchor, p, s)
		if cint(r.is_valid) != ok or abs(flt(r.distance_m) - dist) > 0.5 or (r.activity or "") != activity:
			frappe.db.set_value(
				"Location Log", r.name,
				{"is_valid": ok, "reject_reason": reason, "distance_m": round(dist, 1), "activity": activity},
				update_modified=False,
			)
	frappe.db.set_value("Duty Session", session_name, "last_anchor", _dump_anchor(anchor), update_modified=False)
	return len(rows)
