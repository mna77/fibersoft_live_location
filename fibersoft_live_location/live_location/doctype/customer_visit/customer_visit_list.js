frappe.listview_settings["Customer Visit"] = {
	add_fields: ["status", "within_radius"],
	get_indicator(doc) {
		const map = { "Checked In": "orange", Completed: "green", Cancelled: "gray" };
		return [__(doc.status), map[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
