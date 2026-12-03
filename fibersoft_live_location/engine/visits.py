"""Customer visits: GPS check-in / check-out, photos, nearby customers."""

import base64

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, get_datetime, getdate, now_datetime

from fibersoft_live_location.engine import realtime
from fibersoft_live_location.utils.common import get_settings, to_system_datetime
from fibersoft_live_location.utils.geo import bbox, haversine, valid_coord

MAX_PHOTO_BYTES = 6 * 1024 * 1024
IMAGE_SIGNATURES = {b"\xff\xd8\xff": "jpg", b"\x89PNG": "png", b"RIFF": "webp"}


class VisitError(frappe.ValidationError):
	pass


def _party(customer=None, lead=None):
	if customer:
		c = frappe.db.get_value(
			"Customer", customer,
			["name", "customer_name", "territory", "fll_latitude", "fll_longitude", "fll_checkin_radius", "disabled"],
			as_dict=True,
		)
		if not c:
			frappe.throw(_("Customer {0} not found").format(customer), VisitError)
		return "Customer", c.name, c.customer_name, c
	if lead:
		lname = frappe.db.get_value("Lead", lead, ["name", "lead_name", "company_name", "territory"], as_dict=True)
		if not lname:
			frappe.throw(_("Lead {0} not found").format(lead), VisitError)
		return "Lead", lname.name, lname.company_name or lname.lead_name, frappe._dict(territory=lname.territory)
	frappe.throw(_("Select a customer or lead to check in."), VisitError)


def check_in(field_employee, customer=None, lead=None, client_time=None, latitude=None, longitude=None,
			 accuracy=None, visit_plan=None, purpose=None, client_uuid=None):
	if client_uuid:
		existing = frappe.db.get_value("Customer Visit", {"client_uuid": client_uuid}, "name")
		if existing:
			return frappe.get_doc("Customer Visit", existing)

	from fibersoft_live_location.engine.session import get_active_session

	s = get_settings()
	if not get_active_session(field_employee):
		frappe.throw(_("Start duty before checking in at a customer."), VisitError)

	party_type, party, party_name, info = _party(customer, lead)
	ts = to_system_datetime(client_time)

	# close a forgotten open visit so the queue never blocks
	open_visit = frappe.db.get_value("Customer Visit", {"field_employee": field_employee, "status": "Checked In"}, "name")
	if open_visit:
		check_out(field_employee, open_visit, client_time=ts, notes_append=_("Auto checked-out (next check-in started)."))

	distance = None
	within = 0
	tagged = 0
	radius = cint(info.get("fll_checkin_radius")) or cint(s.checkin_radius_meters)
	has_gps = valid_coord(latitude, longitude)
	if party_type == "Customer" and has_gps:
		if valid_coord(info.fll_latitude, info.fll_longitude):
			distance = haversine(latitude, longitude, info.fll_latitude, info.fll_longitude)
			within = 1 if distance <= radius else 0
			if not within and cint(s.enforce_checkin_radius):
				frappe.throw(
					_("You are {0} m away from {1}. Check-in is allowed within {2} m.").format(int(distance), party_name, radius),
					VisitError,
				)
		elif cint(s.auto_tag_customer_location) and flt(accuracy or 0) <= max(flt(s.max_accuracy_meters), 50):
			frappe.db.set_value(
				"Customer", party,
				{"fll_latitude": latitude, "fll_longitude": longitude, "fll_location_source": "First Check-in", "fll_location_verified": 0},
				update_modified=False,
			)
			tagged, within, distance = 1, 1, 0

	plan_name, item_name = _find_plan_item(field_employee, party if party_type == "Customer" else None, ts, visit_plan)

	doc = frappe.get_doc(
		{
			"doctype": "Customer Visit",
			"field_employee": field_employee,
			"visit_date": ts.date(),
			"party_type": party_type,
			"customer": party if party_type == "Customer" else None,
			"lead": party if party_type == "Lead" else None,
			"party_name": party_name,
			"territory": info.get("territory"),
			"status": "Checked In",
			"check_in_time": ts,
			"check_in_latitude": latitude if has_gps else None,
			"check_in_longitude": longitude if has_gps else None,
			"check_in_accuracy": accuracy,
			"distance_from_customer_m": distance,
			"within_radius": within,
			"location_tagged": tagged,
			"visit_plan": plan_name,
			"is_unplanned": 0 if plan_name else 1,
			"purpose": purpose,
			"client_uuid": client_uuid or None,
		}
	)
	doc.insert(ignore_permissions=True)

	if plan_name and item_name:
		frappe.db.set_value("Visit Plan Item", item_name, {"status": "Visited", "customer_visit": doc.name}, update_modified=False)
		update_plan_progress(plan_name)
	if party_type == "Customer":
		frappe.db.set_value("Customer", party, "fll_last_visit_date", ts.date(), update_modified=False)

	status = frappe.db.get_value("Field Employee", field_employee, "current_status")
	frappe.db.set_value(
		"Field Employee", field_employee,
		{"current_visit": doc.name, "current_status": "On Break" if status == "On Break" else "On Visit"},
		update_modified=False,
	)

	if party_type == "Customer" and distance is not None and not within:
		from fibersoft_live_location.engine.alerts import raise_alert

		raise_alert(
			field_employee, "Out Of Radius Check-in",
			_("Checked in at {0} while {1} m away (allowed {2} m).").format(party_name, int(distance), radius),
			latitude=latitude, longitude=longitude, reference_doctype="Customer Visit", reference_name=doc.name,
			dedupe=doc.name,
		)
	realtime.publish("fll_visit", {"field_employee": field_employee, "visit": doc.name, "party_name": party_name, "event": "check_in", "latitude": latitude, "longitude": longitude}, field_employee)
	return doc


