// Customer: GPS location picker (Live Location)
frappe.ui.form.on("Customer", {
	refresh(frm) {
		if (!frm.fields_dict.fll_location_map) return;
		const $w = frm.fields_dict.fll_location_map.$wrapper.empty();
		const $map = $('<div class="fll-form-map"></div>').appendTo($w);
		$w.append(`<div class="fll-form-map-help">${__("Click the map or drag the pin to set this customer's location. The circle shows the check-in radius.")}</div>`);
		Promise.all([fll_map_assets(), fll_map_settings()]).then(([, s]) => {
			if (frm.fll_map) { frm.fll_map.remove(); }
			const lat = frm.doc.fll_latitude, lng = frm.doc.fll_longitude;
			const has = lat && lng;
			const map = L.map($map[0]).setView(has ? [lat, lng] : s.center, has ? 16 : s.zoom);
			frm.fll_map = map;
			L.tileLayer(s.tile_url, { attribution: s.tile_attribution, maxZoom: 19, subdomains: "abcd" }).addTo(map);
			const radius = frm.doc.fll_checkin_radius || s.checkin_radius;
			let marker = null, circle = null;
			const place = (ll, save) => {
				if (!marker) {
					marker = L.marker(ll, { draggable: frm.perm[0] && frm.perm[0].write }).addTo(map);
					circle = L.circle(ll, { radius, color: "#2563eb", weight: 1, fillOpacity: 0.08 }).addTo(map);
					marker.on("dragend", () => place(marker.getLatLng(), true));
				}
				marker.setLatLng(ll); circle.setLatLng(ll);
				if (save) {
					frm.set_value("fll_latitude", +(+ll.lat).toFixed(7));
					frm.set_value("fll_longitude", +(+ll.lng).toFixed(7));
					frm.set_value("fll_location_source", "Map");
				}
			};
			if (has) place(L.latLng(lat, lng));
			if (frm.perm[0] && frm.perm[0].write) map.on("click", (e) => place(e.latlng, true));
			setTimeout(() => map.invalidateSize(), 300);
		});
		if (frm.doc.fll_latitude && frm.doc.fll_longitude) {
			frm.add_custom_button(__("Open in Google Maps"), () => window.open(`https://www.google.com/maps?q=${frm.doc.fll_latitude},${frm.doc.fll_longitude}`), __("Location"));
		}
		frm.add_custom_button(__("Visits"), () => frappe.set_route("List", "Customer Visit", { customer: frm.doc.name }), __("Location"));
	},
});
