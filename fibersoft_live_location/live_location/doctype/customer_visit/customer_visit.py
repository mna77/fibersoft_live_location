# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime


class CustomerVisit(Document):
	def validate(self):
		if self.party_type == "Lead":
			if not self.lead:
				frappe.throw(_("Select a Lead."))
			self.customer = None
			self.party_name = frappe.db.get_value("Lead", self.lead, "company_name") or frappe.db.get_value("Lead", self.lead, "lead_name")
		else:
			if not self.customer:
				frappe.throw(_("Select a Customer."))
			self.lead = None
			self.party_name = frappe.db.get_value("Customer", self.customer, "customer_name")
			if not self.territory:
				self.territory = frappe.db.get_value("Customer", self.customer, "territory")
		if self.check_in_time and self.check_out_time:
			if get_datetime(self.check_out_time) < get_datetime(self.check_in_time):
				frappe.throw(_("Check-out cannot be before check-in."))
			self.duration_minutes = round((get_datetime(self.check_out_time) - get_datetime(self.check_in_time)).total_seconds() / 60, 1)
			if self.status == "Checked In":
				self.status = "Completed"
		if not self.visit_date and self.check_in_time:
			self.visit_date = get_datetime(self.check_in_time).date()

	def on_trash(self):
		if frappe.db.get_value("Field Employee", self.field_employee, "current_visit") == self.name:
			frappe.db.set_value("Field Employee", self.field_employee, "current_visit", None)
