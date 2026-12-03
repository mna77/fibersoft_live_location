frappe.ui.form.on("Duty Session", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Route Playback"), () => {
			frappe.route_options = { employee: frm.doc.field_employee, date: frm.doc.session_date };
			frappe.set_route("live-map");
		});
		frm.add_custom_button(__("Recalculate Totals"), () =>
			frappe.xcall("fibersoft_live_location.api.dashboard.recompute_session", { session: frm.doc.name }).then(() => { frm.reload_doc(); frappe.show_alert({ message: __("Totals recalculated"), indicator: "green" }); }));
		frm.add_custom_button(__("GPS Points"), () => frappe.set_route("List", "Location Log", { duty_session: frm.doc.name }));
	},
});
