# Copyright (c) 2026, Fibersoft and contributors
import json
import math

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from fibersoft_live_location.utils.geo import polygon_area_sqkm, valid_coord


class GeoZone(Document):
	def validate(self):
		if self.shape == "Circle":
			if not valid_coord(self.center_latitude, self.center_longitude) or flt(self.radius_m) <= 0:
				frappe.throw(_("A circle zone needs a centre and a radius. Click on the map to place it."))
			self.area_sq_km = round(math.pi * (flt(self.radius_m) / 1000) ** 2, 3)
			return
		if not self.geojson:
			frappe.throw(_("Draw the zone on the map."))
		try:
			geo = json.loads(self.geojson)
		except ValueError:
			frappe.throw(_("Polygon is not valid JSON."))
		t = geo.get("type")
		if t == "Feature":
			geo = geo.get("geometry")
		if not geo or geo.get("type") not in ("Polygon", "MultiPolygon"):
			frappe.throw(_("Zone must be a Polygon."))
		self.geojson = json.dumps(geo)
		self.area_sq_km = round(polygon_area_sqkm(geo), 3)

	def on_update(self):
		from fibersoft_live_location.engine.zones import clear_cache

		clear_cache()

	def on_trash(self):
		from fibersoft_live_location.engine.zones import clear_cache

		clear_cache()
