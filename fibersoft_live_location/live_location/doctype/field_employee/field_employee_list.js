frappe.listview_settings["Field Employee"] = {
	add_fields: ["current_status", "tracking_enabled"],
	get_indicator(doc) {
		if (!doc.tracking_enabled) return [__("Tracking Off"), "gray", "tracking_enabled,=,0"];
		const map = { "On Duty": "blue", "On Break": "orange", "On Visit": "purple", "Off Duty": "gray" };
		return [__(doc.current_status || "Off Duty"), map[doc.current_status] || "gray", `current_status,=,${doc.current_status}`];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Live Map"), () => frappe.set_route("live-map"));
	},
};
