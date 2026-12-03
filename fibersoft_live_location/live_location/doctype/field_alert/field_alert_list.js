frappe.listview_settings["Field Alert"] = {
	add_fields: ["severity", "status"],
	get_indicator(doc) {
		if (doc.status !== "Open") return [__(doc.status), "gray", `status,=,${doc.status}`];
		const map = { Critical: "red", Warning: "orange", Info: "blue" };
		return [__(doc.severity), map[doc.severity] || "orange", `severity,=,${doc.severity}`];
	},
};
