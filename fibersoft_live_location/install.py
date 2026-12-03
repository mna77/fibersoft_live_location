import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

ROLES = {
	"Live Location Manager": 1,
	"Live Location Supervisor": 1,
	"Field Sales User": 0,
}

CUSTOMER_FIELDS = {
	"Customer": [
		{
			"fieldname": "fll_location_section",
			"fieldtype": "Section Break",
			"label": "GPS Location",
			"collapsible": 1,
			"insert_after": None,  # filled at runtime (last field of Customer)
		},
		{
			"fieldname": "fll_location_map",
			"fieldtype": "HTML",
			"label": "Map",
			"insert_after": "fll_location_section",
		},
		{
			"fieldname": "fll_latitude",
			"fieldtype": "Float",
			"label": "Latitude",
			"precision": "7",
			"insert_after": "fll_location_map",
			"search_index": 1,
		},
		{
			"fieldname": "fll_longitude",
			"fieldtype": "Float",
			"label": "Longitude",
			"precision": "7",
			"insert_after": "fll_latitude",
		},
		{
			"fieldname": "fll_column_break",
			"fieldtype": "Column Break",
			"insert_after": "fll_longitude",
		},
		{
			"fieldname": "fll_checkin_radius",
			"fieldtype": "Int",
			"label": "Check-in Radius (m)",
			"description": "0 = use the default from Live Location Settings",
			"insert_after": "fll_column_break",
		},
		{
			"fieldname": "fll_location_source",
			"fieldtype": "Select",
			"label": "Location Source",
			"options": "\nManual\nFirst Check-in\nMap",
			"insert_after": "fll_checkin_radius",
			"read_only": 1,
		},
		{
			"fieldname": "fll_location_verified",
			"fieldtype": "Check",
			"label": "Location Verified",
			"insert_after": "fll_location_source",
		},
		{
			"fieldname": "fll_last_visit_date",
			"fieldtype": "Date",
			"label": "Last Field Visit",
			"insert_after": "fll_location_verified",
			"read_only": 1,
			"no_copy": 1,
		},
	]
}

INDEXES = [
	("Location Log", ["field_employee", "recorded_at"]),
	("Duty Session", ["field_employee", "session_date"]),
	("Customer Visit", ["field_employee", "visit_date"]),
	("Field Alert", ["field_employee", "alert_type", "alert_time"]),
	("Visit Plan", ["field_employee", "plan_date"]),
]


def after_install():
	setup()
	frappe.db.commit()


def after_migrate():
	setup()


def setup():
	create_roles()
	create_customer_fields()
	create_indexes()
	apply_settings_defaults()


def create_roles():
	for role, desk in ROLES.items():
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk}).insert(
				ignore_permissions=True
			)


def _anchor_field():
	"""Place the GPS section at the end of the Address & Contact tab (falls back to the last field)."""
	meta = frappe.get_meta("Customer")
	for candidate in ("last_name", "email_id", "primary_address"):
		if meta.has_field(candidate):
			return candidate
	std = [df.fieldname for df in meta.fields if not df.fieldname.startswith("fll_")]
	return std[-1] if std else "customer_name"


def create_customer_fields():
	spec = {"Customer": [dict(f) for f in CUSTOMER_FIELDS["Customer"]]}
	spec["Customer"][0]["insert_after"] = _anchor_field()
	create_custom_fields(spec, ignore_validate=True, update=True)


def create_indexes():
	for doctype, cols in INDEXES:
		try:
			frappe.db.add_index(doctype, cols)
		except Exception:
			frappe.log_error(title=f"Live Location: index on {doctype}")


def apply_settings_defaults():
	meta = frappe.get_meta("Live Location Settings")
	fresh = not frappe.db.sql(
		"select value from `tabSingles` where doctype='Live Location Settings' and field='settings_version' and ifnull(value, '') != ''"
	)
	doc = frappe.get_single("Live Location Settings")
	changed = False
	for df in meta.fields:
		if df.default in (None, ""):
			continue
		# Frappe stamps Time fields of a new document with "now"; force the declared default on first install
		if (fresh and df.fieldtype == "Time") or doc.get(df.fieldname) in (None, ""):
			doc.set(df.fieldname, df.default)
			changed = True
	if changed or not doc.settings_version:
		doc.flags.ignore_permissions = True
		doc.save()


def before_uninstall():
	for f in CUSTOMER_FIELDS["Customer"]:
		name = frappe.db.get_value("Custom Field", {"dt": "Customer", "fieldname": f["fieldname"]})
		if name:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True)


def validate_customer_location(doc, method=None):
	lat, lng = doc.get("fll_latitude"), doc.get("fll_longitude")
	if lat in (None, "") and lng in (None, ""):
		return
	lat, lng = float(lat or 0), float(lng or 0)
	if lat == 0 and lng == 0:
		doc.fll_latitude = doc.fll_longitude = None
		return
	if not (-90 <= lat <= 90 and -180 <= lng <= 180):
		frappe.throw(_("Latitude must be between -90 and 90 and longitude between -180 and 180."))
	if not doc.get("fll_location_source"):
		doc.fll_location_source = "Manual"
