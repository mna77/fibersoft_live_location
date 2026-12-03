# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe import _
from frappe.model.document import Document


class FieldEmployee(Document):
	def validate(self):
		if not self.user:
			self.user = frappe.db.get_value("Employee", self.employee, "user_id")
		if not self.user:
			frappe.throw(_("Set a User (phone login) for this employee. You can link it on the Employee record (User ID)."))
		if self.supervisor and self.supervisor == self.user:
			frappe.throw(_("An employee cannot supervise themselves."))
		if not self.territory and self.sales_person:
			self.territory = frappe.db.get_value("Sales Person", self.sales_person, "territory") if frappe.get_meta("Sales Person").has_field("territory") else None

	def on_update(self):
		user = frappe.get_doc("User", self.user)
		if "Field Sales User" not in [r.role for r in user.roles]:
			user.flags.ignore_permissions = True
			user.add_roles("Field Sales User")
		from fibersoft_live_location.engine import realtime

		realtime.clear_cache()
