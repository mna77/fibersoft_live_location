"""Geo zones (geofences): entry / exit detection."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from fibersoft_live_location.utils.geo import haversine, point_in_polygon

CACHE_KEY = "fll_geo_zones"


def get_zones():
	zones = frappe.cache().get_value(CACHE_KEY)
	if zones is None:
		zones = []
		for z in frappe.get_all(
			"Geo Zone",
			filters={"enabled": 1},
			fields=["name", "zone_type", "territory", "color", "alert_on_entry", "alert_on_exit", "shape",
					"center_latitude", "center_longitude", "radius_m", "geojson"],
		):
			geometry = None
			if z.shape != "Circle" and z.geojson:
				try:
					geometry = json.loads(z.geojson)
				except Exception:
					continue
			z["geometry"] = geometry
			z["employees"] = frappe.get_all(
				"Geo Zone Employee", filters={"parent": z.name, "parenttype": "Geo Zone"}, pluck="field_employee"
			)
			z.pop("geojson", None)
			zones.append(z)
		frappe.cache().set_value(CACHE_KEY, zones, expires_in_sec=600)
	return zones


def clear_cache(doc=None, method=None):
	frappe.cache().delete_value(CACHE_KEY)


def zone_contains(z, lat, lng):
	if z.get("shape") == "Circle":
		return flt(z.get("radius_m")) > 0 and haversine(lat, lng, z["center_latitude"], z["center_longitude"]) <= flt(z["radius_m"])
	return point_in_polygon(lat, lng, z.get("geometry"))


def zones_at(field_employee, lat, lng):
	out = []
	for z in get_zones():
		if z["employees"] and field_employee not in z["employees"]:
			continue
		if zone_contains(z, lat, lng):
			out.append(z["name"])
	return out


def check_transitions(field_employee, employee_name, lat, lng, previous_json, alert_time=None):
	"""Returns the new zones json. Raises entry/exit alerts."""
	from fibersoft_live_location.engine.alerts import raise_alert
	from fibersoft_live_location.utils.common import get_settings

	try:
		previous = set(json.loads(previous_json or "[]"))
	except Exception:
		previous = set()
	current = set(zones_at(field_employee, lat, lng))
	if current == previous:
		return None
	s = get_settings()
	by_name = {z["name"]: z for z in get_zones()}
	if cint(s.alert_on_zone_change):
		for name in current - previous:
			z = by_name.get(name)
			if z and (cint(z.get("alert_on_entry")) or z.get("zone_type") == "Restricted"):
				raise_alert(
					field_employee, "Zone Entry",
					_("{0} entered zone {1}").format(employee_name or field_employee, name),
					severity="Critical" if z.get("zone_type") == "Restricted" else "Info",
					latitude=lat, longitude=lng, reference_doctype="Geo Zone", reference_name=name,
					dedupe=f"in-{name}", cooldown_minutes=10, alert_time=alert_time,
				)
		for name in previous - current:
			z = by_name.get(name)
			if z and cint(z.get("alert_on_exit")):
				raise_alert(
					field_employee, "Zone Exit",
					_("{0} left zone {1}").format(employee_name or field_employee, name),
					latitude=lat, longitude=lng, reference_doctype="Geo Zone", reference_name=name,
					dedupe=f"out-{name}", cooldown_minutes=10, alert_time=alert_time,
				)
	return json.dumps(sorted(current))
