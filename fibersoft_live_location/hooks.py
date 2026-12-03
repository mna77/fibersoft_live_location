app_name = "fibersoft_live_location"
app_title = "Fibersoft Live Location"
app_publisher = "Fibersoft"
app_description = "Real-time sales team GPS tracking and field force management"
app_email = "info@fibersoft.online"
app_license = "Proprietary"
app_logo_url = "/assets/fibersoft_live_location/images/logo.svg"

required_apps = ["erpnext"]

add_to_apps_screen = [
	{
		"name": "fibersoft_live_location",
		"logo": "/assets/fibersoft_live_location/images/logo.svg",
		"title": "Live Location",
		"route": "/app/live-map",
		"has_permission": "fibersoft_live_location.permissions.can_view_dashboard",
	}
]

# Small desk script: live alert toasts for managers/supervisors anywhere in the desk
app_include_js = ["/assets/fibersoft_live_location/js/fll_desk.js"]
app_include_css = ["/assets/fibersoft_live_location/css/fll_desk.css"]

doctype_js = {"Customer": "public/js/doctype/customer.js"}

after_install = "fibersoft_live_location.install.after_install"
after_migrate = "fibersoft_live_location.install.after_migrate"
before_uninstall = "fibersoft_live_location.install.before_uninstall"

# ------------------------------------------------------------------ Permissions
_tracked = ["Field Employee", "Duty Session", "Location Log", "Customer Visit", "Visit Plan", "Field Alert"]

permission_query_conditions = {
	dt: f"fibersoft_live_location.permissions.{dt.lower().replace(' ', '_')}_query" for dt in _tracked
}
has_permission = {dt: "fibersoft_live_location.permissions.has_permission" for dt in _tracked}

# ------------------------------------------------------------------ Scheduler
scheduler_events = {
	"cron": {
		# offline / idle / late start / long visit / zone checks
		"*/5 * * * *": ["fibersoft_live_location.tasks.every_five_minutes"],
		# close the day: missed visits, auto-close duty, recompute totals
		"45 23 * * *": ["fibersoft_live_location.tasks.end_of_day"],
	},
	"daily_long": ["fibersoft_live_location.tasks.purge_old_locations"],
}

# ------------------------------------------------------------------ Doc events
doc_events = {
	"Customer": {
		"validate": "fibersoft_live_location.install.validate_customer_location",
	},
}
