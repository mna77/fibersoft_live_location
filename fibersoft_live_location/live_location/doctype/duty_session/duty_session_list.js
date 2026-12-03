frappe.listview_settings["Duty Session"] = {
	add_fields: ["status", "attendance_status"],
	get_indicator(doc) {
		const map = { Active: "green", "On Break": "orange", Completed: "blue", "Auto Closed": "red" };
		return [__(doc.status), map[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
