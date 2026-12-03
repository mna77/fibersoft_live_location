frappe.ui.form.on("Field Employee", {
	refresh(frm) {
		if (frm.is_new()) return;
		const colors = { "Off Duty": "gray", "On Duty": "blue", "On Break": "orange", "On Visit": "purple" };
		frm.page.set_indicator(__(frm.doc.current_status || "Off Duty"), colors[frm.doc.current_status] || "gray");
		frm.add_custom_button(__("Route Today"), () => {
			frappe.route_options = { employee: frm.doc.name, date: frappe.datetime.get_today() };
			frappe.set_route("live-map");
		}, __("View"));
		frm.add_custom_button(__("Field Force 360"), () => frappe.set_route("query-report", "Field Force 360", { field_employee: frm.doc.name }), __("View"));
		if (frm.doc.last_latitude) {
			frm.add_custom_button(__("Last Location (Google Maps)"), () => window.open(`https://www.google.com/maps?q=${frm.doc.last_latitude},${frm.doc.last_longitude}`), __("View"));
		}
		if (frappe.user.has_role("Live Location Manager") || frappe.user.has_role("System Manager")) {
			frm.add_custom_button(__("Reset Phone"), () => {
				frappe.confirm(__("Unlock this account so it can log in on a new phone?"), () =>
					frappe.xcall("fibersoft_live_location.api.dashboard.reset_device", { field_employee: frm.doc.name }).then(() => frm.reload_doc()));
			}, __("Phone"));
			frm.add_custom_button(__("Revoke Phone Access"), () => {
				frappe.confirm(__("Log this employee out of the phone app immediately? They will need to log in again."), () =>
					frappe.xcall("fibersoft_live_location.api.dashboard.reset_device", { field_employee: frm.doc.name, revoke_access: 1 }).then(() => frm.reload_doc()));
			}, __("Phone"));
		}
	},
	employee(frm) {
		if (frm.doc.employee && !frm.doc.user) {
			frappe.db.get_value("Employee", frm.doc.employee, "user_id").then(({ message }) => {
				if (message && message.user_id) frm.set_value("user", message.user_id);
				else frappe.show_alert({ message: __("This employee has no User ID. Create a user for the phone login."), indicator: "orange" });
			});
		}
	},
});
