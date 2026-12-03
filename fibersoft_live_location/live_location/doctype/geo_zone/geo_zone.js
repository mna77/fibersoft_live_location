frappe.ui.form.on("Geo Zone", {
	refresh(frm) { frm.trigger("render_map"); },
	shape(frm) { frm.trigger("render_map"); },
	render_map(frm) {
		const $w = frm.fields_dict.zone_map.$wrapper.empty();
		const $map = $('<div class="fll-form-map" style="height:420px"></div>').appendTo($w);
		$w.append(`<div class="fll-form-map-help">${frm.doc.shape === "Circle" ? __("Click the map to place the centre, then set the radius.") : __("Use the polygon tool (top-left) to draw the zone. Edit or delete with the tools below it.")}</div>`);
		Promise.all([fll_map_assets(), fll_map_settings()]).then(([, s]) => {
			if (frm.fll_map) frm.fll_map.remove();
			const map = L.map($map[0]).setView(s.center, s.zoom);
			frm.fll_map = map;
			L.tileLayer(s.tile_url, { attribution: s.tile_attribution, maxZoom: 19, subdomains: "abcd" }).addTo(map);
			const items = new L.FeatureGroup().addTo(map);
			const color = frm.doc.color || "#2563eb";
			if (frm.doc.shape === "Circle") {
				let c = null;
				const draw = () => {
					if (!frm.doc.center_latitude) return;
					const ll = [frm.doc.center_latitude, frm.doc.center_longitude];
					if (c) map.removeLayer(c);
					c = L.circle(ll, { radius: frm.doc.radius_m || 200, color }).addTo(map);
					map.fitBounds(c.getBounds(), { padding: [20, 20] });
				};
				draw();
				map.on("click", (e) => {
					frm.set_value("center_latitude", +e.latlng.lat.toFixed(7));
					frm.set_value("center_longitude", +e.latlng.lng.toFixed(7));
					if (!frm.doc.radius_m) frm.set_value("radius_m", 300);
					setTimeout(draw, 100);
				});
			} else {
				if (frm.doc.geojson) {
					try {
						L.geoJSON(JSON.parse(frm.doc.geojson), { style: { color } }).eachLayer((l) => items.addLayer(l));
						map.fitBounds(items.getBounds(), { padding: [20, 20] });
					} catch (e) { console.warn(e); }
				}
				map.addControl(new L.Control.Draw({
					draw: { polygon: { allowIntersection: false, shapeOptions: { color } }, rectangle: { shapeOptions: { color } }, polyline: false, circle: false, marker: false, circlemarker: false },
					edit: { featureGroup: items },
				}));
				const save = () => {
					const layers = items.getLayers();
					if (!layers.length) return frm.set_value("geojson", "");
					const geoms = layers.map((l) => l.toGeoJSON().geometry);
					const geo = geoms.length === 1 ? geoms[0] : { type: "MultiPolygon", coordinates: geoms.map((g) => g.coordinates) };
					frm.set_value("geojson", JSON.stringify(geo));
				};
				map.on(L.Draw.Event.CREATED, (e) => { items.addLayer(e.layer); save(); });
				map.on(L.Draw.Event.EDITED, save);
				map.on(L.Draw.Event.DELETED, save);
			}
			setTimeout(() => map.invalidateSize(), 300);
		});
	},
});
