// Fibersoft Live Location: live alert toasts anywhere in the desk (managers & supervisors only)
$(document).on("app_ready", function () {
	if (!frappe.boot || !frappe.user) return;
	const allowed = ["Live Location Manager", "Live Location Supervisor", "System Manager"].some((r) => frappe.user.has_role(r));
	if (!allowed || !frappe.realtime) return;
	frappe.realtime.on("fll_alert", (a) => {
		if ((frappe.get_route() || [])[0] === "live-map") return; // the dashboard shows its own toast
		const ind = a.severity === "Critical" ? "red" : a.severity === "Info" ? "blue" : "orange";
		frappe.show_alert(
			{
				message: `<a href="/app/live-map" class="fll-toast"><b>${frappe.utils.escape_html(a.alert_type)}</b> · ${frappe.utils.escape_html(a.message || "")}</a>`,
				indicator: ind,
			},
			a.severity === "Critical" ? 12 : 7
		);
	});
});

window.fll_map_assets = function () {
	const A = "/assets/fibersoft_live_location/vendor/";
	return new Promise((resolve) => {
		if (window.L && L.Draw) return resolve();
		frappe.require([A + "leaflet/leaflet.css", A + "leaflet/leaflet.js"], () => {
			L.Icon.Default.imagePath = A + "leaflet/images/";
			frappe.require([A + "leaflet-draw/leaflet.draw.css", A + "leaflet-draw/leaflet.draw.js"], resolve);
		});
	});
};

window.fll_settings_cache = null;
window.fll_map_settings = function () {
	if (window.fll_settings_cache) return Promise.resolve(window.fll_settings_cache);
	return frappe.xcall("fibersoft_live_location.api.dashboard.get_map_settings").then((s) => (window.fll_settings_cache = s));
};