def check_out(field_employee, visit, client_time=None, latitude=None, longitude=None, purpose=None, outcome=None,
			  notes=None, order_amount=None, collection_amount=None, next_follow_up=None, contact_person=None,
			  customer_rating=None, sales_order=None, notes_append=None, enforce_photo=False):
	doc = frappe.get_doc("Customer Visit", visit)
	if doc.field_employee != field_employee:
		frappe.throw(_("This visit belongs to another employee."), frappe.PermissionError)
	if doc.status != "Checked In":
		return doc
	s = get_settings()
	if enforce_photo and cint(s.require_photo_on_checkout) and not doc.photos:
		frappe.throw(_("Please take at least one photo before checking out."), VisitError)

	ts = to_system_datetime(client_time) if client_time else now_datetime()
	if ts < get_datetime(doc.check_in_time):
		ts = get_datetime(doc.check_in_time)
	doc.check_out_time = ts
	if valid_coord(latitude, longitude):
		doc.check_out_latitude = latitude
		doc.check_out_longitude = longitude
	doc.duration_minutes = round((ts - get_datetime(doc.check_in_time)).total_seconds() / 60.0, 1)
	for field, val in (("purpose", purpose), ("outcome", outcome), ("contact_person", contact_person),
					   ("next_follow_up", next_follow_up), ("sales_order", sales_order)):
		if val:
			doc.set(field, val)
	if order_amount not in (None, ""):
		doc.order_amount = flt(order_amount)
	if collection_amount not in (None, ""):
		doc.collection_amount = flt(collection_amount)
	if customer_rating not in (None, ""):
		r = flt(customer_rating)
		doc.customer_rating = r / 5.0 if r > 1 else r  # phone sends 1..5 stars
	if notes:
		doc.notes = notes
	if notes_append:
		doc.notes = ((doc.notes or "") + "\n" + notes_append).strip()
	doc.status = "Completed"
	doc.save(ignore_permissions=True)

	fe = frappe.db.get_value("Field Employee", field_employee, ["current_visit", "current_status"], as_dict=True)
	if fe and fe.current_visit == doc.name:
		frappe.db.set_value(
			"Field Employee", field_employee,
			{"current_visit": None, "current_status": "On Break" if fe.current_status == "On Break" else ("On Duty" if fe.current_status != "Off Duty" else "Off Duty")},
			update_modified=False,
		)
	realtime.publish("fll_visit", {"field_employee": field_employee, "visit": doc.name, "party_name": doc.party_name, "event": "check_out"}, field_employee)
	return doc


