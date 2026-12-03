"""Pure-python geo helpers (no Frappe imports, unit-testable)."""

import math
from datetime import datetime

EARTH_R = 6371008.8  # metres


def haversine(lat1, lon1, lat2, lon2):
	"""Great-circle distance in metres."""
	if None in (lat1, lon1, lat2, lon2):
		return 0.0
	p1, p2 = math.radians(lat1), math.radians(lat2)
	dp = p2 - p1
	dl = math.radians(lon2 - lon1)
	a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
	return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def valid_coord(lat, lng):
	try:
		lat, lng = float(lat), float(lng)
	except (TypeError, ValueError):
		return False
	if lat == 0 and lng == 0:
		return False
	return -90 <= lat <= 90 and -180 <= lng <= 180


def bbox(lat, lng, radius_m):
	"""Bounding box (min_lat, max_lat, min_lng, max_lng) around a point."""
	dlat = math.degrees(radius_m / EARTH_R)
	dlng = math.degrees(radius_m / (EARTH_R * max(math.cos(math.radians(lat)), 1e-6)))
	return lat - dlat, lat + dlat, lng - dlng, lng + dlng


# ----------------------------------------------------------------- polygons
def _point_in_ring(lat, lng, ring):
	"""Ray casting. ring = [[lng, lat], ...] (GeoJSON order)."""
	inside = False
	n = len(ring)
	j = n - 1
	for i in range(n):
		xi, yi = ring[i][0], ring[i][1]
		xj, yj = ring[j][0], ring[j][1]
		if (yi > lat) != (yj > lat):
			x_cross = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
			if lng < x_cross:
				inside = not inside
		j = i
	return inside


def point_in_polygon(lat, lng, geometry):
	"""geometry: GeoJSON dict (Feature, FeatureCollection, Polygon or MultiPolygon)."""
	if not geometry:
		return False
	t = geometry.get("type")
	if t == "FeatureCollection":
		return any(point_in_polygon(lat, lng, f) for f in geometry.get("features", []))
	if t == "Feature":
		return point_in_polygon(lat, lng, geometry.get("geometry"))
	if t == "Polygon":
		rings = geometry.get("coordinates") or []
		if not rings or not _point_in_ring(lat, lng, rings[0]):
			return False
		return not any(_point_in_ring(lat, lng, hole) for hole in rings[1:])
	if t == "MultiPolygon":
		return any(point_in_polygon(lat, lng, {"type": "Polygon", "coordinates": c}) for c in geometry.get("coordinates", []))
	return False


def polygon_area_sqkm(geometry):
	"""Approximate area of a GeoJSON polygon (equirectangular projection)."""
	if not geometry:
		return 0.0
	t = geometry.get("type")
	if t == "FeatureCollection":
		return sum(polygon_area_sqkm(f) for f in geometry.get("features", []))
	if t == "Feature":
		return polygon_area_sqkm(geometry.get("geometry"))
	if t == "MultiPolygon":
		return sum(polygon_area_sqkm({"type": "Polygon", "coordinates": c}) for c in geometry.get("coordinates", []))
	if t != "Polygon":
		return 0.0
	ring = (geometry.get("coordinates") or [[]])[0]
	if len(ring) < 3:
		return 0.0
	lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
	pts = [(math.radians(p[0]) * EARTH_R * math.cos(lat0), math.radians(p[1]) * EARTH_R) for p in ring]
	area = 0.0
	for i in range(len(pts)):
		x1, y1 = pts[i]
		x2, y2 = pts[(i + 1) % len(pts)]
		area += x1 * y2 - x2 * y1
	return abs(area) / 2 / 1e6


# ----------------------------------------------------------------- stops / idle
def detect_stops(points, radius_m=60, min_minutes=5):
	"""Group consecutive points that stay within radius_m for at least min_minutes.

	points: iterable of dicts with lat, lng, t (datetime) - sorted by t.
	returns list of dict(lat, lng, start, end, minutes, points)
	"""
	stops = []
	cluster = []
	c_lat = c_lng = 0.0

	def flush():
		if len(cluster) >= 2:
			mins = (cluster[-1]["t"] - cluster[0]["t"]).total_seconds() / 60.0
			if mins >= min_minutes:
				stops.append(
					{
						"lat": c_lat,
						"lng": c_lng,
						"start": cluster[0]["t"],
						"end": cluster[-1]["t"],
						"minutes": round(mins, 1),
						"points": len(cluster),
					}
				)

	for p in points:
		if not cluster:
			cluster = [p]
			c_lat, c_lng = p["lat"], p["lng"]
			continue
		if haversine(c_lat, c_lng, p["lat"], p["lng"]) <= radius_m:
			cluster.append(p)
			n = len(cluster)
			c_lat += (p["lat"] - c_lat) / n
			c_lng += (p["lng"] - c_lng) / n
		else:
			flush()
			cluster = [p]
			c_lat, c_lng = p["lat"], p["lng"]
	flush()
	return stops


