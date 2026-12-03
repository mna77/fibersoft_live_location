#!/usr/bin/env python3
"""HTTP + real-time smoke test against a running site (exactly what the phone and dashboard do).

Usage (from any machine with Python 3.10+):
	pip install requests "python-socketio[client]" websocket-client
	python http_e2e.py --url http://test.local:8000 --socketio http://test.local:9000 --site test.local \
		--admin-user Administrator --admin-pwd admin --field-user bilal@fll.test --field-pwd Field@12345

Never point --rate-limit at production: it deliberately trips the login rate limiter for your IP.
"""

import argparse
import json
import sys
import threading
import time
import uuid

import requests

RESULTS = []


def check(cond, label, detail=""):
	RESULTS.append(bool(cond))
	print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail else ""))


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--url", required=True)
	ap.add_argument("--socketio")
	ap.add_argument("--site")
	ap.add_argument("--admin-user", default="Administrator")
	ap.add_argument("--admin-pwd", required=True)
	ap.add_argument("--field-user", required=True)
	ap.add_argument("--field-pwd", required=True)
	ap.add_argument("--rate-limit", action="store_true")
	a = ap.parse_args()
	M = a.url + "/api/method/fibersoft_live_location.api."

	admin = requests.Session()
	r = admin.post(a.url + "/api/method/login", data={"usr": a.admin_user, "pwd": a.admin_pwd})
	check(r.ok, "Manager desk login")
	import re

	m = re.search(r'csrf_token\s*=\s*"([^"]+)"', admin.get(a.url + "/app").text)
	if m:
		admin.headers["X-Frappe-CSRF-Token"] = m.group(1)

	# ---------------------------------------------------------- realtime listener (as the dashboard)
	got = []
	sio = None
	if a.socketio:
		import socketio

		sio = socketio.Client(reconnection=False)
		ns = "/" + (a.site or "")

		@sio.on("fll_location", namespace=ns)
		def _loc(data):
			got.append(data)

		try:
			sio.connect(a.socketio, namespaces=[ns], transports=["polling"],
						headers={"Cookie": "; ".join(f"{k}={v}" for k, v in admin.cookies.items()), "Origin": a.url})
			time.sleep(1.5)
			check(sio.connected, "Dashboard connected to realtime server")
		except Exception as e:
			check(False, "Dashboard connected to realtime server", repr(e))

	# ---------------------------------------------------------- phone login
	dev = "dev-" + uuid.uuid4().hex[:8]
	r = requests.post(M + "mobile.login", data={"usr": a.field_user, "pwd": a.field_pwd, "device_id": dev, "device_model": "Test Phone", "os_version": "Android 15", "app_version": "1.0.0"})
	body = r.json()
	check(r.ok and body["message"]["api_key"], "Phone login returns API token + bootstrap", r.status_code)
	tok = f"token {body['message']['api_key']}:{body['message']['api_secret']}"
	H = {"Authorization": tok, "Content-Type": "application/json"}
	boot = body["message"]["bootstrap"]
	check("settings" in boot and "schedule" in boot, "Bootstrap has settings and schedule")

	r = requests.post(M + "mobile.login", data={"usr": a.field_user, "pwd": a.field_pwd, "device_id": "another-phone"})
	check(r.status_code in (401, 403, 417) and "locked" in r.text.lower(), "Second phone blocked by device lock", r.status_code)

	r = requests.post(M + "mobile.login", data={"usr": a.field_user, "pwd": "wrong-password", "device_id": dev})
	check(r.status_code == 401, "Wrong password rejected", r.status_code)

	# ---------------------------------------------------------- sync over HTTP (JSON body, token auth)
	now_ms = int(time.time() * 1000)
	pts = [{"uuid": str(uuid.uuid4()), "ts": now_ms - (5 - i) * 30000, "lat": 32.19 + i * 0.002, "lng": 74.21 + i * 0.002, "acc": 6, "spd": 8.0, "bat": 64, "net": "Mobile"} for i in range(5)]
	events = []
	if not boot.get("active_session"):
		events.append({"uuid": str(uuid.uuid4()), "type": "duty_start", "ts": now_ms - 200000, "data": {"lat": 32.19, "lng": 74.21}})
	r = requests.post(M + "mobile.sync", headers=H, data=json.dumps({"locations": pts, "events": events, "heartbeat": {"bat": 64, "net": "Mobile", "gps": 1}}))
	res = r.json().get("message", {})
	check(r.ok and res["locations"]["accepted"] == 5, "Phone sync over HTTP stores points", r.status_code)
	r = requests.post(M + "mobile.sync", headers=H, data=json.dumps({"locations": pts}))
	check(r.ok and r.json()["message"]["locations"]["duplicates"] == 5, "Re-sent batch de-duplicated")

	if sio:
		for _ in range(40):
			if got:
				break
			time.sleep(0.25)
		check(bool(got) and got[-1].get("field_employee") and got[-1].get("trail"), "Dashboard received live location push (no refresh)", f"{len(got)} event(s)")
		sio.disconnect()

	r = requests.get(M + "mobile.nearby_customers", headers=H, params={"lat": 32.17, "lng": 74.185, "radius_km": 5})
	check(r.ok and isinstance(r.json()["message"], list), "Nearby customers API", f"{len(r.json().get('message', []))} found")
	r = requests.get(M + "dashboard.get_live", headers=H)
	check(r.status_code == 403, "Phone token cannot open manager dashboard API", r.status_code)

	# ---------------------------------------------------------- desk pages & assets
	r = admin.get(a.url + "/app/live-map")
	check(r.ok, "Dashboard page loads", r.status_code)
	r = admin.get(a.url + "/api/method/frappe.desk.desk_page.getpage", params={"name": "live-map"})
	check(r.ok and "FLLDashboard" in r.text, "Dashboard page script served")
	for asset in ("vendor/leaflet/leaflet.js", "vendor/leaflet.markercluster.js", "vendor/leaflet-heat.js", "vendor/leaflet-draw/leaflet.draw.js", "js/fll_desk.js"):
		r = requests.get(f"{a.url}/assets/fibersoft_live_location/{asset}")
		check(r.ok and len(r.content) > 100, f"Asset served: {asset}")
	r = admin.post(a.url + "/api/method/frappe.desk.query_report.run", data={"report_name": "Field Force 360", "filters": json.dumps({"view": "Salesperson Performance"})})
	check(r.ok and r.json()["message"]["result"] is not None, "Report runs over HTTP")
	r = admin.get(M + "dashboard.get_live")
	check(r.ok and r.json()["message"]["summary"]["total"] >= 1, "Manager dashboard API", json.dumps(r.json()["message"]["summary"])[:120])

	# ---------------------------------------------------------- revoke phone access
	fe = admin.get(a.url + "/api/resource/Field Employee", params={"filters": json.dumps([["user", "=", a.field_user]])}).json()["data"][0]["name"]
	admin.post(M + "dashboard.reset_device", data={"field_employee": fe, "revoke_access": 1})
	r = requests.post(M + "mobile.sync", headers=H, data=json.dumps({"locations": []}))
	check(r.status_code in (401, 403), "Revoked phone token is rejected", r.status_code)

	if a.rate_limit:
		codes = [requests.post(M + "mobile.login", data={"usr": "nobody@example.invalid", "pwd": "x"}).status_code for _ in range(12)]
		check(429 in codes, "Login rate limit kicks in", str(codes))

	print(f"\n==== {sum(RESULTS)}/{len(RESULTS)} HTTP checks passed ====")
	return 0 if all(RESULTS) else 1


if __name__ == "__main__":
	sys.exit(main())
