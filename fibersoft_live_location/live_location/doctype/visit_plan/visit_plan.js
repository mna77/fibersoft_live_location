frappe.ui.form.on("Visit Plan", {
	setup(frm) {
		frm.set_query("customer", "items", () => ({ filters: { disabled: 0 } }));
	},
	refresh(frm) {
		if (frm.is_new()) {
			frm.add_custom_button(__("Suggest Customers"), () => {
				if (!frm.doc.field_employee) return frappe.msgprint(__("Select the Field Employee first."));
				frappe.xcall("fibersoft_live_location.api.dashboard.suggest_plan", { field_employee: frm.doc.field_employee, plan_date: frm.doc.plan_date }).then((r) => {
					frm.clear_table("items");
					r.items.forEach((it) => frm.add_child("items", { customer: it.customer, customer_name: it.customer_name, sequence: it.sequence, planned_time: it.planned_time, leg_distance_km: it.leg_distance_km, remarks: it.remarks }));
					frm.refresh_field("items");
					frappe.show_alert({ message: __("{0} customers suggested · {1} km", [r.items.length, r.planned_distance_km]), indicator: "green" });
				});
			});
			return;
		}
		frm.add_custom_button(__("Optimise Route"), () => frm.call("optimize").then((r) => {
			frm.reload_doc();
			frappe.show_alert({ message: __("Route optimised: {0} km", [r.message.planned_distance_km]), indicator: "green" });
		}));
		frm.add_custom_button(__("Route Playback"), () => {
			frappe.route_options = { employee: frm.doc.field_employee, date: frm.doc.plan_date };
			frappe.set_route("live-map");
		});
	},
});
