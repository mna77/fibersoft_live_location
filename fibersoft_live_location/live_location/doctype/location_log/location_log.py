# Copyright (c) 2026, Fibersoft and contributors
from frappe.model.document import Document


class LocationLog(Document):
	pass


def on_doctype_update():
	import frappe

	frappe.db.add_index("Location Log", ["field_employee", "recorded_at"])
	frappe.db.add_index("Location Log", ["duty_session", "recorded_at"])
