# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class FieldAlert(Document):
	def validate(self):
		if self.status in ("Acknowledged", "Resolved") and not self.acknowledged_by:
			self.acknowledged_by = frappe.session.user
			self.acknowledged_on = now_datetime()