def add_photo(field_employee, visit, filedata, filename=None, caption=None, latitude=None, longitude=None,
			  captured_at=None, client_uuid=None):
	doc = frappe.get_doc("Customer Visit", visit)
	if doc.field_employee != field_employee:
		frappe.throw(_("This visit belongs to another employee."), frappe.PermissionError)
	if client_uuid and any(p.client_uuid == client_uuid for p in doc.photos):
		return doc
	s = get_settings()
	if len(doc.photos) >= cint(s.max_photos_per_visit or 5):
		frappe.throw(_("Maximum {0} photos per visit.").format(s.max_photos_per_visit), VisitError)
	if "," in (filedata or "")[:100]:
		filedata = filedata.split(",", 1)[1]
	try:
		content = base64.b64decode(filedata, validate=False)
	except Exception:
		frappe.throw(_("Invalid photo data."), VisitError)
	if not content or len(content) > MAX_PHOTO_BYTES:
		frappe.throw(_("Photo is empty or larger than 6 MB."), VisitError)
	ext = next((e for sig, e in IMAGE_SIGNATURES.items() if content.startswith(sig)), None)
	if not ext:
		frappe.throw(_("Only JPG, PNG or WEBP photos are allowed."), VisitError)
	fname = f"visit-{doc.name}-{len(doc.photos) + 1}-{frappe.generate_hash(length=6)}.{ext}"
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": fname,
			"attached_to_doctype": "Customer Visit",
			"attached_to_name": doc.name,
			"is_private": 1,
			"content": content,
		}
	)
	f.flags.ignore_permissions = True
	f.insert(ignore_permissions=True)
	doc.append(
		"photos",
		{
			"photo": f.file_url,
			"caption": (caption or "")[:140],
			"captured_at": to_system_datetime(captured_at) if captured_at else now_datetime(),
			"latitude": latitude if valid_coord(latitude, longitude) else None,
			"longitude": longitude if valid_coord(latitude, longitude) else None,
			"client_uuid": client_uuid,
		},
	)
	doc.flags.ignore_validate_update_after_submit = True
	doc.save(ignore_permissions=True)
	return doc


# ----------------------------------------------------------------- plans
def _find_plan_item(field_employee, customer, ts, visit_plan=None):
	if not customer:
		return visit_plan, None
	filters = {"field_employee": field_employee, "plan_date": ts.date(), "status": ["in", ["Planned", "In Progress"]]}
	if visit_plan:
		filters = {"name": visit_plan}
	for plan in frappe.get_all("Visit Plan", filters=filters, pluck="name"):
		item = frappe.db.get_value(
			"Visit Plan Item", {"parent": plan, "parenttype": "Visit Plan", "customer": customer, "status": ["in", ["Pending", "Missed"]]}, "name"
		)
		if item:
			return plan, item
	return None, None


def update_plan_progress(plan_name):
	items = frappe.get_all("Visit Plan Item", filters={"parent": plan_name, "parenttype": "Visit Plan"}, fields=["status"])
	if not items:
		return
	done = sum(1 for i in items if i.status == "Visited")
	pending = sum(1 for i in items if i.status == "Pending")
	status = "Completed" if pending == 0 else ("In Progress" if done else "Planned")
	frappe.db.set_value(
		"Visit Plan", plan_name, {"completion": round(100.0 * done / len(items), 1), "status": status}, update_modified=False
	)


# ----------------------------------------------------------------- nearby
def nearby_customers(latitude, longitude, radius_km=None, limit=30, territory=None, search=None):
	s = get_settings()
	if not valid_coord(latitude, longitude):
		return []
	latitude, longitude = float(latitude), float(longitude)
	radius_m = flt(radius_km or s.nearby_radius_km or 3) * 1000
	min_lat, max_lat, min_lng, max_lng = bbox(latitude, longitude, radius_m)
	conditions = ["disabled = 0", "fll_latitude between %(a)s and %(b)s", "fll_longitude between %(c)s and %(d)s"]
	values = {"a": min_lat, "b": max_lat, "c": min_lng, "d": max_lng}
	if territory:
		conditions.append("territory = %(t)s")
		values["t"] = territory
	if search:
		conditions.append("(customer_name like %(q)s or name like %(q)s)")
		values["q"] = f"%{search}%"
	rows = frappe.db.sql(
		f"""select name, customer_name, territory, customer_group, fll_latitude as latitude,
		fll_longitude as longitude, fll_last_visit_date as last_visit, fll_location_verified as verified
		from `tabCustomer` where {' and '.join(conditions)} limit 2000""",
		values,
		as_dict=True,
	)
	today = getdate()
	for r in rows:
		r["distance_m"] = round(haversine(latitude, longitude, r.latitude, r.longitude))
		r["days_since_visit"] = date_diff(today, r.last_visit) if r.last_visit else None
		r["last_visit"] = str(r.last_visit) if r.last_visit else None
	rows = [r for r in rows if r["distance_m"] <= radius_m]
	rows.sort(key=lambda r: r["distance_m"])
	return rows[: cint(limit) or 30]
