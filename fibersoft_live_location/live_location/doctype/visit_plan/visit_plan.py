# Copyright (c) 2026, Fibersoft and contributors
import frappe
from frappe import _
from frappe.model.document import Document


class VisitPlan(Document):
	def validate(self):
		dup = frappe.db.get_value(
			"Visit Plan",
			{"field_employee": self.field_employee, "plan_date": self.plan_date, "status": ["!=", "Cancelled"], "name": ["!=", self.name]},
			"name",
		)
		if dup and self.status != "Cancelled":
			frappe.throw(_("{0} already has visit plan {1} for this date.").format(self.employee_name or self.field_employee, dup))
		seen = set()
		rows = []
		for it in self.items:
			if it.customer in seen:
				continue
			seen.add(it.customer)
			rows.append(it)
		self.items = rows
		for i, it in enumerate(self.items, start=1):
			it.idx = i
			if not it.sequence:
				it.sequence = i
			if not it.latitude:
				it.latitude, it.longitude = frappe.db.get_value("Customer", it.customer, ["fll_latitude", "fll_longitude"]) or (None, None)
		if self.items:
			done = sum(1 for i in self.items if i.status == "Visited")
			self.completion = round(100.0 * done / len(self.items), 1)

	@frappe.whitelist()
	def optimize(self):
		from fibersoft_live_location.engine.planner import optimize_plan

		return optimize_plan(self.name)
