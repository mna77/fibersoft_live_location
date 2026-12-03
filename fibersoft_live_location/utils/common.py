from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime

try:
	from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
	ZoneInfo = None

SETTINGS = "Live Location Settings"

DEFAULTS = {
	"tracking_interval_seconds": 30,
	"distance_filter_meters": 20,
	"heartbeat_interval_seconds": 180,
	"max_accuracy_meters": 100,
	"max_speed_kmh": 180,
	"min_movement_meters": 15,
	"sync_interval_seconds": 60,
	"sync_batch_size": 200,
	"track_only_on_duty": 1,
	"allow_mock_locations": 0,
	"bind_to_device": 1,
	"work_start_time": "09:00:00",
	"work_end_time": "18:00:00",
	"late_grace_minutes": 15,
	"full_day_hours": 8,
	"half_day_hours": 4,
	"auto_close_after_hours": 16,
	"working_days": "Mon,Tue,Wed,Thu,Fri,Sat",
	"create_employee_checkin": 0,
	"break_types": "Lunch\nPrayer\nTea\nVehicle\nPersonal",
	"checkin_radius_meters": 200,
	"enforce_checkin_radius": 0,
	"auto_tag_customer_location": 1,
	"require_photo_on_checkout": 0,
	"max_photos_per_visit": 5,
	"long_visit_minutes": 90,
	"nearby_radius_km": 3,
	"visit_purposes": "Sales Call\nOrder Booking\nPayment Collection\nDelivery Follow-up\nComplaint\nNew Customer\nMerchandising\nOther",
	"visit_outcomes": "Order Received\nPayment Received\nFollow-up Needed\nNot Interested\nCustomer Not Available\nOther",
	"enable_alerts": 1,
	"idle_minutes": 25,
	"offline_minutes": 15,
	"low_battery_percent": 15,
	"alert_cooldown_minutes": 60,
	"stop_minutes": 5,
	"notify_supervisor": 1,
	"notify_managers": 1,
	"alert_on_zone_change": 1,
	"tile_url": "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
	"tile_attribution": "&copy; OpenStreetMap contributors &copy; CARTO",
	"default_latitude": 32.1877,
	"default_longitude": 74.1945,
	"default_zoom": 12,
	"dashboard_refresh_seconds": 45,
	"app_title": "Fibersoft Live Location",
	"brand_color": "#2563eb",
	"location_retention_days": 180,
	"allowance_per_km": 0,
}

STOP_RADIUS_M = 60


class _Settings(dict):
	__getattr__ = dict.get


def get_settings():
	"""Settings with defaults applied (cached per request)."""
	if getattr(frappe.local, "fll_settings", None) is not None:
		return frappe.local.fll_settings
	doc = frappe.get_cached_doc(SETTINGS)
	s = _Settings(DEFAULTS)
	for key in DEFAULTS:
		val = doc.get(key)
		if val not in (None, ""):
			s[key] = val
	s["settings_version"] = doc.get("settings_version") or ""
	frappe.local.fll_settings = s
	return s


def split_lines(text):
	return [x.strip() for x in (text or "").replace(",", "\n").splitlines() if x.strip()]


def system_tz():
	return frappe.utils.get_system_timezone()


def to_system_datetime(value):
	"""Accept epoch ms / epoch seconds / ISO 8601 (with or without tz) and
	return a naive datetime in the site's system timezone."""
	if value in (None, ""):
		return now_datetime()
	if isinstance(value, datetime):
		dt = value
	elif isinstance(value, (int, float)) or (isinstance(value, str) and value.replace(".", "", 1).isdigit()):
		v = float(value)
		if v > 1e12:
			v = v / 1000.0
		dt = datetime.fromtimestamp(v, tz=timezone.utc)
	else:
		s = str(value).strip().replace("Z", "+00:00")
		try:
			dt = datetime.fromisoformat(s)
		except ValueError:
			dt = get_datetime(s)
	if dt.tzinfo is not None and ZoneInfo:
		dt = dt.astimezone(ZoneInfo(system_tz())).replace(tzinfo=None)
	# never accept timestamps from the future (wrong phone clock)
	now = now_datetime()
	if dt > now + timedelta(minutes=5):
		dt = now
	return dt


def time_to_minutes(t):
	"""'09:30:00' / timedelta -> minutes after midnight."""
	if t is None:
		return 0
	if isinstance(t, timedelta):
		return t.total_seconds() / 60
	parts = str(t).split(":")
	h = cint(parts[0]) if parts else 0
	m = cint(parts[1]) if len(parts) > 1 else 0
	return h * 60 + m


def is_working_day(date, settings=None):
	settings = settings or get_settings()
	days = [d[:3].title() for d in split_lines(settings.working_days)]
	return getdate(date).strftime("%a") in days


def get_field_employee_for_user(user=None, throw=True):
	user = user or frappe.session.user
	name = frappe.db.get_value("Field Employee", {"user": user}, "name")
	if not name and throw:
		frappe.throw(
			frappe._("Your user is not set up as a Field Employee. Please contact your manager."),
			frappe.PermissionError,
		)
	return name


def r(v, digits=2):
	return round(flt(v), digits)
