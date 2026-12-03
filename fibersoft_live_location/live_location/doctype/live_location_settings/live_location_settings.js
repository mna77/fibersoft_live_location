frappe.ui.form.on("Live Location Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Open Live Map"), () => frappe.set_route("live-map"));
		frm.add_custom_button(__("Field Employees"), () => frappe.set_route("List", "Field Employee"));
		frm.set_intro(__("Phones pick up changes automatically on their next sync."), "blue");
	},
});
