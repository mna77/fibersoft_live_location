// Fibersoft Live Location — real-time field force dashboard (v1.1)
frappe.pages["live-map"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Live Map"), single_column: true });
	wrapper.fll = new window.FLLDashboard(page, wrapper);
};
frappe.pages["live-map"].on_page_show = function (wrapper) {
	wrapper.fll && wrapper.fll.on_show();
};

(function () {
	const A = "/assets/fibersoft_live_location/vendor/";
	const API = "fibersoft_live_location.api.dashboard.";
	const STATUS = { Moving: "#16a34a", Stationary: "#2563eb", "On Visit": "#9333ea", "On Break": "#f59e0b", Offline: "#dc2626", "Off Duty": "#94a3b8" };
	const STATUS_ORDER = ["Moving", "On Visit", "Stationary", "On Break", "Offline", "Off Duty"];
	const SEV = { Critical: "#dc2626", Warning: "#f59e0b", Info: "#2563eb" };
	const LEVEL = { success: "#16a34a", warning: "#f59e0b", danger: "#dc2626", info: "#2563eb" };
	const TRAIL_COLORS = ["#2563eb", "#9333ea", "#0d9488", "#ea580c", "#db2777", "#4f46e5", "#16a34a", "#ca8a04", "#0891b2", "#be123c"];
	const STYLES = {
		default: { label: __("Default"), url: null, bg: "#e8eef6" },
		light: { label: __("Light"), url: "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", attr: "&copy; OpenStreetMap contributors &copy; CARTO", bg: "#f2f2f0" },
		streets: { label: __("Streets"), url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attr: "&copy; OpenStreetMap contributors", bg: "#e7dfcf" },
		satellite: { label: __("Satellite"), url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", attr: "Tiles &copy; Esri", bg: "#3b4a3a" },
	};

	// Feather-style icons (stroke)
	const P = {
		users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
		duty: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
		moving: '<path d="M5 17h14l-1.5-6.5A2 2 0 0 0 15.6 9H8.4a2 2 0 0 0-1.9 1.5z"/><circle cx="7.5" cy="17.5" r="1.5"/><circle cx="16.5" cy="17.5" r="1.5"/>',
		pin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
		store: '<path d="M3 9l1.5-5h15L21 9"/><path d="M4 9v11h16V9"/><path d="M3 9a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0"/><path d="M10 20v-5h4v5"/>',
		coffee: '<path d="M18 8h1a4 4 0 0 1 0 8h-1"/><path d="M2 8h16v9a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4V8z"/><path d="M6 1v3M10 1v3M14 1v3"/>',
		wifioff: '<path d="M1 1l22 22"/><path d="M16.72 11.06A10.94 10.94 0 0 1 19 12.55M5 12.55a10.94 10.94 0 0 1 5.17-2.39M10.71 5.05A16 16 0 0 1 22.58 9M1.42 9a15.91 15.91 0 0 1 4.7-2.88M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1"/>',
		route: '<circle cx="6" cy="19" r="3"/><circle cx="18" cy="5" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/>',
		check: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/>',
		bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
		map: '<path d="M1 6v16l7-4 8 4 7-4V2l-7 4-8-4-7 4z"/><path d="M8 2v16M16 6v16"/>',
		play: '<path d="M5 3l14 9-14 9V3z"/>',
		layers: '<path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5M2 12l10 5 10-5"/>',
		trophy: '<path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0V4z"/><path d="M17 5h3v2a3 3 0 0 1-3 3M7 5H4v2a3 3 0 0 0 3 3"/>',
		calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
		spark: '<path d="M12 3l1.9 5.8L20 10l-6.1 1.2L12 17l-1.9-5.8L4 10l6.1-1.2z"/><path d="M19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z"/>',
		gantt: '<path d="M3 6h9M7 12h12M5 18h8"/>',
		refresh: '<path d="M23 4v6h-6"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
		full: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
		gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
		sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
		print: '<path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
		search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
		chart: '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
		target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
		fit: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
		list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
		grid: '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>',
		rows: '<path d="M3 5h18M3 10h18M3 15h18M3 20h18"/>',
		download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5M12 15V3"/>',
		phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z"/>',
		user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
		x: '<path d="M18 6L6 18M6 6l12 12"/>',
		gauge: '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
		signal: '<path d="M2 20h.01M7 20v-4M12 20v-8M17 20V8M22 4v16"/>',
		clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
		crosshair: '<circle cx="12" cy="12" r="10"/><path d="M22 12h-4M6 12H2M12 6V2M12 22v-4"/>',
		battery: '<rect x="1" y="6" width="18" height="12" rx="2"/><path d="M23 13v-2"/>',
		alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
		shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
		up: '<path d="M23 6l-9.5 9.5-5-5L1 18"/><path d="M17 6h6v6"/>',
		down: '<path d="M23 18l-9.5-9.5-5 5L1 6"/><path d="M17 18h6v-6"/>',
		info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
		eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
		tag: '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><path d="M7 7h.01"/>',
		volume: '<path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"/>',
		pause: '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
	};
	const ic = (n, cls = "i") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${P[n] || ""}</svg>`;
	const ALERT_ICON = { Idle: "pause", "GPS Offline": "wifioff", "GPS Disabled": "wifioff", "Low Battery": "battery", "Fake GPS": "shield", "Zone Entry": "map", "Zone Exit": "map", "Missed Visit": "calendar", "Late Duty Start": "clock", "Long Visit": "store", "Out Of Radius Check-in": "crosshair", "Duty Auto Closed": "duty" };
	const LEVEL_ICON = { success: "trophy", warning: "alert", danger: "shield", info: "info" };
	const STATUS_ICON = { Moving: "moving", Stationary: "pin", "On Visit": "store", "On Break": "coffee", Offline: "wifioff", "Off Duty": "duty" };

	const esc = (s) => frappe.utils.escape_html(s == null ? "" : String(s));
	const hm = (dt) => (dt ? String(dt).substr(11, 5) : "");
	const fmtMin = (m) => { m = Math.round(m || 0); return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`; };
	const ago = (mins) => {
		if (mins == null) return __("never");
		if (mins < 1) return __("just now");
		if (mins < 60) return __("{0}m ago", [Math.round(mins)]);
		if (mins < 1440) return __("{0}h ago", [Math.floor(mins / 60)]);
		return __("{0}d ago", [Math.floor(mins / 1440)]);
	};
	const initials = (n) => (n || "?").split(" ").filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join("");
	const toDate = (s) => new Date(String(s).replace(" ", "T"));
	const minsOfDay = (s) => { const d = toDate(s); return d.getHours() * 60 + d.getMinutes(); };
	const today = () => frappe.datetime.get_today();
	const money = (v) => format_currency(v || 0, frappe.boot.sysdefaults.currency);
	const PREF_KEY = "fll_dashboard_prefs_v1";
	const DEFAULT_PREFS = { style: "default", labels: true, cluster: true, trails: false, follow: false, sound: true, view: "list", refresh: 0, heading: true };

	window.FLLDashboard = class FLLDashboard {
		constructor(page, wrapper) {
			this.page = page;
			this.wrapper = wrapper;
			this.emps = {};
			this.markers = {};
			this.filter = null;
			this.search = "";
			this.sort = "status";
			this.selected = null;
			this.fetched_at = Date.now();
			this.tab = "live";
			this.inited = {};
			this.alerts_unread = 0;
			this.maps = [];
			this.prefs = this.load_prefs();
			this.$root = $('<div class="fll"></div>').appendTo(page.main);
			this.$root.html(`<div class="fll-empty">${ic("map")}${__("Loading live map…")}</div>`);
			Promise.all([this.load_libs(), frappe.xcall(API + "get_config")])
				.then(([, cfg]) => {
					this.cfg = cfg;
					this.$root[0].style.setProperty("--fll-brand", cfg.brand_color || "#2563eb");
					this.page.set_title(window.innerWidth < 768 ? __("Live Map") : cfg.app_title || __("Live Map"));
					this.render();
					this.bind_realtime();
					this.refresh();
					this.handle_route_options();
					this.start_timer();
					this.tick = setInterval(() => this.is_visible() && this.render_list(), 30000);
				})
				.catch((e) => {
					console.error(e);
					this.$root.html(`<div class="fll-empty">${ic("alert")}${__("Could not load the live dashboard.")}</div>`);
				});
		}

		// ------------------------------------------------------------ prefs
		load_prefs() {
			try {
				return Object.assign({}, DEFAULT_PREFS, JSON.parse(localStorage.getItem(PREF_KEY) || "{}"));
			} catch (e) {
				return Object.assign({}, DEFAULT_PREFS);
			}
		}
		save_prefs() {
			try { localStorage.setItem(PREF_KEY, JSON.stringify(this.prefs)); } catch (e) { /* storage unavailable */ }
		}
		start_timer() {
			clearInterval(this.timer);
			const secs = this.prefs.refresh || this.cfg.refresh_seconds || 45;
			this.timer = setInterval(() => this.is_visible() && this.refresh(true), secs * 1000);
		}

		is_visible() {
			return frappe.get_route()[0] === "live-map" && !document.hidden;
		}
		on_show() {
			if (!this.cfg) return;
			this.handle_route_options();
			setTimeout(() => this.maps_resize(), 50);
		}
		handle_route_options() {
			const ro = frappe.route_options;
			if (ro && (ro.employee || ro.field_employee)) {
				const emp = ro.employee || ro.field_employee;
				const date = ro.date || today();
				frappe.route_options = null;
				this.open_playback(emp, date);
			}
		}
		load_libs() {
			return new Promise((resolve) => {
				if (window.L && L.heatLayer && L.markerClusterGroup) return resolve();
				frappe.require([A + "leaflet/leaflet.css", A + "leaflet/leaflet.js"], () => {
					L.Icon.Default.imagePath = A + "leaflet/images/";
					frappe.require([A + "MarkerCluster.css", A + "MarkerCluster.Default.css", A + "leaflet.markercluster.js", A + "leaflet-heat.js"], resolve);
				});
			});
		}

		// ------------------------------------------------------------ layout
		render() {
			const tabs = [
				["live", "map", __("Live Map")],
				["timeline", "gantt", __("Team Timeline")],
				["playback", "play", __("Route Playback")],
				["coverage", "layers", __("Coverage")],
				["leaderboard", "trophy", __("Leaderboard")],
				["planner", "calendar", __("Visit Planner")],
				["alerts", "bell", __("Alerts") + ' <span class="fll-badge" data-alert-badge style="display:none">0</span>'],
				["insights", "spark", __("Insights")],
			];
			this.$root.html(`
				<div class="fll-toolbar">
					<div class="fll-title">
						<span class="fll-live" data-live><i></i><span>${__("Connecting")}</span></span>
						<span class="fll-stamp">${ic("clock")}<span data-updated>—</span></span>
					</div>
					<div class="fll-filters">
						<div data-f-territory></div>
						${this.cfg.is_manager && this.cfg.supervisors.length ? `<select class="fll-select" data-f-supervisor><option value="">${__("All supervisors")}</option>${this.cfg.supervisors.map((s) => `<option>${esc(s)}</option>`).join("")}</select>` : ""}
						<button class="fll-btn" data-act="options" title="${__("Display options")}">${ic("sliders")}<span class="hide-sm">${__("Display")}</span></button>
						<button class="fll-btn icon" data-act="refresh" title="${__("Refresh")}">${ic("refresh")}</button>
						<button class="fll-btn icon" data-act="report" title="${__("Field Force 360 report")}">${ic("chart")}</button>
						<button class="fll-btn icon" data-act="print" title="${__("Print")}">${ic("print")}</button>
						${this.cfg.is_manager ? `<button class="fll-btn icon" data-act="settings" title="${__("Settings")}">${ic("gear")}</button>` : ""}
					</div>
				</div>
				<div class="fll-kpis" data-kpis></div>
				<div class="fll-tabs">${tabs.map(([k, i, l]) => `<div class="fll-tab ${k === "live" ? "active" : ""}" data-tab="${k}">${ic(i)}<span class="tx">${l}</span></div>`).join("")}</div>
				<div class="fll-pane active" data-pane="live">${this.tpl_live()}</div>
				<div class="fll-pane" data-pane="timeline">${this.tpl_timeline()}</div>
				<div class="fll-pane" data-pane="playback">${this.tpl_playback()}</div>
				<div class="fll-pane" data-pane="coverage">${this.tpl_coverage()}</div>
				<div class="fll-pane" data-pane="leaderboard">${this.tpl_leaderboard()}</div>
				<div class="fll-pane" data-pane="planner">${this.tpl_planner()}</div>
				<div class="fll-pane" data-pane="alerts">${this.tpl_alerts()}</div>
				<div class="fll-pane" data-pane="insights">${this.tpl_insights()}</div>`);

			// floating layers live on <body> so they always appear above the navbar
			$("body > .fll-drawer, body > .fll-drawer-bg, body > .fll-pop-menu").remove();
			this.$drawerBg = $('<div class="fll-drawer-bg"></div>').appendTo("body");
			this.$drawer = $('<div class="fll-drawer"></div>').appendTo("body");
			this.$menu = $('<div class="fll-pop-menu"></div>').appendTo("body");
			this.$drawer[0].style.setProperty("--fll-brand", this.cfg.brand_color || "#2563eb");
			this.$menu[0].style.setProperty("--fll-brand", this.cfg.brand_color || "#2563eb");
			this.$drawer.add(this.$menu).addClass("fll");
			this.$drawerBg.on("click", () => this.close_drawer());
			$(document).on("keydown.fll", (e) => e.key === "Escape" && (this.close_drawer(), this.close_menu()));
			$(document).on("mousedown.fll touchstart.fll", (e) => {
				if (this.$menu.hasClass("open") && !$(e.target).closest(".fll-pop-menu, [data-act=options]").length) this.close_menu();
			});
			frappe.router && frappe.router.on && frappe.router.on("change", () => { if (!this.is_visible()) { this.close_drawer(); this.close_menu(); } });

			this.territory = frappe.ui.form.make_control({
				parent: this.$root.find("[data-f-territory]"),
				df: { fieldtype: "Link", options: "Territory", placeholder: __("All territories"), fieldname: "territory", change: () => this.on_filter_change() },
				render_input: true,
			});
			this.$root.find("[data-f-supervisor]").on("change", () => this.on_filter_change());
			this.$root.on("click", "[data-tab]", (e) => this.show_tab($(e.currentTarget).data("tab")));
			this.$root.on("click", "[data-act=refresh]", () => this.refresh());
			this.$root.on("click", "[data-act=print]", () => window.print());
			this.$root.on("click", "[data-act=settings]", () => frappe.set_route("Form", "Live Location Settings"));
			this.$root.on("click", "[data-act=report]", () => frappe.set_route("query-report", "Field Force 360"));
			this.$root.on("click", "[data-act=options]", (e) => this.toggle_menu(e.currentTarget));
			this.$root.on("click", ".fll-kpi", (e) => this.on_kpi($(e.currentTarget).data("k")));
			this.$root.one("click", () => this.unlock_audio());
			this.init_live();
		}

		filters() {
			return { territory: this.territory ? this.territory.get_value() : "", supervisor: this.$root.find("[data-f-supervisor]").val() || "" };
		}
		on_filter_change() {
			this.refresh();
			if (this.inited.leaderboard) this.load_leaderboard();
			if (this.inited.insights) this.load_insights();
			if (this.inited.coverage) this.load_coverage();
			if (this.inited.timeline) this.load_timeline();
			if (this.show_customers) this.load_customers();
			if (this.prefs.trails) this.load_trails();
		}
		show_tab(tab) {
			this.tab = tab;
			this.$root.find(".fll-tab").removeClass("active").filter(`[data-tab=${tab}]`).addClass("active");
			this.$root.find(".fll-pane").removeClass("active").filter(`[data-pane=${tab}]`).addClass("active");
			const tabEl = this.$root.find(`.fll-tab[data-tab=${tab}]`)[0];
			tabEl && tabEl.scrollIntoView && tabEl.scrollIntoView({ block: "nearest", inline: "nearest" });
			if (!this.inited[tab]) {
				this.inited[tab] = true;
				const init = { timeline: "init_timeline", playback: "init_playback", coverage: "init_coverage", leaderboard: "init_leaderboard", planner: "init_planner", alerts: "init_alerts", insights: "init_insights" }[tab];
				init && this[init]();
			}
			if (tab === "alerts") {
				this.alerts_unread = 0;
				this.update_badge();
				this.load_alerts();
			}
			setTimeout(() => this.maps_resize(), 30);
		}
		maps_resize() {
			this.maps.forEach((m) => m.invalidateSize());
		}
		make_map(el, opts = {}) {
			const map = L.map(el, { zoomControl: true, attributionControl: true, ...opts }).setView(this.cfg.center, this.cfg.zoom);
			map._fllTiles = null;
			this.apply_style_to(map);
			this.maps.push(map);
			return map;
		}
		apply_style_to(map) {
			const st = STYLES[this.prefs.style] || STYLES.default;
			if (map._fllTiles) map.removeLayer(map._fllTiles);
			map._fllTiles = L.tileLayer(st.url || this.cfg.tile_url, { attribution: st.attr || this.cfg.tile_attribution, maxZoom: 19, subdomains: "abcd" }).addTo(map);
		}

		// ------------------------------------------------------------ display options menu
		toggle_menu(anchor) {
			if (this.$menu.hasClass("open")) return this.close_menu();
			this.render_menu();
			const r = anchor.getBoundingClientRect();
			this.$menu.css({ top: r.bottom + 6, left: Math.max(8, Math.min(window.innerWidth - 300, r.right - 290)) }).addClass("open");
		}
		close_menu() {
			this.$menu && this.$menu.removeClass("open");
		}
		render_menu() {
			const p = this.prefs;
			const opt = (k, icon, label, hint) => `<div class="fll-opt ${p[k] ? "on" : ""}" data-pref="${k}">${ic(icon)}<div class="tx">${label}${hint ? `<div class="faint" style="font-size:10.5px">${hint}</div>` : ""}</div><span class="fll-switch"></span></div>`;
			this.$menu.html(`
				<h6>${__("Map style")}</h6>
				<div class="fll-styles">${Object.entries(STYLES).map(([k, s]) => `<div class="fll-style ${p.style === k ? "on" : ""}" data-style="${k}" style="background:${s.bg};color:${k === "satellite" ? "#fff" : "#334155"}">${s.label}</div>`).join("")}</div>
				<h6>${__("Map")}</h6>
				${opt("labels", "tag", __("Name labels on markers"))}
				${opt("cluster", "layers", __("Group nearby markers"), __("Turn off to see every person separately"))}
				${opt("trails", "route", __("Show everyone's route today"))}
				${opt("heading", "gauge", __("Direction arrow when moving"))}
				${opt("follow", "crosshair", __("Follow selected person"), __("Map keeps the selected person in view"))}
				<h6>${__("Alerts & refresh")}</h6>
				${opt("sound", "volume", __("Sound on new alerts"))}
				<div class="fll-opt" style="cursor:default">${ic("refresh")}<div class="tx">${__("Fallback refresh")}</div>
					<select class="fll-select" data-pref-refresh style="height:26px">${[[0, __("Default")], [30, "30s"], [60, "1 min"], [120, "2 min"], [300, "5 min"]].map(([v, l]) => `<option value="${v}" ${+p.refresh === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
				<div class="faint" style="font-size:10.5px;margin:6px 4px 0">${__("Saved on this browser.")}</div>`);
			this.$menu.find("[data-pref]").on("click", (e) => {
				const k = $(e.currentTarget).data("pref");
				this.prefs[k] = !this.prefs[k];
				$(e.currentTarget).toggleClass("on", this.prefs[k]);
				this.save_prefs();
				this.apply_pref(k);
			});
			this.$menu.find("[data-style]").on("click", (e) => {
				this.prefs.style = $(e.currentTarget).data("style");
				this.save_prefs();
				this.$menu.find("[data-style]").removeClass("on");
				$(e.currentTarget).addClass("on");
				this.maps.forEach((m) => this.apply_style_to(m));
			});
			this.$menu.find("[data-pref-refresh]").on("change", (e) => {
				this.prefs.refresh = +e.target.value;
				this.save_prefs();
				this.start_timer();
			});
		}
		apply_pref(k) {
			if (k === "labels") this.$root.find("[data-map=live]").toggleClass("fll-nolabels", !this.prefs.labels);
			if (k === "cluster") this.rebuild_markers();
			if (k === "trails") this.prefs.trails ? this.load_trails() : this.allTrails.clearLayers();
			if (k === "heading") this.render_markers();
			this.$root.find("[data-act=trails]").toggleClass("on", !!this.prefs.trails);
		}

		// ------------------------------------------------------------ KPIs
		render_kpis(s) {
			const pct = (a, b) => (b ? Math.min(100, Math.round((100 * a) / b)) : 0);
			const plan = s.visits_planned || s.visits_total;
			const seg = STATUS_ORDER.map((st) => {
				const n = { Moving: s.moving, Stationary: s.stationary, "On Visit": s.on_visit, "On Break": s.on_break, Offline: s.offline, "Off Duty": s.off_duty }[st] || 0;
				return n ? `<i style="width:${(100 * n) / (s.total || 1)}%;background:${STATUS[st]}" title="${__(st)}: ${n}"></i>` : "";
			}).join("");
			const cards = [
				{ k: "total", icon: "users", v: s.total, l: __("Sales Team"), c: "#0ea5e9", seg, tip: __("Click to show everyone") },
				{ k: "active", icon: "duty", v: s.active, l: __("On Duty"), c: "#2563eb", tag: `${pct(s.active, s.total)}%`, s: __("{0} off duty", [s.off_duty]) },
				{ k: "Moving", icon: "moving", v: s.moving, l: __("Moving"), c: STATUS.Moving, s: __("driving or walking") },
				{ k: "Stationary", icon: "pin", v: s.stationary, l: __("Stationary"), c: "#0284c7", s: __("standing still") },
				{ k: "On Visit", icon: "store", v: s.on_visit, l: __("On Visit"), c: STATUS["On Visit"], s: __("at customers now") },
				{ k: "On Break", icon: "coffee", v: s.on_break, l: __("On Break"), c: STATUS["On Break"], s: __("lunch, prayer, tea") },
				{ k: "Offline", icon: "wifioff", v: s.offline, l: __("GPS Offline"), c: STATUS.Offline, s: __("silent > {0} min", [this.cfg.offline_minutes]), tag: s.offline ? "!" : "" },
				{ k: "km", icon: "route", v: `${s.distance_km}<small> km</small>`, l: __("Distance"), c: "#0d9488", s: __("avg {0} h worked", [s.avg_hours]) },
				{ k: "visits", icon: "check", v: `${s.visits_done}<small>/${plan}</small>`, l: __("Visits"), c: "#7c3aed", tag: plan ? `${pct(s.visits_done, plan)}%` : "", bar: pct(s.visits_done, plan) },
				{ k: "alerts", icon: "bell", v: s.open_alerts, l: __("Alerts"), c: "#e11d48", s: __("today, not acknowledged") },
			];
			const active = (k) => this.filter === k || (this.filter === "__active" && k === "active");
			this.$root.find("[data-kpis]").html(
				cards.map((c) => `<div class="fll-kpi ${active(c.k) ? "active" : ""}" data-k="${c.k}" style="--k:${c.c}" title="${esc(c.tip || "")}">
					<div class="top"><span class="ic">${ic(c.icon)}</span><span class="l">${c.l}</span></div>
					<div class="v"><span>${c.v}</span>${c.tag ? `<span class="tag">${c.tag}</span>` : ""}</div>
					${c.seg != null ? `<div class="bar">${c.seg}</div>` : c.bar != null ? `<div class="bar"><i style="width:${c.bar}%"></i></div>` : `<div class="s">${c.s}</div>`}
				</div>`).join("")
			);
			this.render_chips(s);
		}
		on_kpi(k) {
			if (k === "km" || k === "visits") return this.show_tab("leaderboard");
			if (k === "alerts") return this.show_tab("alerts");
			this.show_tab("live");
			this.set_filter(k === "total" ? null : k === "active" ? "__active" : k);
		}
		set_filter(f) {
			this.filter = this.filter === f ? null : f;
			this.render_kpis(this.summary);
			this.render_list();
			this.render_markers(true);
		}
		render_chips(s) {
			const counts = { Moving: s.moving, Stationary: s.stationary, "On Visit": s.on_visit, "On Break": s.on_break, Offline: s.offline };
			this.$root.find("[data-chips]").html(
				Object.entries(counts).map(([st, n]) => `<span class="fll-chip ${this.filter === st ? "on" : ""}" data-chip="${st}" style="--sc:${STATUS[st]}"><b></b>${__(st)} <span class="n">${n}</span></span>`).join("")
			);
		}

		// ------------------------------------------------------------ LIVE
		tpl_live() {
			const view = this.prefs.view;
			return `<div class="fll-live-grid">
				<div class="fll-map-wrap">
					<div class="fll-map ${this.prefs.labels ? "" : "fll-nolabels"}" data-map="live"></div>
					<div class="fll-maptools">
						<button class="fll-btn sm" data-act="nearest" title="${__("Find the nearest salesperson to a customer")}">${ic("target")}<span>${__("Nearest")}</span></button>
						<button class="fll-btn sm icon" data-act="fit" title="${__("Show everyone")}">${ic("fit")}</button>
						<button class="fll-btn sm icon ${this.prefs.trails ? "on" : ""}" data-act="trails" title="${__("Everyone's route today")}">${ic("route")}</button>
						<button class="fll-btn sm icon" data-act="fullscreen" title="${__("Full screen map")}">${ic("full")}</button>
					</div>
					<div class="fll-chips" data-chips></div>
				</div>
				<div class="fll-panel">
					<div class="fll-panel-head">
						<span class="t">${ic("users")}${__("Team")} <span class="muted" data-count></span></span>
						<div class="fll-seg" data-view>
							<button data-v="list" class="${view === "list" ? "on" : ""}" title="${__("List")}">${ic("list")}</button>
							<button data-v="grid" class="${view === "grid" ? "on" : ""}" title="${__("Cards")}">${ic("grid")}</button>
							<button data-v="compact" class="${view === "compact" ? "on" : ""}" title="${__("Compact")}">${ic("rows")}</button>
						</div>
						<button class="fll-btn sm icon" data-act="search-toggle" title="${__("Search")}">${ic("search")}</button>
						<button class="fll-btn sm icon" data-act="team-csv" title="${__("Download team list")}">${ic("download")}</button>
						<div style="display:flex;gap:6px;width:100%">
							<select class="fll-select" data-sort style="flex:1;height:26px">
								<option value="status">${__("Sort: Status")}</option><option value="name">${__("Sort: Name")}</option>
								<option value="distance">${__("Sort: Km today")}</option><option value="visits">${__("Sort: Visits")}</option>
								<option value="seen">${__("Sort: Last update")}</option><option value="battery">${__("Sort: Battery")}</option></select>
						</div>
						<input class="fll-input" data-search placeholder="${__("Search name, territory or customer")}" style="display:none;width:100%;height:28px">
					</div>
					<div class="fll-list ${view === "list" ? "" : view}" data-list></div>
				</div></div>`;
		}

		init_live() {
			const $p = this.$root.find("[data-pane=live]");
			this.map = this.make_map($p.find("[data-map=live]")[0]);
			this.allTrails = L.layerGroup().addTo(this.map);
			this.trailLayer = L.layerGroup().addTo(this.map);
			this.nearLayer = L.layerGroup().addTo(this.map);
			this.customerLayer = L.layerGroup();
			this.zoneLayer = L.layerGroup();
			this.rebuild_markers(true);
			L.control.layers(null, { [__("Customers")]: this.customerLayer, [__("Geo zones")]: this.zoneLayer, [__("Selected route")]: this.trailLayer }, { collapsed: true, position: "topright" }).addTo(this.map);
			this.map.on("overlayadd", (e) => {
				if (e.layer === this.customerLayer) { this.show_customers = true; this.load_customers(); }
				if (e.layer === this.zoneLayer) this.load_zones(this.zoneLayer);
			});
			this.map.on("overlayremove", (e) => e.layer === this.customerLayer && (this.show_customers = false));
			$p.on("click", "[data-act=search-toggle]", () => $p.find("[data-search]").toggle().focus());
			$p.on("input", "[data-search]", frappe.utils.debounce((e) => { this.search = (e.target.value || "").toLowerCase(); this.render_list(); this.render_markers(); }, 200));
			$p.on("change", "[data-sort]", (e) => { this.sort = e.target.value; this.render_list(); });
			$p.on("click", "[data-view] button", (e) => {
				const v = $(e.currentTarget).data("v");
				this.prefs.view = v;
				this.save_prefs();
				$p.find("[data-view] button").removeClass("on");
				$(e.currentTarget).addClass("on");
				$p.find("[data-list]").removeClass("grid compact").addClass(v === "list" ? "" : v);
			});
			$p.on("click", "[data-chip]", (e) => this.set_filter($(e.currentTarget).data("chip")));
			$p.on("click", "[data-act=fit]", () => this.render_markers(true));
			$p.on("click", "[data-act=trails]", () => { this.prefs.trails = !this.prefs.trails; this.save_prefs(); this.apply_pref("trails"); });
			$p.on("click", "[data-act=nearest]", () => this.open_nearest());
			$p.on("click", "[data-act=team-csv]", () => this.export_team());
			$p.on("click", "[data-act=fullscreen]", () => this.toggle_fullscreen($p.find("[data-map=live]")));
			$p.on("click", ".fll-emp", (e) => { if (!$(e.target).closest("[data-qa]").length) this.open_drawer($(e.currentTarget).data("emp")); });
			$p.on("click", "[data-qa]", (e) => {
				e.stopPropagation();
				const id = $(e.currentTarget).closest(".fll-emp").data("emp");
				const a = $(e.currentTarget).data("qa");
				if (a === "locate") this.focus_employee(id);
				if (a === "route") this.open_playback(id, today());
				if (a === "plan") this.open_planner(id);
				if (a === "call" && this.emps[id] && this.emps[id].mobile_no) window.open(`tel:${this.emps[id].mobile_no}`);
			});
			this.map.on("popupopen", (e) => {
				const $c = $(e.popup.getElement());
				$c.find("[data-pb]").on("click", (ev) => { ev.preventDefault(); this.open_playback($(ev.currentTarget).data("pb"), today()); });
				$c.find("[data-plan]").on("click", (ev) => { ev.preventDefault(); this.open_planner($(ev.currentTarget).data("plan")); });
				$c.find("[data-more]").on("click", (ev) => { ev.preventDefault(); this.open_drawer($(ev.currentTarget).data("more")); });
			});
			if (this.prefs.trails) setTimeout(() => this.load_trails(), 800);
		}

		toggle_fullscreen($m) {
			$m.toggleClass("fll-fullscreen");
			const map = this.maps.find((x) => x.getContainer() === $m[0]);
			map && map.invalidateSize();
			if ($m.hasClass("fll-fullscreen") && map) {
				const exit = L.control({ position: "topright" });
				exit.onAdd = () => {
					const b = L.DomUtil.create("button", "fll-btn primary");
					b.innerHTML = `${ic("x")} ${__("Exit full screen")}`;
					b.onclick = () => { $m.removeClass("fll-fullscreen"); map.removeControl(exit); map.invalidateSize(); };
					return b;
				};
				exit.addTo(map);
			}
		}

		rebuild_markers(first) {
			if (this.markerLayer) this.map.removeLayer(this.markerLayer);
			this.markerLayer = this.prefs.cluster ? L.markerClusterGroup({ maxClusterRadius: 40, showCoverageOnHover: false, spiderfyOnMaxZoom: true }) : L.layerGroup();
			this.map.addLayer(this.markerLayer);
			this.markers = {};
			if (!first) this.render_markers();
		}

		refresh(silent) {
			return frappe.xcall(API + "get_live", this.filters())
				.then((r) => {
					this.fetched_at = Date.now();
					this.summary = r.summary;
					const seen = new Set();
					r.employees.forEach((e) => { this.emps[e.field_employee] = Object.assign(this.emps[e.field_employee] || {}, e); seen.add(e.field_employee); });
					Object.keys(this.emps).forEach((k) => !seen.has(k) && delete this.emps[k]);
					this.render_kpis(r.summary);
					this.render_list();
					this.render_markers(!this.fitted);
					this.stamp();
					this.update_live_badge();
					if (this.drawer_id && this.$drawer.hasClass("open")) this.render_drawer_head();
					if (this.prefs.trails && (!this.trails_at || Date.now() - this.trails_at > 120000)) this.load_trails();
				})
				.catch((e) => !silent && console.error(e));
		}
		stamp() {
			this.$root.find("[data-updated]").text(__("Updated {0}", [frappe.datetime.now_time().substr(0, 5)]));
		}
		update_live_badge() {
			const on = !!(frappe.realtime && frappe.realtime.socket && frappe.realtime.socket.connected);
			this.$root.find("[data-live]").toggleClass("on", on).find("span").text(on ? __("Live") : __("Auto-refresh"));
		}

		visible_emps() {
			const s = this.search, f = this.filter;
			const elapsed = (Date.now() - this.fetched_at) / 60000;
			const list = Object.values(this.emps).filter((e) => {
				if (f === "__active" && e.live_status === "Off Duty") return false;
				if (f && f !== "__active" && e.live_status !== f) return false;
				if (s && !`${e.employee_name} ${e.territory || ""} ${e.field_employee} ${e.current_customer || ""}`.toLowerCase().includes(s)) return false;
				return true;
			});
			list.forEach((e) => (e._seen = e.minutes_since_seen == null ? null : e.minutes_since_seen + elapsed));
			const bat = (e) => (e.last_ping ? e.last_battery : 999);
			const by = {
				status: (a, b) => STATUS_ORDER.indexOf(a.live_status) - STATUS_ORDER.indexOf(b.live_status) || a.employee_name.localeCompare(b.employee_name),
				name: (a, b) => a.employee_name.localeCompare(b.employee_name),
				distance: (a, b) => (b.distance_km || 0) - (a.distance_km || 0),
				visits: (a, b) => (b.visits_done || 0) - (a.visits_done || 0),
				seen: (a, b) => (a._seen ?? 1e9) - (b._seen ?? 1e9),
				battery: (a, b) => bat(a) - bat(b),
			}[this.sort];
			return list.sort(by);
		}

		avatar(e, size) {
			const c = STATUS[e.live_status] || STATUS["Off Duty"];
			const bg = e.image ? `background-image:url('${encodeURI(e.image)}');` : `background-color:${c};`;
			const sz = size ? `width:${size}px;height:${size}px;flex-basis:${size}px;font-size:${Math.round(size / 3)}px;` : "";
			return `<div class="fll-av ${e.live_status === "Moving" ? "pulse" : ""}" style="--sc:${c};${bg}${sz}">${e.image ? "" : esc(initials(e.employee_name))}<span class="dot"></span></div>`;
		}
		battery(e, withText = true) {
			if (e.last_battery == null || !e.last_ping) return "";
			const lvl = Math.max(0, Math.min(100, e.last_battery));
			const col = lvl <= 15 ? "#dc2626" : lvl <= 35 ? "#f59e0b" : "#16a34a";
			return `<span class="fll-bat" style="color:${col}" title="${__("Battery")} ${lvl}%${e.last_is_charging ? " · " + __("charging") : ""}"><span class="cell"><i style="width:${Math.max(8, lvl * 0.13)}px"></i></span>${withText ? `${lvl}%` : ""}${e.last_is_charging ? "⚡" : ""}</span>`;
		}

		render_list() {
			if (!this.summary) return;
			const list = this.visible_emps();
			this.$root.find("[data-count]").text(`(${list.length})`);
			const $l = this.$root.find("[data-list]");
			if (!list.length) {
				$l.html(`<div class="fll-empty">${ic("users")}${Object.keys(this.emps).length ? __("No one matches this filter.") : __("No field employees yet. Create a Field Employee record for each salesperson.")}</div>`);
				return;
			}
			$l.html(list.map((e) => {
				const c = STATUS[e.live_status];
				const plan = e.visits_planned || e.visits_total;
				const pct = plan ? Math.min(100, Math.round((100 * e.visits_done) / plan)) : 0;
				const off = e.live_status === "Off Duty";
				return `<div class="fll-emp ${this.selected === e.field_employee ? "sel" : ""}" data-emp="${esc(e.field_employee)}">
					${this.avatar(e)}
					<div class="info">
						<div class="row1"><span class="n">${esc(e.employee_name)}</span><span class="ago">${off ? "" : ago(e._seen)}</span></div>
						<div class="row1" style="margin-top:2px"><span class="fll-pill" style="--sc:${c}">${__(e.live_status)}</span>
							${e.open_alerts ? `<span class="fll-pill" style="--sc:#e11d48" title="${__("Open alerts")}">${e.open_alerts}</span>` : ""}
							${e.live_status === "Moving" ? `<span class="faint" style="font-size:10.5px">${Math.round(e.last_speed || 0)} km/h</span>` : ""}</div>
						${e.current_customer ? `<div class="cust">${ic("store")}${esc(e.current_customer)}</div>` : ""}
						<div class="meta">
							<span title="${__("Distance today")}">${ic("route")}${e.distance_km || 0} km</span>
							<span title="${__("Visits done / planned")}">${ic("check")}${e.visits_done || 0}/${plan || 0}</span>
							${e.working_minutes ? `<span title="${__("Working time")}">${ic("clock")}${fmtMin(e.working_minutes)}</span>` : ""}
							${this.battery(e)}
							${e.last_network && e.last_ping ? `<span title="${__("Network")}">${ic("signal")}${esc(e.last_network)}</span>` : ""}
						</div>
						${plan ? `<div class="fll-mini"><i style="width:${pct}%"></i></div>` : ""}
						<div class="acts">
							<button class="fll-btn sm icon" data-qa="locate" title="${__("Show on map")}">${ic("crosshair")}</button>
							<button class="fll-btn sm icon" data-qa="route" title="${__("Route today")}">${ic("play")}</button>
							<button class="fll-btn sm icon" data-qa="plan" title="${__("Plan visits")}">${ic("calendar")}</button>
							${e.mobile_no ? `<button class="fll-btn sm icon" data-qa="call" title="${__("Call")}">${ic("phone")}</button>` : ""}
						</div>
					</div></div>`;
			}).join(""));
		}

		marker_icon(e) {
			const c = STATUS[e.live_status];
			const bg = e.image ? `background-image:url('${encodeURI(e.image)}');` : "";
			const first = esc((e.employee_name || "").split(" ")[0]);
			const moving = e.live_status === "Moving";
			const hd = moving && this.prefs.heading && e.heading != null ? `<span class="hd" style="transform:translateX(-50%) rotate(${+e.heading || 0}deg)"></span>` : "";
			return L.divIcon({
				className: "",
				html: `<div class="fll-marker ${moving ? "moving" : ""}" style="--sc:${c};${bg}">${hd}${e.image ? "" : esc(initials(e.employee_name))}<span class="lbl">${first}</span></div>`,
				iconSize: [34, 34], iconAnchor: [17, 17], popupAnchor: [0, -20],
			});
		}
		popup(e) {
			const c = STATUS[e.live_status];
			const t = (l, v) => `<div><small>${l}</small>${v}</div>`;
			return `<div class="fll-pop"><div class="h">${this.avatar(e, 32)}<div style="min-width:0"><b>${esc(e.employee_name)}</b><div><span class="fll-pill" style="--sc:${c}">${__(e.live_status)}</span> <span class="faint">${ago(e._seen ?? e.minutes_since_seen)}</span></div></div></div>
				${e.current_customer ? `<div style="margin-bottom:6px;color:#9333ea">${ic("store")} <b>${esc(e.current_customer)}</b></div>` : ""}
				<div class="g">${t(__("Speed"), `${Math.round(e.last_speed || 0)} km/h`)}${t(__("Accuracy"), e.last_accuracy ? `±${Math.round(e.last_accuracy)} m` : "-")}
				${t(__("Today"), `${e.distance_km || 0} km`)}${t(__("Visits"), `${e.visits_done || 0}/${e.visits_planned || e.visits_total || 0}`)}
				${t(__("Battery"), this.battery(e) || "-")}${t(__("Duty start"), e.duty_start ? hm(e.duty_start) : "-")}</div>
				<div class="acts"><a class="fll-btn sm" href="#" data-more="${esc(e.field_employee)}">${ic("eye")} ${__("Details")}</a>
				<a class="fll-btn sm" href="#" data-pb="${esc(e.field_employee)}">${ic("play")} ${__("Route")}</a>
				<a class="fll-btn sm" href="#" data-plan="${esc(e.field_employee)}">${ic("calendar")} ${__("Plan")}</a>
				${e.mobile_no ? `<a class="fll-btn sm icon" href="tel:${esc(e.mobile_no)}" title="${__("Call")}">${ic("phone")}</a>` : ""}</div></div>`;
		}
		render_markers(fit) {
			if (!this.map) return;
			const visible = new Set(this.visible_emps().map((e) => e.field_employee));
			const bounds = [];
			Object.values(this.emps).forEach((e) => {
				const id = e.field_employee;
				const has = e.last_latitude && e.last_longitude && e.live_status !== "Off Duty";
				let m = this.markers[id];
				if (!has || !visible.has(id)) {
					if (m) { this.markerLayer.removeLayer(m); delete this.markers[id]; }
					return;
				}
				const ll = [e.last_latitude, e.last_longitude];
				bounds.push(ll);
				if (!m) {
					m = L.marker(ll, { icon: this.marker_icon(e), riseOnHover: true });
					m.bindPopup(() => this.popup(this.emps[id]), { maxWidth: 300 });
					m.on("click", () => this.select(id));
					this.markerLayer.addLayer(m);
					this.markers[id] = m;
				} else {
					this.animate(m, ll);
					m.setIcon(this.marker_icon(e));
				}
			});
			if (fit && bounds.length) {
				this.map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
				this.fitted = true;
			}
		}
		animate(marker, to) {
			const from = marker.getLatLng();
			if (Math.abs(from.lat - to[0]) < 1e-7 && Math.abs(from.lng - to[1]) < 1e-7) return;
			const start = performance.now();
			const step = (now) => {
				const t = Math.min(1, (now - start) / 900);
				marker.setLatLng([from.lat + (to[0] - from.lat) * t, from.lng + (to[1] - from.lng) * t]);
				if (t < 1) requestAnimationFrame(step);
			};
			requestAnimationFrame(step);
		}
		focus_employee(id) {
			const e = this.emps[id];
			if (!e) return;
			this.close_drawer();
			this.show_tab("live");
			this.select(id);
			const m = this.markers[id];
			if (m) {
				if (this.markerLayer.zoomToShowLayer) this.markerLayer.zoomToShowLayer(m, () => m.openPopup());
				else { this.map.setView(m.getLatLng(), 16); m.openPopup(); }
			} else {
				frappe.show_alert({ message: e.live_status === "Off Duty" ? __("{0} is off duty.", [e.employee_name]) : __("No GPS location yet for {0}.", [e.employee_name]), indicator: "orange" });
			}
		}
		select(id) {
			this.selected = id;
			this.render_list();
			this.trailLayer.clearLayers();
			frappe.xcall(API + "get_route", { field_employee: id, date: today() }).then((r) => {
				if (this.selected !== id || !r.points.length) return;
				this.trail = L.polyline(r.points.map((p) => [p[0], p[1]]), { color: this.cfg.brand_color || "#2563eb", weight: 4, opacity: 0.75 }).addTo(this.trailLayer);
				r.visits.forEach((v, i) => {
					if (v.check_in_latitude) L.marker([v.check_in_latitude, v.check_in_longitude], { icon: this.pin(i + 1, "#9333ea") }).bindTooltip(`${esc(v.party_name)} ${hm(v.check_in_time)}`).addTo(this.trailLayer);
				});
			});
		}
		pin(label, color) {
			return L.divIcon({ className: "", html: `<div class="fll-pin" style="--sc:${color}"><span>${label}</span></div>`, iconSize: [24, 24], iconAnchor: [12, 24] });
		}
		load_trails() {
			this.trails_at = Date.now();
			frappe.xcall(API + "get_team_trails", { date: today(), ...this.filters() }).then((tr) => {
				this.allTrails.clearLayers();
				Object.entries(tr).forEach(([emp, pts], i) => {
					if (pts.length < 2) return;
					const e = this.emps[emp] || {};
					L.polyline(pts, { color: TRAIL_COLORS[i % TRAIL_COLORS.length], weight: 3, opacity: 0.6 }).bindTooltip(esc(e.employee_name || emp), { sticky: true }).addTo(this.allTrails);
				});
			});
		}
		load_customers() {
			frappe.xcall(API + "get_customers_geo", { territory: this.filters().territory }).then((rows) => {
				this.customerLayer.clearLayers();
				const now = Date.now();
				rows.forEach((c) => {
					const days = c.last_visit ? (now - toDate(c.last_visit + " 00:00:00")) / 864e5 : null;
					const col = days == null ? "#94a3b8" : days <= 7 ? "#16a34a" : days <= 30 ? "#f59e0b" : "#dc2626";
					L.circleMarker([c.lat, c.lng], { radius: 5, color: "#fff", weight: 1, fillColor: col, fillOpacity: 0.9 })
						.bindPopup(`<b>${esc(c.customer_name)}</b><br>${esc(c.territory || "")}<br>${__("Last visit")}: ${c.last_visit || __("never")}<br><a href="/app/customer/${encodeURIComponent(c.name)}">${__("Open")}</a>`)
						.addTo(this.customerLayer);
				});
			});
		}
		load_zones(layer) {
			frappe.xcall(API + "get_zones").then((zones) => {
				layer.clearLayers();
				zones.forEach((z) => {
					const style = { color: z.color || "#2563eb", weight: 2, fillOpacity: 0.08, dashArray: z.zone_type === "Restricted" ? "6 4" : null };
					const l = z.shape === "Circle" ? L.circle([z.center_latitude, z.center_longitude], { radius: z.radius_m, ...style }) : z.geometry ? L.geoJSON(z.geometry, { style }) : null;
					l && l.bindTooltip(`${esc(z.name)} · ${esc(z.zone_type)}`).addTo(layer);
				});
			});
		}
		export_team() {
			const rows = this.visible_emps();
			const cols = [["employee_name", __("Employee")], ["live_status", __("Status")], ["territory", __("Territory")], ["current_customer", __("At customer")], ["distance_km", __("Km today")], ["visits_done", __("Visits done")], ["visits_planned", __("Visits planned")], ["last_battery", __("Battery %")], ["last_network", __("Network")], ["last_location_time", __("Last location")], ["last_latitude", __("Latitude")], ["last_longitude", __("Longitude")]];
			this.download_csv(`team-${today()}.csv`, cols, rows);
		}
		download_csv(name, cols, rows) {
			const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
			const csv = [cols.map((c) => q(c[1])).join(",")].concat(rows.map((r) => cols.map((c) => q(r[c[0]])).join(","))).join("\n");
			const a = document.createElement("a");
			a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv" }));
			a.download = name;
			a.click();
		}

		// ------------------------------------------------------------ employee drawer
		open_drawer(id) {
			const e = this.emps[id];
			if (!e) return;
			this.drawer_id = id;
			this.select(id);
			this.render_drawer_head();
			this.$drawer.find(".db").html(`<div class="fll-empty">${__("Loading today…")}</div>`);
			this.$drawer.addClass("open");
			this.$drawerBg.addClass("open");
			frappe.xcall(API + "get_route", { field_employee: id, date: today() }).then((r) => this.render_drawer_body(r));
		}
		close_drawer() {
			this.$drawer && this.$drawer.removeClass("open");
			this.$drawerBg && this.$drawerBg.removeClass("open");
		}
		render_drawer_head() {
			const e = this.emps[this.drawer_id];
			if (!e) return;
			const c = STATUS[e.live_status];
			this.$drawer[0].style.setProperty("--sc", c);
			const head = `<div class="dh">${this.avatar(e, 44)}<div style="flex:1;min-width:0"><div class="nm">${esc(e.employee_name)}</div>
				<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:2px"><span class="fll-pill" style="--sc:${c}">${__(e.live_status)}</span><span class="faint">${esc(e.territory || "")}</span><span class="faint">${e.live_status === "Off Duty" ? "" : ago(e._seen ?? e.minutes_since_seen)}</span></div></div>
				<button class="fll-btn icon ghost" data-dact="close">${ic("x")}</button></div>`;
			if (this.$drawer.find(".dh").length) this.$drawer.find(".dh").replaceWith(head);
			else this.$drawer.html(head + '<div class="db"></div><div class="df"></div>');
			this.$drawer.find(".df").html(`
				<button class="fll-btn primary" data-dact="route">${ic("play")} ${__("Route playback")}</button>
				<button class="fll-btn" data-dact="locate">${ic("crosshair")} ${__("Locate")}</button>
				<button class="fll-btn" data-dact="plan">${ic("calendar")} ${__("Plan")}</button>
				<button class="fll-btn ${this.prefs.follow && this.selected === e.field_employee ? "on" : ""}" data-dact="follow">${ic("eye")} ${__("Follow")}</button>
				${e.mobile_no ? `<a class="fll-btn" href="tel:${esc(e.mobile_no)}">${ic("phone")} ${__("Call")}</a>` : ""}
				<a class="fll-btn" href="/app/field-employee/${encodeURIComponent(e.field_employee)}">${ic("user")} ${__("Profile")}</a>`);
			this.$drawer.find("[data-dact]").off("click").on("click", (ev) => {
				const a = $(ev.currentTarget).data("dact");
				if (a === "close") this.close_drawer();
				if (a === "route") { this.close_drawer(); this.open_playback(e.field_employee, today()); }
				if (a === "locate") this.focus_employee(e.field_employee);
				if (a === "plan") { this.close_drawer(); this.open_planner(e.field_employee); }
				if (a === "follow") {
					this.prefs.follow = !this.prefs.follow;
					this.save_prefs();
					$(ev.currentTarget).toggleClass("on", this.prefs.follow);
					if (this.prefs.follow) this.focus_employee(e.field_employee);
				}
			});
		}
		render_drawer_body(r) {
			const e = this.emps[this.drawer_id] || {};
			const sm = r.summary;
			const tile = (icon, label, v, k) => `<div class="fll-tile" style="--k:${k}"><div class="tl">${ic(icon)}${label}</div><div class="tv">${v}</div></div>`;
			const plan = e.visits_planned || e.visits_total || 0;
			const ev = this.day_events(r);
			const comp = r.sessions.length ? Math.round(r.sessions.reduce((a, s) => a + (s.gps_compliance || 0), 0) / r.sessions.length) : null;
			this.$drawer.find(".db").html(`
				<div class="fll-tiles">
					${tile("route", __("Distance"), `${sm.distance_km} km`, "#0d9488")}
					${tile("clock", __("Working"), fmtMin(sm.working_minutes || e.working_minutes), "#2563eb")}
					${tile("check", __("Visits"), `${e.visits_done || 0}/${plan}`, "#9333ea")}
					${tile("pause", __("Idle"), fmtMin(sm.idle_minutes), "#ea580c")}
					${tile("coffee", __("Breaks"), fmtMin(sm.break_minutes), "#f59e0b")}
					${tile("gauge", __("Max speed"), `${Math.round(sm.max_speed_kmh)} km/h`, "#dc2626")}
					${tile("battery", __("Battery"), e.last_ping && e.last_battery != null ? `${e.last_battery}%` : "-", "#16a34a")}
					${tile("signal", __("Network"), esc(e.last_ping ? e.last_network || "-" : "-"), "#0ea5e9")}
					${tile("shield", __("GPS"), comp == null ? "-" : `${comp}%`, "#4f46e5")}
				</div>
				${e.current_customer ? `<h6>${__("Now")}</h6><div class="fll-near">${ic("store")}<div style="flex:1"><b>${esc(e.current_customer)}</b><div class="faint">${__("Checked in")}</div></div></div>` : ""}
				${r.plan_items.length ? `<h6>${__("Today's plan")} · ${r.plan_items.filter((i) => i.status === "Visited").length}/${r.plan_items.length}</h6>
					${r.plan_items.map((it) => `<div class="fll-tl-row" style="cursor:default"><span class="tm">${(it.planned_time || "").substr(0, 5)}</span><span class="ic" style="--sc:${it.status === "Visited" ? "#16a34a" : it.status === "Missed" ? "#dc2626" : "#94a3b8"}">${ic(it.status === "Visited" ? "check" : "store")}</span><span style="flex:1">${esc(it.customer_name)}</span><span class="faint">${__(it.status)}</span></div>`).join("")}` : ""}
				<h6>${__("Today's activity")}</h6>
				${ev.length ? ev.map((x) => `<div class="fll-tl-row" style="cursor:default"><span class="tm">${hm(x.t)}</span><span class="ic" style="--sc:${x.c}">${ic(x.i)}</span><span>${x.txt}</span></div>`).join("") : `<div class="fll-empty">${ic("clock")}${__("No activity today.")}</div>`}`);
		}
		day_events(r) {
			const ev = [];
			r.sessions.forEach((s) => {
				ev.push({ t: s.start_time, c: "#16a34a", i: "play", txt: __("Duty started") + (s.late_minutes ? ` <span style="color:#dc2626">(${__("late {0}", [fmtMin(s.late_minutes)])})</span>` : ""), ll: s.start_latitude ? `${s.start_latitude},${s.start_longitude}` : "" });
				if (s.end_time) ev.push({ t: s.end_time, c: "#dc2626", i: "duty", txt: __("Duty ended") + (s.attendance_status ? ` · ${__(s.attendance_status)}` : ""), ll: s.end_latitude ? `${s.end_latitude},${s.end_longitude}` : "" });
			});
			r.breaks.forEach((b) => ev.push({ t: b.break_start, c: "#f59e0b", i: "coffee", txt: `${__("Break")}: ${esc(b.break_type)} (${fmtMin(b.minutes)})`, ll: b.latitude ? `${b.latitude},${b.longitude}` : "" }));
			r.visits.forEach((v) => ev.push({ t: v.check_in_time, c: v.within_radius || v.distance_from_customer_m == null ? "#9333ea" : "#e11d48", i: "store", txt: `<b>${esc(v.party_name)}</b> · ${fmtMin(v.duration_minutes)}${v.outcome ? " · " + esc(v.outcome) : ""}${v.order_amount ? " · " + money(v.order_amount) : ""}${v.is_unplanned ? ` <span class="faint">(${__("unplanned")})</span>` : ""}`, ll: v.check_in_latitude ? `${v.check_in_latitude},${v.check_in_longitude}` : "" }));
			r.stops.filter((s) => s.idle).forEach((s) => ev.push({ t: s.start, c: "#ea580c", i: "pause", txt: `${__("Idle")} ${fmtMin(s.minutes)}`, ll: `${s.lat},${s.lng}` }));
			return ev.sort((a, b) => String(a.t).localeCompare(String(b.t)));
		}

		// ------------------------------------------------------------ nearest salesperson (dispatch)
		open_nearest() {
			const d = new frappe.ui.Dialog({
				title: __("Nearest salesperson"),
				fields: [
					{ fieldtype: "Link", options: "Customer", fieldname: "customer", label: __("Customer"), description: __("Who is closest to this customer right now?"), change: () => d.get_value("customer") && run({ customer: d.get_value("customer") }) },
					{ fieldtype: "Button", fieldname: "pick", label: __("Or pick a point on the map"), click: () => {
						d.hide();
						frappe.show_alert({ message: __("Click anywhere on the map"), indicator: "blue" });
						this.map.getContainer().style.cursor = "crosshair";
						this.map.once("click", (ev) => { this.map.getContainer().style.cursor = ""; d.show(); run({ lat: ev.latlng.lat, lng: ev.latlng.lng }); });
					} },
					{ fieldtype: "HTML", fieldname: "result" },
				],
			});
			const run = (args) => {
				d.fields_dict.result.$wrapper.html(`<div class="fll" style="padding:4px 0"><div class="fll-empty">${__("Searching…")}</div></div>`);
				frappe.xcall(API + "nearest_employees", args).then((r) => {
					this.nearLayer.clearLayers();
					const t = [r.target.lat, r.target.lng];
					L.marker(t, { icon: L.divIcon({ className: "", html: `<div class="fll-target">${ic("target")}</div>`, iconSize: [30, 30], iconAnchor: [15, 15] }) }).bindTooltip(esc(r.target.name || __("Selected point")), { permanent: true, direction: "top" }).addTo(this.nearLayer);
					r.employees.slice(0, 3).forEach((e, i) => L.polyline([t, [e.latitude, e.longitude]], { color: i === 0 ? "#16a34a" : "#94a3b8", weight: i === 0 ? 3 : 2, dashArray: "6 6" }).addTo(this.nearLayer));
					if (r.employees.length) this.map.fitBounds([t].concat(r.employees.slice(0, 3).map((e) => [e.latitude, e.longitude])), { padding: [60, 60], maxZoom: 15 });
					d.fields_dict.result.$wrapper.html(`<div class="fll">${r.employees.length ? r.employees.map((e, i) => `
						<div class="fll-near">${this.avatar(e, 32)}<div style="flex:1;min-width:0"><b>${i === 0 ? "🥇 " : ""}${esc(e.employee_name)}</b><div><span class="fll-pill" style="--sc:${STATUS[e.live_status]}">${__(e.live_status)}</span></div></div>
						<div class="d"><b>${e.distance_km} km</b><small>~${e.eta_minutes} ${__("min")}</small></div>
						<div style="display:flex;flex-direction:column;gap:3px"><button class="fll-btn sm" data-near-loc="${esc(e.field_employee)}">${ic("crosshair")}</button>${e.mobile_no ? `<a class="fll-btn sm" href="tel:${esc(e.mobile_no)}">${ic("phone")}</a>` : ""}</div></div>`).join("")
						: `<div class="fll-empty">${ic("users")}${__("Nobody is on duty with a GPS location.")}</div>`}
						<div class="faint" style="font-size:10.5px">${__("Straight-line distance; time estimated at 25 km/h city speed.")}</div></div>`);
					d.fields_dict.result.$wrapper.find("[data-near-loc]").on("click", (ev) => { d.hide(); this.focus_employee($(ev.currentTarget).data("near-loc")); });
				}).catch(() => d.fields_dict.result.$wrapper.empty());
			};
			d.show();
		}

		// ------------------------------------------------------------ realtime
		bind_realtime() {
			if (this.rt_bound) return;
			this.rt_bound = true;
			frappe.realtime.on("fll_location", (d) => this.on_location(d));
			frappe.realtime.on("fll_status", frappe.utils.debounce(() => this.refresh(true), 1500));
			frappe.realtime.on("fll_visit", frappe.utils.debounce(() => this.refresh(true), 1500));
			frappe.realtime.on("fll_alert", (a) => this.on_alert(a));
			setInterval(() => this.update_live_badge(), 10000);
		}
		on_location(d) {
			const id = d.field_employee;
			if (!this.emps[id]) return this.refresh(true);
			const e = this.emps[id];
			const keep = { visits_done: e.visits_done, visits_total: e.visits_total, visits_planned: e.visits_planned, working_minutes: e.working_minutes };
			Object.assign(e, d, keep);
			if (d.trail && d.trail.length > 1) {
				const a = d.trail[d.trail.length - 2], b = d.trail[d.trail.length - 1];
				e.heading = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
			}
			e.minutes_since_seen = -(Date.now() - this.fetched_at) / 60000; // visible_emps() adds elapsed → "just now"
			this.render_markers();
			this.render_list();
			if (this.selected === id && this.trail && d.trail && d.trail.length) d.trail.forEach((p) => this.trail.addLatLng(p));
			if (this.prefs.follow && this.selected === id && e.last_latitude) this.map.panTo([e.last_latitude, e.last_longitude]);
			if (this.drawer_id === id && this.$drawer.hasClass("open")) this.render_drawer_head();
			this.stamp();
		}
		unlock_audio() {
			try { this.audio = this.audio || new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { this.audio = null; }
		}
		beep(sev) {
			if (!this.prefs.sound || !this.audio) return;
			try {
				const o = this.audio.createOscillator(), g = this.audio.createGain();
				o.frequency.value = sev === "Critical" ? 880 : 660;
				g.gain.setValueAtTime(0.0001, this.audio.currentTime);
				g.gain.exponentialRampToValueAtTime(0.15, this.audio.currentTime + 0.02);
				g.gain.exponentialRampToValueAtTime(0.0001, this.audio.currentTime + 0.35);
				o.connect(g).connect(this.audio.destination);
				o.start();
				o.stop(this.audio.currentTime + 0.4);
			} catch (e) { /* audio blocked */ }
		}
		on_alert(a) {
			frappe.show_alert({ message: `<b>${esc(a.alert_type)}</b>: ${esc(a.message)}`, indicator: a.severity === "Critical" ? "red" : a.severity === "Info" ? "blue" : "orange" }, 8);
			if (a.severity !== "Info") this.beep(a.severity);
			if (this.tab !== "alerts") { this.alerts_unread++; this.update_badge(); } else this.load_alerts();
			if (this.summary) { this.summary.open_alerts = (this.summary.open_alerts || 0) + 1; this.render_kpis(this.summary); }
		}
		update_badge() {
			this.$root.find("[data-alert-badge]").text(this.alerts_unread).toggle(this.alerts_unread > 0);
		}

		// ------------------------------------------------------------ TEAM TIMELINE
		tpl_timeline() {
			return `<div class="fll-controls">
					<span class="lbl">${ic("gantt")}${__("Team timeline")}</span>
					<input type="date" class="fll-input" data-tl-date>
					<button class="fll-btn icon" data-act="tl-prev" title="${__("Previous day")}">‹</button>
					<button class="fll-btn icon" data-act="tl-next" title="${__("Next day")}">›</button>
					<span style="flex:1"></span>
					<span class="fll-legend" style="box-shadow:none;background:transparent"><i style="background:color-mix(in srgb, var(--fll-brand) 30%, white)"></i>${__("Duty")} &nbsp;<i style="background:#c084fc"></i>${__("Visit")} &nbsp;<i style="background:#fda4af"></i>${__("Out of radius")} &nbsp;<i style="background:#fde68a"></i>${__("Break")} &nbsp;<i style="background:#dc2626;width:3px"></i>${__("Now")}</span>
				</div>
				<div class="fll-card"><div class="fll-scroll" style="max-height:640px" data-tl-body></div></div>
				<div class="faint" style="font-size:10.5px;margin-top:6px">${__("06:00–22:00. Hover a bar for details; click a name to replay the route.")}</div>`;
		}
		init_timeline() {
			const $p = this.$root.find("[data-pane=timeline]");
			$p.find("[data-tl-date]").val(today());
			$p.on("change", "[data-tl-date]", () => this.load_timeline());
			$p.on("click", "[data-act=tl-prev]", () => { $p.find("[data-tl-date]").val(frappe.datetime.add_days($p.find("[data-tl-date]").val(), -1)); this.load_timeline(); });
			$p.on("click", "[data-act=tl-next]", () => { $p.find("[data-tl-date]").val(frappe.datetime.add_days($p.find("[data-tl-date]").val(), 1)); this.load_timeline(); });
			$p.on("click", "[data-tl-emp]", (e) => this.open_playback($(e.currentTarget).data("tl-emp"), $p.find("[data-tl-date]").val()));
			this.load_timeline();
		}
		load_timeline() {
			const $p = this.$root.find("[data-pane=timeline]");
			const date = $p.find("[data-tl-date]").val() || today();
			frappe.xcall(API + "get_team_timeline", { date, ...this.filters() }).then((r) => {
				const S = 360, SPAN = 960;
				const pos = (s, e) => {
					const a = Math.max(0, Math.min(SPAN, minsOfDay(s) - S));
					const b = Math.max(0, Math.min(SPAN, minsOfDay(e || s) - S));
					return `left:${(100 * a) / SPAN}%;width:${Math.max(0.35, (100 * (b - a)) / SPAN)}%`;
				};
				const hours = Array.from({ length: 17 }, (_, i) => `<span style="left:${(100 * i) / 16}%">${String(6 + i).padStart(2, "0")}</span>`).join("");
				const nowM = r.now ? minsOfDay(r.now) - S : null;
				const rows = r.rows.map((row) => {
					const e = Object.assign({ live_status: (this.emps[row.field_employee] || {}).live_status || "Off Duty" }, row);
					const segs = row.sessions.map((s) => `<div class="seg duty" style="${pos(s.start, s.end)}" title="${__("Duty")} ${hm(s.start)}–${hm(s.end) || "…"}"></div>`).join("")
						+ row.breaks.map((b) => `<div class="seg brk" style="${pos(b.start, b.end)}" title="${esc(b.type)} ${hm(b.start)}–${hm(b.end)}"></div>`).join("")
						+ row.visits.map((v) => `<div class="seg vis ${v.in_radius ? "" : "out"}" style="${pos(v.start, v.end)}" title="${esc(v.party)} ${hm(v.start)}–${hm(v.end)}${v.outcome ? " · " + esc(v.outcome) : ""}${v.order ? " · " + money(v.order) : ""}"></div>`).join("");
					return `<div class="gr"><div class="gn" data-tl-emp="${esc(row.field_employee)}">${this.avatar(e, 24)}<div style="min-width:0"><b>${esc(row.employee_name)}</b><small>${row.sessions.length ? `${hm(row.sessions[0].start)} · ${row.visits.length} ${__("visits")}${row.late_minutes ? ` · <span style="color:#dc2626">${__("late")}</span>` : ""}` : __("No duty")}</small></div></div>
						<div class="track">${segs}${nowM != null && nowM >= 0 && nowM <= SPAN ? `<div class="now" style="left:${(100 * nowM) / SPAN}%"></div>` : ""}</div>
						<div class="gk">${row.km} km<br><span class="faint">${fmtMin(row.working_minutes)}</span></div></div>`;
				}).join("");
				$p.find("[data-tl-body]").html(r.rows.length ? `<div class="fll-gantt"><div class="gh"><div>${__("Employee")}</div><div class="hours">${hours}</div><div style="text-align:right">${__("Km / time")}</div></div>${rows}</div>` : `<div class="fll-empty">${ic("users")}${__("No field employees.")}</div>`);
			});
		}

		// ------------------------------------------------------------ PLAYBACK
		tpl_playback() {
			return `<div class="fll-controls">
					<span class="lbl">${ic("play")}</span>
					<select class="fll-select" data-pb-emp style="min-width:180px"></select>
					<input type="date" class="fll-input" data-pb-date>
					<button class="fll-btn primary" data-act="pb-load">${ic("route")} ${__("Show route")}</button>
					<button class="fll-btn icon" data-act="pb-full" title="${__("Full screen map")}">${ic("full")}</button>
					<span class="muted" style="font-size:11px" data-pb-info></span>
				</div>
				<div class="fll-pb-grid">
					<div>
						<div class="fll-map short" data-map="pb"></div>
						<div class="fll-controls" style="margin-top:8px">
							<button class="fll-btn icon primary" data-act="pb-play">${ic("play")}</button>
							<select class="fll-select" data-pb-speed style="flex:0 0 auto"><option value="30">30×</option><option value="120" selected>120×</option><option value="600">600×</option><option value="1800">1800×</option></select>
							<input type="range" min="0" max="0" value="0" data-pb-slider>
							<span class="fll-clock" data-pb-clock>--:--</span>
							<span class="muted" style="font-size:11px" data-pb-now></span>
						</div>
					</div>
					<div class="fll-panel">
						<div class="fll-panel-head"><span class="t" data-pb-title>${ic("chart")}${__("Day summary")}</span></div>
						<div class="fll-stats" data-pb-stats></div>
						<div class="fll-tl" data-pb-tl><div class="fll-empty">${ic("route")}${__("Pick an employee and a date.")}</div></div>
					</div>
				</div>`;
		}
		init_playback() {
			const $p = this.$root.find("[data-pane=playback]");
			this.pbmap = this.make_map($p.find("[data-map=pb]")[0]);
			this.pbLayer = L.layerGroup().addTo(this.pbmap);
			const legend = L.control({ position: "bottomleft" });
			legend.onAdd = () => {
				const d = L.DomUtil.create("div", "fll-legend");
				d.innerHTML = `<i style="background:#16a34a"></i>&lt; 10 km/h<br><i style="background:#2563eb"></i>10–30<br><i style="background:#f59e0b"></i>30–60<br><i style="background:#dc2626"></i>&gt; 60<br><i style="background:#94a3b8;height:2px"></i>${__("GPS gap")}<br><b style="background:#9333ea"></b>${__("Visit")} <b style="background:#ea580c"></b>${__("Idle")}`;
				return d;
			};
			legend.addTo(this.pbmap);
			this.fill_emp_select($p.find("[data-pb-emp]"));
			$p.find("[data-pb-date]").val(this.pb_date || today());
			$p.on("click", "[data-act=pb-load]", () => this.load_route());
			$p.on("change", "[data-pb-emp], [data-pb-date]", () => this.load_route());
			$p.on("click", "[data-act=pb-play]", () => this.toggle_play());
			$p.on("click", "[data-act=pb-full]", () => this.toggle_fullscreen($p.find("[data-map=pb]")));
			$p.on("input", "[data-pb-slider]", (e) => this.seek(+e.target.value));
			$p.on("click", ".fll-tl-row", (e) => {
				const t = $(e.currentTarget).data("t");
				const ll = $(e.currentTarget).data("ll");
				if (t) this.seek_time(t);
				if (ll) this.pbmap.setView(String(ll).split(",").map(Number), 17);
			});
		}
		fill_emp_select($s, withBlank) {
			const list = Object.values(this.emps).sort((a, b) => a.employee_name.localeCompare(b.employee_name));
			const cur = $s.val();
			$s.html((withBlank ? `<option value="">${__("Select employee")}</option>` : "") + list.map((e) => `<option value="${esc(e.field_employee)}">${esc(e.employee_name)}</option>`).join(""));
			if (cur) $s.val(cur);
		}
		open_playback(emp, date) {
			this.pb_date = date;
			this.show_tab("playback");
			const $p = this.$root.find("[data-pane=playback]");
			const $s = $p.find("[data-pb-emp]");
			if (!$s.find(`option[value="${emp}"]`).length) $s.append(`<option value="${esc(emp)}">${esc((this.emps[emp] || {}).employee_name || emp)}</option>`);
			$s.val(emp);
			$p.find("[data-pb-date]").val(date);
			this.load_route();
		}
		load_route() {
			const $p = this.$root.find("[data-pane=playback]");
			const emp = $p.find("[data-pb-emp]").val();
			const date = $p.find("[data-pb-date]").val() || today();
			if (!emp) return;
			this.stop_play();
			$p.find("[data-pb-info]").text(__("Loading…"));
			frappe.xcall(API + "get_route", { field_employee: emp, date }).then((r) => { this.pb = r; this.draw_route(); });
		}
		speed_color(s) {
			return s < 10 ? "#16a34a" : s < 30 ? "#2563eb" : s < 60 ? "#f59e0b" : "#dc2626";
		}
		draw_route() {
			const r = this.pb;
			const $p = this.$root.find("[data-pane=playback]");
			this.pbLayer.clearLayers();
			const pts = r.points;
			this.pbTimes = pts.map((p) => toDate(p[2]).getTime());
			$p.find("[data-pb-info]").text(__("{0} points shown · {1} received · {2} rejected", [pts.length, r.total_points, r.rejected_points]));
			$p.find("[data-pb-title]").html(`${ic("chart")}${esc(r.employee_name || r.field_employee)} · ${frappe.datetime.str_to_user(r.date)}`);
			const sm = r.summary;
			const comp = r.sessions.length ? `${Math.round(r.sessions.reduce((a, s) => a + (s.gps_compliance || 0), 0) / r.sessions.length)}%` : "-";
			const stats = [
				["route", "#0d9488", __("Distance"), `${sm.distance_km} km`], ["clock", "#2563eb", __("Working"), fmtMin(sm.working_minutes)],
				["moving", "#16a34a", __("Moving"), fmtMin(sm.moving_minutes)], ["pause", "#ea580c", __("Idle"), fmtMin(sm.idle_minutes)],
				["coffee", "#f59e0b", __("Breaks"), fmtMin(sm.break_minutes)], ["store", "#9333ea", __("Visits"), sm.visits],
				["pin", "#64748b", __("Stops"), `${sm.stops} (${sm.idle_stops} ${__("idle")})`], ["gauge", "#dc2626", __("Max speed"), `${Math.round(sm.max_speed_kmh)} km/h`],
				["duty", "#0ea5e9", __("First / last GPS"), `${hm(sm.first_point) || "-"}–${hm(sm.last_point) || "-"}`], ["shield", "#4f46e5", __("GPS compliance"), comp],
			];
			$p.find("[data-pb-stats]").html(stats.map(([i, k, l, v]) => `<div class="fll-tile" style="--k:${k}"><div class="tl">${ic(i)}${l}</div><div class="tv" style="font-size:13px">${v}</div></div>`).join(""));

			let seg = [], col = null;
			const flush = () => { if (seg.length > 1) L.polyline(seg, { color: col, weight: 5, opacity: 0.85 }).addTo(this.pbLayer); };
			for (let i = 0; i < pts.length; i++) {
				const p = pts[i], c = this.speed_color(p[3]);
				if (i > 0 && this.pbTimes[i] - this.pbTimes[i - 1] > 10 * 60000) {
					flush();
					L.polyline([[pts[i - 1][0], pts[i - 1][1]], [p[0], p[1]]], { color: "#94a3b8", weight: 2, dashArray: "4 6" }).addTo(this.pbLayer);
					seg = [[p[0], p[1]]]; col = c; continue;
				}
				if (c !== col && seg.length) { seg.push([p[0], p[1]]); flush(); seg = [[p[0], p[1]]]; } else seg.push([p[0], p[1]]);
				col = c;
			}
			flush();
			const dot = (ll, color, tip, size = 14) => L.marker(ll, { icon: L.divIcon({ className: "", html: `<div class="fll-dot" style="--sc:${color};width:${size}px;height:${size}px"></div>`, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }) }).bindTooltip(tip).addTo(this.pbLayer);
			if (pts.length) {
				dot([pts[0][0], pts[0][1]], "#16a34a", __("Start {0}", [hm(pts[0][2])]), 16);
				dot([pts[pts.length - 1][0], pts[pts.length - 1][1]], "#dc2626", __("Last point {0}", [hm(pts[pts.length - 1][2])]), 16);
			}
			r.stops.forEach((s) => L.circleMarker([s.lat, s.lng], { radius: Math.min(16, 5 + s.minutes / 10), color: s.idle ? "#ea580c" : "#64748b", fillOpacity: 0.25, weight: 2 }).bindTooltip(`${s.idle ? __("Idle stop") : __("Stop")} ${hm(s.start)}–${hm(s.end)} (${fmtMin(s.minutes)})`).addTo(this.pbLayer));
			r.visits.forEach((v, i) => {
				if (!v.check_in_latitude) return;
				L.marker([v.check_in_latitude, v.check_in_longitude], { icon: this.pin(i + 1, v.within_radius ? "#9333ea" : "#e11d48") })
					.bindPopup(`<b>${esc(v.party_name)}</b><br>${hm(v.check_in_time)}–${hm(v.check_out_time) || "…"} (${fmtMin(v.duration_minutes)})<br>${esc(v.outcome || "")}${v.order_amount ? `<br>${__("Order")}: ${money(v.order_amount)}` : ""}${!v.within_radius && v.distance_from_customer_m != null ? `<br><span style="color:#e11d48">${__("{0} m from customer", [Math.round(v.distance_from_customer_m)])}</span>` : ""}<br><a href="/app/customer-visit/${encodeURIComponent(v.name)}">${__("Open visit")}</a>`)
					.addTo(this.pbLayer);
			});
			r.plan_items.filter((it) => it.status !== "Visited" && it.latitude).forEach((it) => L.marker([it.latitude, it.longitude], { icon: this.pin(it.sequence, "#94a3b8") }).bindTooltip(`${__("Planned")}: ${esc(it.customer_name)} (${__(it.status)})`).addTo(this.pbLayer));
			r.breaks.forEach((b) => b.latitude && dot([b.latitude, b.longitude], "#f59e0b", `${esc(b.break_type)} ${hm(b.break_start)}–${hm(b.break_end)}`));
			this.pbMarker = L.marker(pts.length ? [pts[0][0], pts[0][1]] : this.cfg.center, { icon: this.marker_icon({ ...(this.emps[r.field_employee] || { employee_name: r.employee_name }), live_status: "Moving", heading: null }), zIndexOffset: 1000 });
			if (pts.length) this.pbMarker.addTo(this.pbLayer);
			const all = pts.map((p) => [p[0], p[1]]).concat(r.visits.filter((v) => v.check_in_latitude).map((v) => [v.check_in_latitude, v.check_in_longitude]));
			if (all.length) this.pbmap.fitBounds(all, { padding: [30, 30], maxZoom: 16 });
			$p.find("[data-pb-slider]").attr("max", Math.max(0, pts.length - 1)).val(0);
			const ev = this.day_events(r);
			$p.find("[data-pb-tl]").html(ev.length ? ev.map((e) => `<div class="fll-tl-row" data-t="${esc(e.t)}" data-ll="${e.ll}"><span class="tm">${hm(e.t)}</span><span class="ic" style="--sc:${e.c}">${ic(e.i)}</span><span>${e.txt}</span></div>`).join("") : `<div class="fll-empty">${ic("clock")}${__("No activity on this day.")}</div>`);
			this.seek(0);
		}
		seek(i) {
			const pts = this.pb ? this.pb.points : [];
			if (!pts.length) return;
			i = Math.max(0, Math.min(pts.length - 1, i));
			this.pbIndex = i;
			const p = pts[i];
			this.pbMarker && this.pbMarker.setLatLng([p[0], p[1]]);
			const $p = this.$root.find("[data-pane=playback]");
			$p.find("[data-pb-slider]").val(i);
			$p.find("[data-pb-clock]").text(hm(p[2]));
			$p.find("[data-pb-now]").text(`${Math.round(p[3] || 0)} km/h${p[5] ? ` · ${p[5]}%` : ""}`);
		}
		seek_time(t) {
			if (!this.pbTimes || !this.pbTimes.length) return;
			const target = toDate(t).getTime();
			let best = 0;
			for (let i = 0; i < this.pbTimes.length; i++) if (this.pbTimes[i] <= target) best = i;
			this.seek(best);
		}
		toggle_play() {
			if (this.playing) return this.stop_play();
			if (!this.pb || !this.pb.points.length) return;
			if (this.pbIndex >= this.pb.points.length - 1) this.seek(0);
			this.playing = true;
			this.$root.find("[data-act=pb-play]").html(ic("pause"));
			let sim = this.pbTimes[this.pbIndex];
			this.playTimer = setInterval(() => {
				sim += +this.$root.find("[data-pb-speed]").val() * 100;
				let i = this.pbIndex;
				while (i < this.pbTimes.length - 1 && this.pbTimes[i + 1] <= sim) i++;
				if (i === this.pbIndex && this.pbTimes[i + 1] && this.pbTimes[i + 1] - sim > 10 * 60000) sim = this.pbTimes[i + 1];
				this.seek(i);
				if (i >= this.pbTimes.length - 1) this.stop_play();
			}, 100);
		}
		stop_play() {
			this.playing = false;
			clearInterval(this.playTimer);
			this.$root.find("[data-act=pb-play]").html(ic("play"));
		}

		// ------------------------------------------------------------ COVERAGE
		tpl_coverage() {
			return `<div class="fll-controls">
					<span class="lbl">${ic("layers")}</span>
					<select class="fll-select" data-cov-mode><option value="coverage">${__("Customer coverage")}</option><option value="visits">${__("Visit density heatmap")}</option><option value="movement">${__("Movement heatmap")}</option></select>
					<input type="date" class="fll-input" data-cov-from> <input type="date" class="fll-input" data-cov-to>
					<button class="fll-btn primary" data-act="cov-load">${__("Show")}</button>
					<span class="muted" style="font-size:11px" data-cov-info></span>
				</div>
				<div class="fll-two">
					<div class="fll-map short" data-map="cov"></div>
					<div class="fll-card"><div class="fll-card-head"><span class="t">${ic("map")}${__("Territory coverage")}</span></div>
						<div class="fll-scroll" style="max-height:470px"><table class="fll-table" data-cov-table></table></div></div>
				</div>`;
		}
		init_coverage() {
			const $p = this.$root.find("[data-pane=coverage]");
			this.covmap = this.make_map($p.find("[data-map=cov]")[0]);
			this.covLayer = L.layerGroup().addTo(this.covmap);
			$p.find("[data-cov-from]").val(frappe.datetime.add_days(today(), -29));
			$p.find("[data-cov-to]").val(today());
			$p.on("click", "[data-act=cov-load]", () => this.load_coverage());
			$p.on("change", "[data-cov-mode]", () => this.load_coverage());
			this.load_coverage();
		}
		load_coverage() {
			const $p = this.$root.find("[data-pane=coverage]");
			const args = { from_date: $p.find("[data-cov-from]").val(), to_date: $p.find("[data-cov-to]").val(), mode: $p.find("[data-cov-mode]").val(), territory: this.filters().territory };
			$p.find("[data-cov-info]").text(__("Loading…"));
			frappe.xcall(API + "get_heatmap", args).then((r) => {
				this.covLayer.clearLayers();
				const ll = [];
				if (r.mode === "coverage") {
					let visited = 0;
					r.customers.forEach((c) => {
						const v = c[4] > 0;
						visited += v ? 1 : 0;
						ll.push([c[0], c[1]]);
						L.circleMarker([c[0], c[1]], { radius: v ? Math.min(11, 5 + c[4]) : 5, color: "#fff", weight: 1, fillColor: v ? "#16a34a" : "#dc2626", fillOpacity: 0.85 })
							.bindPopup(`<b>${esc(c[3])}</b><br>${__("Visits in period")}: ${c[4]}<br>${__("Last visit")}: ${c[5] || __("never")}<br><a href="/app/customer/${encodeURIComponent(c[2])}">${__("Open")}</a>`).addTo(this.covLayer);
					});
					const pct = r.customers.length ? Math.round((100 * visited) / r.customers.length) : 0;
					$p.find("[data-cov-info]").html(`<b style="color:#16a34a">● ${visited}</b> ${__("visited")} · <b style="color:#dc2626">● ${r.customers.length - visited}</b> ${__("not visited")} · <b>${pct}%</b>`);
				} else {
					r.points.forEach((p) => ll.push([p[0], p[1]]));
					if (r.points.length) L.heatLayer(r.points, { radius: r.mode === "movement" ? 12 : 22, blur: 18, maxZoom: 16 }).addTo(this.covLayer);
					$p.find("[data-cov-info]").text(__("{0} data points", [r.points.length]));
				}
				if (ll.length) this.covmap.fitBounds(ll, { padding: [20, 20], maxZoom: 14 });
			});
			frappe.xcall(API + "get_coverage", { from_date: args.from_date, to_date: args.to_date, territory: args.territory }).then((rows) => {
				$p.find("[data-cov-table]").html(`<thead><tr><th>${__("Territory")}</th><th class="num">${__("Customers")}</th><th class="num">${__("GPS")}</th><th class="num">${__("Visited")}</th><th>${__("Coverage")}</th><th class="num">${__("Visits")}</th><th class="num">${__("30d+")}</th></tr></thead><tbody>` +
					(rows.length ? rows.map((t) => {
						const pct = t.customers ? Math.round((100 * t.visited) / t.customers) : 0;
						const col = pct >= 60 ? "#16a34a" : pct >= 30 ? "#f59e0b" : "#dc2626";
						return `<tr><td>${esc(t.territory || __("Not set"))}</td><td class="num">${t.customers}</td><td class="num">${t.with_gps}</td><td class="num">${t.visited}</td><td><div class="fll-score"><div class="b"><i style="width:${pct}%;background:${col}"></i></div>${pct}%</div></td><td class="num">${t.visits}</td><td class="num">${t.stale_30}</td></tr>`;
					}).join("") : `<tr><td colspan="7" class="fll-empty">${__("No customers")}</td></tr>`) + "</tbody>");
			});
		}

		// ------------------------------------------------------------ LEADERBOARD
		tpl_leaderboard() {
			return `<div class="fll-controls"><span class="lbl">${ic("trophy")}${__("Productivity leaderboard")}</span>
					<select class="fll-select" data-lb-range><option value="0">${__("Today")}</option><option value="6" selected>${__("Last 7 days")}</option><option value="29">${__("Last 30 days")}</option><option value="month">${__("This month")}</option></select>
					<span style="flex:1"></span><button class="fll-btn" data-act="lb-csv">${ic("download")} ${__("CSV")}</button></div>
				<div class="fll-podium" data-lb-podium></div>
				<div class="fll-card"><div class="fll-scroll"><table class="fll-table" data-lb-table></table></div></div>
				<div class="fll-card" style="margin-top:10px"><div class="fll-card-head"><span class="t">${ic("chart")}${__("Score, visits & distance")}</span></div><div data-lb-chart style="padding:6px"></div></div>
				<div class="faint" style="font-size:10.5px;margin-top:6px">${__("Score = 30% visit target + 25% sales target + 15% GPS compliance + 15% working hours + 15% low idle time.")}</div>`;
		}
		init_leaderboard() {
			const $p = this.$root.find("[data-pane=leaderboard]");
			$p.on("change", "[data-lb-range]", () => this.load_leaderboard());
			$p.on("click", "[data-act=lb-csv]", () => this.export_csv());
			$p.on("click", "[data-lb-emp]", (e) => this.open_playback($(e.currentTarget).data("lb-emp"), this.lb_to));
			$p.on("click", "th[data-sort]", (e) => { const k = $(e.currentTarget).data("sort"); this.lb_sort = this.lb_sort === k ? "-" + k : k; this.render_leaderboard(); });
			this.load_leaderboard();
		}
		range_dates(v) {
			const to = today();
			if (v === "month") return [frappe.datetime.month_start(), to];
			return [frappe.datetime.add_days(to, -(+v || 0)), to];
		}
		load_leaderboard() {
			const $p = this.$root.find("[data-pane=leaderboard]");
			const [from, to] = this.range_dates($p.find("[data-lb-range]").val());
			this.lb_to = to;
			frappe.xcall(API + "get_performance", { from_date: from, to_date: to, ...this.filters() }).then((rows) => { this.lb = rows; this.render_leaderboard(); });
		}
		render_leaderboard() {
			const $p = this.$root.find("[data-pane=leaderboard]");
			let rows = (this.lb || []).slice();
			const medals = ["🥇", "🥈", "🥉"], podCols = ["#f59e0b", "#64748b", "#ea580c"];
			$p.find("[data-lb-podium]").html(rows.slice(0, 3).filter((r) => r.days_present).map((r, i) => {
				const e = Object.assign({ live_status: (this.emps[r.field_employee] || {}).live_status || "Off Duty" }, r);
				return `<div class="fll-pod" style="--k:${podCols[i]}" data-lb-emp="${esc(r.field_employee)}"><div class="ring" style="--p:${r.score}"><span>${Math.round(r.score)}</span></div>
					<div style="flex:1;min-width:0"><div class="nm">${medals[i]} ${esc(r.employee_name)}</div><div class="sub">${r.completed_visits} ${__("visits")} · ${r.distance_km} km · ${money(r.sales_amount)}</div><div class="sub">${__("GPS")} ${r.gps_compliance}% · ${__("idle")} ${r.idle_pct}%</div></div>${this.avatar(e, 30)}</div>`;
			}).join(""));
			if (this.lb_sort) {
				const desc = this.lb_sort.startsWith("-"), k = this.lb_sort.replace("-", "");
				rows.sort((a, b) => ((a[k] || 0) > (b[k] || 0) ? 1 : -1) * (desc ? 1 : -1));
			}
			const th = (k, l, num) => `<th data-sort="${k}" class="${num ? "num" : ""}">${l}</th>`;
			const pctCell = (v) => (v == null ? '<span class="faint">-</span>' : `${v}%`);
			$p.find("[data-lb-table]").html(
				`<thead><tr>${th("rank", "#")}${th("employee_name", __("Employee"))}${th("score", __("Score"))}${th("completed_visits", __("Visits"), 1)}${th("visit_achievement", __("Visit target"), 1)}${th("sales_amount", __("Sales"), 1)}${th("sales_achievement", __("Sales target"), 1)}${th("conversion_pct", __("Conversion"), 1)}${th("distance_km", __("Km"), 1)}${th("working_hours", __("Hours"), 1)}${th("idle_pct", __("Idle"), 1)}${th("gps_compliance", __("GPS"), 1)}${th("days_present", __("Days"), 1)}${th("late_days", __("Late"), 1)}</tr></thead><tbody>` +
				(rows.length ? rows.map((r) => {
					const col = r.score >= 75 ? "#16a34a" : r.score >= 50 ? "#2563eb" : r.score >= 30 ? "#f59e0b" : "#dc2626";
					const e = Object.assign({ live_status: (this.emps[r.field_employee] || {}).live_status || "Off Duty" }, r);
					return `<tr><td><span class="fll-rank r${r.rank}">${r.rank}</span></td>
						<td><div class="who">${this.avatar(e, 24)}<div><a href="#" data-lb-emp="${esc(r.field_employee)}" onclick="return false">${esc(r.employee_name)}</a><div class="faint" style="font-size:10px">${esc(r.territory || "")}</div></div></div></td>
						<td><div class="fll-score"><div class="b"><i style="width:${r.score}%;background:${col}"></i></div><b>${r.score}</b></div></td>
						<td class="num">${r.completed_visits}<span class="faint">/${r.visit_target || 0}</span></td><td class="num">${pctCell(r.visit_achievement)}</td>
						<td class="num">${money(r.sales_amount)}</td><td class="num">${pctCell(r.sales_achievement)}</td><td class="num">${r.conversion_pct}%</td>
						<td class="num">${r.distance_km}</td><td class="num">${r.working_hours}</td>
						<td class="num" style="color:${r.idle_pct >= 25 ? "#dc2626" : "inherit"}">${r.idle_pct}%</td>
						<td class="num" style="color:${r.gps_compliance < 80 ? "#dc2626" : "inherit"}">${r.gps_compliance}%</td>
						<td class="num">${r.days_present}/${r.working_days}</td><td class="num">${r.late_days}</td></tr>`;
				}).join("") : `<tr><td colspan="14" class="fll-empty">${__("No duty data in this period.")}</td></tr>`) + "</tbody>");
			const top = (this.lb || []).slice(0, 15);
			const $c = $p.find("[data-lb-chart]").empty();
			if (top.length && frappe.Chart) {
				new frappe.Chart($c[0], {
					type: "axis-mixed", height: 240, colors: ["#2563eb", "#9333ea", "#0d9488"],
					data: { labels: top.map((r) => r.employee_name.split(" ")[0]), datasets: [
						{ name: __("Score"), chartType: "bar", values: top.map((r) => r.score) },
						{ name: __("Visits"), chartType: "bar", values: top.map((r) => r.completed_visits) },
						{ name: __("Km"), chartType: "line", values: top.map((r) => r.distance_km) },
					] },
					barOptions: { spaceRatio: 0.4 },
				});
			}
		}
		export_csv() {
			const cols = ["rank", "employee_name", "territory", "score", "completed_visits", "visit_target", "visit_achievement", "sales_amount", "sales_achievement", "conversion_pct", "distance_km", "working_hours", "idle_pct", "gps_compliance", "days_present", "late_days", "allowance"].map((c) => [c, c]);
			this.download_csv(`field-leaderboard-${today()}.csv`, cols, this.lb || []);
		}

		// ------------------------------------------------------------ PLANNER
		tpl_planner() {
			return `<div class="fll-controls">
					<span class="lbl">${ic("calendar")}</span>
					<select class="fll-select" data-pl-emp style="min-width:180px"></select>
					<input type="date" class="fll-input" data-pl-date>
					<input type="number" class="fll-input" data-pl-max min="1" max="40" style="width:76px" placeholder="${__("Visits")}">
					<button class="fll-btn primary" data-act="pl-suggest">${ic("spark")} ${__("Suggest")}</button>
					<button class="fll-btn" data-act="pl-add">+ ${__("Customer")}</button>
					<button class="fll-btn" data-act="pl-opt">${ic("route")} ${__("Optimise")}</button>
					<button class="fll-btn primary" data-act="pl-save">${ic("check")} ${__("Save plan")}</button>
					<span class="muted" style="font-size:11px" data-pl-info></span>
				</div>
				<div class="fll-pb-grid">
					<div class="fll-map short" data-map="plan"></div>
					<div class="fll-panel"><div class="fll-panel-head"><span class="t">${ic("route")}${__("Route")}</span></div>
						<div class="fll-list" data-pl-list style="max-height:470px;padding:0"><div class="fll-empty">${ic("spark")}${__("Pick an employee and click Suggest. Customers are chosen by follow-ups due and days since last visit, then ordered into the shortest route.")}</div></div></div>
				</div>`;
		}
		init_planner() {
			const $p = this.$root.find("[data-pane=planner]");
			this.planmap = this.make_map($p.find("[data-map=plan]")[0]);
			this.planLayer = L.layerGroup().addTo(this.planmap);
			this.fill_emp_select($p.find("[data-pl-emp]"), true);
			$p.find("[data-pl-date]").val(frappe.datetime.add_days(today(), 1));
			$p.on("click", "[data-act=pl-suggest]", () => this.plan_suggest());
			$p.on("click", "[data-act=pl-opt]", () => this.plan_optimise());
			$p.on("click", "[data-act=pl-save]", () => this.plan_save());
			$p.on("click", "[data-act=pl-add]", () => this.plan_add());
			$p.on("click", "[data-pl-op]", (e) => {
				const op = $(e.currentTarget).data("pl-op"), i = +$(e.currentTarget).data("i"), items = this.plan.items;
				if (op === "up" && i > 0) [items[i - 1], items[i]] = [items[i], items[i - 1]];
				if (op === "down" && i < items.length - 1) [items[i + 1], items[i]] = [items[i], items[i + 1]];
				if (op === "del") items.splice(i, 1);
				this.render_plan();
			});
		}
		open_planner(emp) {
			this.show_tab("planner");
			const $p = this.$root.find("[data-pane=planner]");
			this.fill_emp_select($p.find("[data-pl-emp]"), true);
			$p.find("[data-pl-emp]").val(emp);
			this.plan_suggest();
		}
		plan_args() {
			const $p = this.$root.find("[data-pane=planner]");
			return { field_employee: $p.find("[data-pl-emp]").val(), plan_date: $p.find("[data-pl-date]").val(), max_visits: $p.find("[data-pl-max]").val() || null };
		}
		plan_suggest() {
			const a = this.plan_args();
			if (!a.field_employee) return frappe.msgprint(__("Select an employee."));
			frappe.xcall(API + "suggest_plan", a).then((r) => { this.plan = r; this.render_plan(); });
		}
		plan_optimise() {
			const a = this.plan_args();
			if (!this.plan || !this.plan.items.length) return;
			frappe.xcall(API + "build_route", { field_employee: a.field_employee, plan_date: a.plan_date, customers: JSON.stringify(this.plan.items.map((i) => i.customer)) }).then((r) => {
				const reasons = {};
				this.plan.items.forEach((i) => (reasons[i.customer] = i.remarks));
				r.items.forEach((i) => (i.remarks = reasons[i.customer] || i.remarks));
				this.plan = r;
				this.render_plan();
				frappe.show_alert({ message: __("Route optimised: {0} km", [r.planned_distance_km]), indicator: "green" });
			});
		}
		plan_add() {
			const d = new frappe.ui.Dialog({
				title: __("Add customer"),
				fields: [{ fieldtype: "Link", options: "Customer", fieldname: "customer", label: __("Customer"), reqd: 1 }],
				primary_action_label: __("Add"),
				primary_action: (v) => {
					frappe.db.get_value("Customer", v.customer, ["customer_name", "fll_latitude", "fll_longitude"]).then(({ message: c }) => {
						if (!this.plan) this.plan = { items: [], planned_distance_km: 0 };
						if (!this.plan.items.find((i) => i.customer === v.customer))
							this.plan.items.push({ customer: v.customer, customer_name: c.customer_name, latitude: c.fll_latitude, longitude: c.fll_longitude, remarks: c.fll_latitude ? __("Added manually") : __("No GPS location") });
						this.render_plan();
						d.hide();
					});
				},
			});
			d.show();
		}
		plan_save() {
			const a = this.plan_args();
			if (!a.field_employee || !this.plan || !this.plan.items.length) return frappe.msgprint(__("Nothing to save."));
			frappe.xcall(API + "save_plan", { field_employee: a.field_employee, plan_date: a.plan_date, customers: JSON.stringify(this.plan.items.map((i) => ({ customer: i.customer, remarks: i.remarks }))) }).then((name) => {
				frappe.show_alert({ message: __("Visit plan {0} saved. It appears on the employee's phone.", [name]), indicator: "green" });
				this.$root.find("[data-pl-info]").html(`<a href="/app/visit-plan/${encodeURIComponent(name)}">${esc(name)}</a>`);
			});
		}
		render_plan() {
			const $p = this.$root.find("[data-pane=planner]");
			const items = this.plan.items;
			$p.find("[data-pl-info]").text(items.length ? __("{0} customers · {1} km · ~{2} h", [items.length, this.plan.planned_distance_km || "?", this.plan.estimated_hours || "?"]) : __("No customers with GPS found in this territory."));
			$p.find("[data-pl-list]").html(items.length ? items.map((it, i) => `<div class="fll-plan-row"><span class="seq">${i + 1}</span>
				<div class="info"><div><b>${esc(it.customer_name || it.customer)}</b> ${it.planned_time ? `<span class="faint">${String(it.planned_time).substr(0, 5)}</span>` : ""}</div>
				<div class="r">${esc(it.remarks || "")}${it.leg_distance_km ? ` · ${it.leg_distance_km} km` : ""}</div></div>
				<div class="ops"><button class="fll-btn sm icon" data-pl-op="up" data-i="${i}">↑</button><button class="fll-btn sm icon" data-pl-op="down" data-i="${i}">↓</button><button class="fll-btn sm icon" data-pl-op="del" data-i="${i}">${ic("x")}</button></div></div>`).join("") : `<div class="fll-empty">${__("No customers.")}</div>`);
			this.planLayer.clearLayers();
			const line = [];
			if (this.plan.start) {
				line.push(this.plan.start);
				L.marker(this.plan.start, { icon: L.divIcon({ className: "", html: '<div class="fll-dot" style="--sc:#16a34a;width:16px;height:16px"></div>', iconSize: [16, 16], iconAnchor: [8, 8] }) }).bindTooltip(__("Start point")).addTo(this.planLayer);
			}
			items.forEach((it, i) => {
				if (!it.latitude) return;
				line.push([it.latitude, it.longitude]);
				L.marker([it.latitude, it.longitude], { icon: this.pin(i + 1, this.cfg.brand_color || "#2563eb") }).bindTooltip(esc(it.customer_name || it.customer)).addTo(this.planLayer);
			});
			if (line.length > 1) L.polyline(line, { color: this.cfg.brand_color || "#2563eb", weight: 3, dashArray: "6 6" }).addTo(this.planLayer);
			if (line.length) this.planmap.fitBounds(line, { padding: [30, 30], maxZoom: 15 });
		}

		// ------------------------------------------------------------ ALERTS
		tpl_alerts() {
			return `<div class="fll-card"><div class="fll-card-head"><span class="t">${ic("bell")}${__("Alerts")}</span>
					<select class="fll-select" data-al-status><option value="Open">${__("Open")}</option><option value="">${__("All")}</option></select>
					<select class="fll-select" data-al-days><option value="1">${__("24 hours")}</option><option value="3">${__("3 days")}</option><option value="7">${__("7 days")}</option></select>
					<button class="fll-btn" data-act="al-ackall">${ic("check")} ${__("Acknowledge shown")}</button></div>
				<div class="fll-alert-sum" data-al-sum></div>
				<div data-al-list style="max-height:640px;overflow:auto"></div></div>`;
		}
		init_alerts() {
			const $p = this.$root.find("[data-pane=alerts]");
			$p.on("change", "select", () => { this.al_type = null; this.load_alerts(); });
			$p.on("click", "[data-ack]", (e) => this.ack([$(e.currentTarget).data("ack")]));
			$p.on("click", "[data-act=al-ackall]", () => this.ack(this.shown_alerts().filter((a) => a.status === "Open").map((a) => a.name)));
			$p.on("click", "[data-al-type]", (e) => { const t = $(e.currentTarget).data("al-type"); this.al_type = this.al_type === t ? null : t; this.render_alerts(); });
			$p.on("click", "[data-al-map]", (e) => {
				const [lat, lng] = String($(e.currentTarget).data("al-map")).split(",").map(Number);
				this.show_tab("live");
				this.map.setView([lat, lng], 17);
				L.popup().setLatLng([lat, lng]).setContent(esc($(e.currentTarget).data("al-txt"))).openOn(this.map);
			});
		}
		shown_alerts() {
			return (this.alerts || []).filter((a) => !this.al_type || a.alert_type === this.al_type);
		}
		load_alerts() {
			const $p = this.$root.find("[data-pane=alerts]");
			if (!$p.find("[data-al-list]").length) return;
			frappe.xcall(API + "get_alerts", { status: $p.find("[data-al-status]").val(), days: $p.find("[data-al-days]").val() }).then((rows) => { this.alerts = rows; this.render_alerts(); });
		}
		render_alerts() {
			const $p = this.$root.find("[data-pane=alerts]");
			const counts = {};
			(this.alerts || []).forEach((a) => (counts[a.alert_type] = (counts[a.alert_type] || 0) + 1));
			$p.find("[data-al-sum]").html(Object.keys(counts).length ? Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([t, n]) => `<span class="fll-chip ${this.al_type === t ? "on" : ""}" data-al-type="${esc(t)}" style="--sc:#e11d48">${ic(ALERT_ICON[t] || "alert")} ${esc(t)} <span class="n">${n}</span></span>`).join("") : `<span class="faint">${__("Nothing to show")}</span>`);
			const rows = this.shown_alerts();
			$p.find("[data-al-list]").html(rows.length ? rows.map((a) => {
				const c = SEV[a.severity] || SEV.Warning;
				return `<div class="fll-alert ${a.status !== "Open" ? "done" : ""}"><span class="ai" style="--sc:${c}">${ic(ALERT_ICON[a.alert_type] || "alert")}</span>
					<div class="body"><div class="ttl">${esc(a.alert_type)} <span class="fll-pill" style="--sc:${c}">${__(a.severity)}</span> <span class="muted" style="font-weight:500">${esc(a.employee_name || a.field_employee)}</span></div><div class="msg">${esc(a.message)}</div>
					<div class="meta">${frappe.datetime.str_to_user(a.alert_time)} · ${__(a.status)}${a.reference_name ? ` · <a href="/app/${frappe.router.slug(a.reference_doctype)}/${encodeURIComponent(a.reference_name)}">${esc(a.reference_name)}</a>` : ""}</div></div>
					<div class="ops">${a.latitude ? `<button class="fll-btn sm" data-al-map="${a.latitude},${a.longitude}" data-al-txt="${esc(a.alert_type + ": " + (a.employee_name || ""))}">${ic("pin")}</button>` : ""}
					${a.status === "Open" ? `<button class="fll-btn sm" data-ack="${esc(a.name)}">${ic("check")} ${__("OK")}</button>` : ""}</div></div>`;
			}).join("") : `<div class="fll-empty">${ic("check")}${__("No alerts. All good!")}</div>`);
		}
		ack(names) {
			if (!names.length) return;
			frappe.xcall(API + "acknowledge_alert", { names: JSON.stringify(names) }).then(() => { this.load_alerts(); this.refresh(true); });
		}

		// ------------------------------------------------------------ INSIGHTS
		tpl_insights() {
			return `<div class="fll-controls"><span class="lbl">${ic("spark")}${__("Smart insights")}</span>
					<select class="fll-select" data-in-range><option value="0">${__("Today")}</option><option value="6" selected>${__("Last 7 days")}</option><option value="29">${__("Last 30 days")}</option><option value="month">${__("This month")}</option></select>
					<span class="muted" style="font-size:11px">${__("Compares each person with the team and with the previous period.")}</span></div>
				<div class="fll-insights" data-in-list></div>`;
		}
		init_insights() {
			const $p = this.$root.find("[data-pane=insights]");
			$p.on("change", "[data-in-range]", () => this.load_insights());
			$p.on("click", "[data-in-emp]", (e) => { e.preventDefault(); this.open_playback($(e.currentTarget).data("in-emp"), this.in_to); });
			this.load_insights();
		}
		load_insights() {
			const $p = this.$root.find("[data-pane=insights]");
			const [from, to] = this.range_dates($p.find("[data-in-range]").val());
			this.in_to = to;
			$p.find("[data-in-list]").html(`<div class="fll-empty">${ic("spark")}${__("Analysing…")}</div>`);
			frappe.xcall(API + "get_insights", { from_date: from, to_date: to, ...this.filters() }).then((rows) => {
				$p.find("[data-in-list]").html(rows.map((r) => {
					const c = LEVEL[r.level] || LEVEL.info;
					const icon = /up /i.test(r.title) ? "up" : /down /i.test(r.title) ? "down" : LEVEL_ICON[r.level] || "info";
					return `<div class="fll-ins" style="--sc:${c}"><span class="ii">${ic(icon)}</span><div style="min-width:0"><div class="ttl">${esc(r.title)}</div><div class="txt">${esc(r.text)}</div>
						${r.field_employee ? `<a href="#" data-in-emp="${esc(r.field_employee)}">${ic("play")} ${__("View route")}</a>` : ""}</div></div>`;
				}).join(""));
			});
		}
	};
})();
