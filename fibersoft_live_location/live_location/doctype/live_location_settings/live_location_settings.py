# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime


class LiveLocationSettings(Document):
	def validate(self):
		rules = {
			"tracking_interval_seconds": (5, 3600),
			"distance_filter_meters": (0, 1000),
			"heartbeat_interval_seconds": (30, 3600),
			"sync_interval_seconds": (10, 3600),
			"sync_batch_size": (10, 1000),
			"max_accuracy_meters": (10, 2000),
			"max_speed_kmh": (20, 1000),
			"offline_minutes": (3, 1440),
			"idle_minutes": (5, 1440),
		}
		for field, (lo, hi) in rules.items():
			v = cint(self.get(field))
			if v and not (lo <= v <= hi):
				frappe.throw(_("{0} must be between {1} and {2}").format(self.meta.get_label(field), lo, hi))
		if cint(self.heartbeat_interval_seconds) and cint(self.offline_minutes) * 60 <= cint(self.heartbeat_interval_seconds):
			frappe.throw(_("GPS Offline Alert must be longer than the Stationary Heartbeat, otherwise idle phones look offline."))
		self.settings_version = now_datetime().strftime("%Y%m%d%H%M%S")

	def on_update(self):
		frappe.local.fll_settings = None