def overlap_minutes(a_start, a_end, b_start, b_end):
	if not (a_start and a_end and b_start and b_end):
		return 0.0
	s = max(a_start, b_start)
	e = min(a_end, b_end)
	return max(0.0, (e - s).total_seconds() / 60.0)


# ----------------------------------------------------------------- route optimisation
def _dist_matrix(nodes):
	n = len(nodes)
	m = [[0.0] * n for _ in range(n)]
	for i in range(n):
		for j in range(i + 1, n):
			d = haversine(nodes[i][0], nodes[i][1], nodes[j][0], nodes[j][1])
			m[i][j] = m[j][i] = d
	return m


def _route_len(order, m, start_fixed):
	total = 0.0
	for a, b in zip(order, order[1:]):
		total += m[a][b]
	return total


def optimize_route(stops, start=None, max_iterations=2000):
	"""Order stops (list of (lat, lng)) to minimise travel. Open route (no return).

	Nearest-neighbour seed + 2-opt improvement. Returns (order indexes into stops, total metres).
	"""
	if not stops:
		return [], 0.0
	nodes = list(stops)
	has_start = start is not None
	if has_start:
		nodes = [tuple(start)] + nodes
	m = _dist_matrix(nodes)
	n = len(nodes)

	# nearest neighbour
	first = 0
	if not has_start:
		# start from the stop furthest from the centroid (gives a good open path)
		clat = sum(p[0] for p in nodes) / n
		clng = sum(p[1] for p in nodes) / n
		first = max(range(n), key=lambda i: haversine(clat, clng, nodes[i][0], nodes[i][1]))
	order = [first]
	left = set(range(n)) - {first}
	while left:
		last = order[-1]
		nxt = min(left, key=lambda j: m[last][j])
		order.append(nxt)
		left.remove(nxt)

	# 2-opt (keep index 0 fixed when a start point is given)
	lo = 1 if has_start else 0
	improved = True
	it = 0
	while improved and it < max_iterations:
		improved = False
		it += 1
		for i in range(lo, n - 1):
			for k in range(i + 1, n):
				a = order[i - 1] if i > 0 else None
				b = order[i]
				c = order[k]
				d = order[k + 1] if k + 1 < n else None
				before = (m[a][b] if a is not None else 0) + (m[c][d] if d is not None else 0)
				after = (m[a][c] if a is not None else 0) + (m[b][d] if d is not None else 0)
				if after + 1e-6 < before:
					order[i : k + 1] = reversed(order[i : k + 1])
					improved = True
	total = _route_len(order, m, has_start)
	if has_start:
		order = [i - 1 for i in order if i != 0]
	return order, total


# ----------------------------------------------------------------- simplification
def _perp_dist(p, a, b):
	# metres, using local equirectangular projection
	lat0 = math.radians(a[0])
	ax, ay = math.radians(a[1]) * math.cos(lat0) * EARTH_R, math.radians(a[0]) * EARTH_R
	bx, by = math.radians(b[1]) * math.cos(lat0) * EARTH_R, math.radians(b[0]) * EARTH_R
	px, py = math.radians(p[1]) * math.cos(lat0) * EARTH_R, math.radians(p[0]) * EARTH_R
	dx, dy = bx - ax, by - ay
	if dx == 0 and dy == 0:
		return math.hypot(px - ax, py - ay)
	t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
	return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(points, tolerance_m=8, key=lambda p: (p[0], p[1])):
	"""Douglas-Peucker (iterative). Keeps first/last. Returns the kept items."""
	n = len(points)
	if n < 3:
		return list(points)
	keep = [False] * n
	keep[0] = keep[-1] = True
	stack = [(0, n - 1)]
	while stack:
		s, e = stack.pop()
		a, b = key(points[s]), key(points[e])
		idx, dmax = -1, 0.0
		for i in range(s + 1, e):
			d = _perp_dist(key(points[i]), a, b)
			if d > dmax:
				idx, dmax = i, d
		if dmax > tolerance_m and idx > 0:
			keep[idx] = True
			stack.append((s, idx))
			stack.append((idx, e))
	return [p for p, k in zip(points, keep) if k]


def minutes_between(a, b):
	if not a or not b:
		return 0.0
	if isinstance(a, str):
		a = datetime.fromisoformat(a)
	if isinstance(b, str):
		b = datetime.fromisoformat(b)
	return (b - a).total_seconds() / 60.0
