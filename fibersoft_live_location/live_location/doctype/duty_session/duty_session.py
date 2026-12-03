# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime


class DutySession(Document):
	def validate(self):
		if self.end_time and get_datetime(self.end_time) < get_datetime(self.start_time):
			frappe.throw(_("Duty End cannot be before Duty Start."))
		if not self.session_date and self.start_time:
			self.session_date = get_datetime(self.start_time).date()
		total = 0
		for b in self.breaks:
			if b.break_start and b.break_end:
				if get_datetime(b.break_end) < get_datetime(b.break_start):
					frappe.throw(_("Row {0}: break end is before break start.").format(b.idx))
				b.minutes = flt((get_datetime(b.break_end) - get_datetime(b.break_start)).total_seconds() / 60, 1)
				total += b.minutes
		self.break_minutes = round(total)

	def on_trash(self):
		fe = frappe.db.get_value("Field Employee", self.field_employee, "current_session")
		if fe == self.name:
			frappe.db.set_value("Field Employee", self.field_employee, {"current_session": None, "current_status": "Off Duty"})
