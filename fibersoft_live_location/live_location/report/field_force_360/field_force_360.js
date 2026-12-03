// Field Force 360 — one report, ten views
const FLL_VIEWS = [
	"Live Employee Location",
	"Daily Movement History",
	"Employee Route History",
	"Customer Visit",
	"Attendance",
	"Distance Travelled",
	"Idle Time",
	"Territory Coverage",
	"Salesperson Performance",
	"GPS Tracking Compliance",
];
const FLL_STATUS_COLORS = {
	Moving: "#16a34a", Stationary: "#2563eb", "On Visit": "#9333ea", "On Break": "#f59e0b", Offline: "#dc2626", "Off Duty": "#94a3b8",
	Present: "#16a34a", Late: "#f59e0b", "Half Day": "#f59e0b", "Short Day": "#ea580c", Absent: "#dc2626", "On Leave": "#2563eb", "Weekly Off": "#94a3b8",
	Completed: "#16a34a", "Checked In": "#f59e0b", Cancelled: "#94a3b8", Active: "#16a34a", "Auto Closed": "#dc2626",
	A: "#16a34a", B: "#2563eb", C: "#f59e0b", D: "#dc2626",
};

frappe.query_reports["Field Force 360"] = {
	filters: [
		{ fieldname: "view", label: __("View"), fieldtype: "Select", options: FLL_VIEWS.join("\n"), default: "Salesperson Performance", reqd: 1,
			on_change: function () { frappe.query_reports["Field Force 360"].toggle(); frappe.query_report.refresh(); } },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -6), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "field_employee", label: __("Employee"), fieldtype: "Link", options: "Field Employee" },
		{ fieldname: "territory", label: __("Territory"), fieldtype: "Link", options: "Territory" },
		{ fieldname: "supervisor", label: __("Supervisor"), fieldtype: "Link", options: "User" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer", depends_on: "eval:doc.view=='Customer Visit'" },
	],

	toggle() {
		const view = frappe.query_report.get_filter_value("view");
		const dated = view !== "Live Employee Location";
		["from_date", "to_date"].forEach((f) => {
			const flt = frappe.query_report.get_filter(f);
			flt && flt.toggle(dated);
		});
	},

	onload(report) {
		setTimeout(() => this.toggle(), 300);
		report.page.add_inner_button(__("Live Map"), () => frappe.set_route("live-map"));
		report.page.add_inner_button(__("Route Playback"), () => {
			const emp = frappe.query_report.get_filter_value("field_employee");
			if (!emp) return frappe.msgprint(__("Select an Employee first."));
			frappe.route_options = { employee: emp, date: frappe.query_report.get_filter_value("to_date") };
			frappe.set_route("live-map");
		});
		report.page.add_inner_button(__("Print"), () => frappe.query_report.print_report({}));
		const quick = [
			[__("Today"), 0], [__("Yesterday"), 1], [__("Last 7 Days"), 6], [__("Last 30 Days"), 29], [__("This Month"), "m"],
		];
		quick.forEach(([label, d]) =>
			report.page.add_inner_button(label, () => {
				const t = frappe.datetime.get_today();
				let from = t, to = t;
				if (d === "m") from = frappe.datetime.month_start();
				else if (d === 1) from = to = frappe.datetime.add_days(t, -1);
				else from = frappe.datetime.add_days(t, -d);
				frappe.query_report.set_filter_value({ from_date: from, to_date: to });
			}, __("Period"))
		);
		frappe.realtime.on("fll_location", frappe.utils.debounce(() => {
			if (frappe.get_route()[1] === "Field Force 360" && frappe.query_report.get_filter_value("view") === "Live Employee Location") frappe.query_report.refresh();
		}, 15000));
	},

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		const f = column.fieldname;
		if (["status", "grade"].includes(f) && data[f] && FLL_STATUS_COLORS[data[f]]) {
			const c = FLL_STATUS_COLORS[data[f]];
			return `<span style="display:inline-flex;align-items:center;gap:4px;padding:0 8px;border-radius:10px;font-weight:600;font-size:11px;color:${c};background:${c}1f">● ${frappe.utils.escape_html(__(data[f]))}</span>`;
		}
		if (f === "map" && data.map) return data.map;
		if (f === "score" && data.score != null) {
			const s = data.score;
			const c = s >= 75 ? "#16a34a" : s >= 50 ? "#2563eb" : s >= 30 ? "#f59e0b" : "#dc2626";
			return `<div style="display:flex;align-items:center;gap:6px"><div style="width:46px;height:6px;background:#eef2f7;border-radius:4px;overflow:hidden"><div style="width:${s}%;height:100%;background:${c}"></div></div><b>${s}</b></div>`;
		}
		const red_if = { idle_pct: (v) => v >= 25, gps_compliance: (v) => v > 0 && v < 80, rejected_pct: (v) => v >= 10, minutes_since_seen: (v) => v >= 15, late_minutes: (v) => v > 0, battery: (v) => v !== null && v <= 15 };
		if (red_if[f] && data[f] != null && red_if[f](data[f])) return `<span style="color:#dc2626;font-weight:600">${value}</span>`;
		if (["visit_achievement", "sales_achievement", "coverage_pct", "plan_adherence"].includes(f) && data[f] != null) {
			const v = data[f];
			const c = v >= 100 ? "#16a34a" : v >= 60 ? "#2563eb" : "#dc2626";
			return `<span style="color:${c};font-weight:600">${value}</span>`;
		}
		if (f === "within_radius" && data.distance_from_customer_m != null && !data.within_radius) return `<span style="color:#dc2626">✕</span>`;
		return value;
	},
};
