frappe.ui.form.on("Customer Visit", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.check_in_latitude) return;
		frm.add_custom_button(__("Show on Map"), () => {
			const d = new frappe.ui.Dialog({ title: __("Check-in location"), size: "large", fields: [{ fieldtype: "HTML", fieldname: "map" }] });
			d.show();
			const $m = $('<div class="fll-form-map" style="height:420px"></div>').appendTo(d.fields_dict.map.$wrapper);
			Promise.all([fll_map_assets(), fll_map_settings()]).then(([, s]) => {
				const ll = [frm.doc.check_in_latitude, frm.doc.check_in_longitude];
				const map = L.map($m[0]).setView(ll, 17);
				L.tileLayer(s.tile_url, { attribution: s.tile_attribution, maxZoom: 19, subdomains: "abcd" }).addTo(map);
				L.marker(ll).bindTooltip(__("Check-in"), { permanent: true }).addTo(map);
				const pts = [ll];
				if (frm.doc.check_out_latitude) {
					L.circleMarker([frm.doc.check_out_latitude, frm.doc.check_out_longitude], { color: "#dc2626" }).bindTooltip(__("Check-out")).addTo(map);
					pts.push([frm.doc.check_out_latitude, frm.doc.check_out_longitude]);
				}
				if (frm.doc.customer) {
					frappe.db.get_value("Customer", frm.doc.customer, ["fll_latitude", "fll_longitude"]).then(({ message: c }) => {
						if (c && c.fll_latitude) {
							const cl = [c.fll_latitude, c.fll_longitude];
							L.circle(cl, { radius: s.checkin_radius, color: "#16a34a", fillOpacity: 0.08 }).addTo(map);
							L.circleMarker(cl, { color: "#16a34a" }).bindTooltip(__("Customer"), { permanent: true }).addTo(map);
							pts.push(cl);
							map.fitBounds(pts, { padding: [40, 40], maxZoom: 18 });
						}
					});
				}
				setTimeout(() => map.invalidateSize(), 250);
			});
		});
		if (!frm.doc.within_radius && frm.doc.distance_from_customer_m != null) {
			frm.dashboard.set_headline_alert(__("Checked in {0} m away from the customer's saved location.", [Math.round(frm.doc.distance_from_customer_m)]), "orange");
		}
	},
});
