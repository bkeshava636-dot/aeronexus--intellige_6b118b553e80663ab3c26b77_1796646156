/* AeroNexus Leaflet Flight Map Module (M2 — HYD, BOM, VTZ) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let map = null;
  let layerGroup = null;

  function statusColor(status, severity) {
    if (status === "cancelled" || severity === "critical") return "#dc2626";
    if (status === "delayed") return "#d97706";
    if (status === "boarding" || status === "scheduled") return "#2563eb";
    return "#059669";
  }

  function renderOfflineFallback(container, flights) {
    const rows = (flights || []).slice(0, 8).map(function (f) {
      return (
        "<tr>" +
          '<td class="fw-bold">' + esc(f.flight_id) + "</td>" +
          "<td>" + esc(f.origin) + " → " + esc(f.destination) + "</td>" +
          "<td>" + window.AeroUI.statusBadge(f.status) + "</td>" +
          '<td class="tabular-nums">' + esc(f.lat != null ? f.lat.toFixed(2) : "—") + ", " + esc(f.lng != null ? f.lng.toFixed(2) : "—") + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(f.data_source || "mock") + "</td>" +
        "</tr>"
      );
    }).join("");
    container.innerHTML =
      '<div class="p-3 bg-white h-100 overflow-auto">' +
        '<div class="alert alert-warning small py-2 mb-2">' +
          '<i class="bi bi-wifi-off me-1"></i>Leaflet map tiles unavailable offline — displaying coordinate fallback table (MOCK positions).' +
        "</div>" +
        '<table class="an-table"><thead><tr><th>Flight</th><th>Route</th><th>Status</th><th>Coordinates</th><th>Source</th></tr></thead><tbody>' +
        rows + "</tbody></table>" +
      "</div>";
  }

  function ensureMap(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return null;
    if (typeof window.L !== "object" || !window.L.map) {
      return { offline: true, container: container };
    }
    if (!map) {
      map = window.L.map(containerId, { zoomControl: true, scrollWheelZoom: false }).setView([18.0, 77.8], 6);
      window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 18
      }).addTo(map);
      layerGroup = window.L.layerGroup().addTo(map);
    }
    return { offline: false, container: container };
  }

  function render(containerId, flights, airportFilter, statusFilter) {
    const state = ensureMap(containerId);
    if (!state) return;

    const filtered = (flights || []).filter(function (f) {
      if (!statusFilter || statusFilter === "all") return true;
      return f.status === statusFilter;
    });

    if (state.offline) {
      renderOfflineFallback(state.container, filtered);
      return;
    }

    layerGroup.clearLayers();
    const coords = window.AERONEXUS_CONFIG.airportCoords;

    // Hub markers (HYD, BOM, VTZ)
    ["HYD", "BOM", "VTZ"].forEach(function (code) {
      const c = coords[code];
      if (!c) return;
      const hubIcon = window.L.divIcon({
        className: "",
        html: '<div class="an-airport-pin">' + code + "</div>",
        iconSize: [46, 22],
        iconAnchor: [23, 11]
      });
      window.L.marker(c, { icon: hubIcon, zIndexOffset: 200 })
        .bindPopup("<strong>" + esc(window.AERONEXUS_CONFIG.airports[code].name) + "</strong><br>IATA: " + code + "<br><span class='text-muted'>Hub Airport</span>")
        .addTo(layerGroup);
    });

    // Routes + Flight Markers
    filtered.forEach(function (f) {
      const o = coords[f.origin];
      const d = coords[f.destination];
      const color = statusColor(f.status, f.severity);
      const isDisrupted = f.status === "delayed" || f.status === "cancelled" || f.severity === "critical";

      if (o && d) {
        window.L.polyline([o, d], {
          color: color,
          weight: isDisrupted ? 2.5 : 1.5,
          opacity: isDisrupted ? 0.72 : 0.35,
          dashArray: f.status === "cancelled" ? "6,6" : (f.status === "delayed" ? "4,5" : null)
        }).addTo(layerGroup);
      }

      if (typeof f.lat === "number" && typeof f.lng === "number") {
        const heading = (typeof f.heading === "number" ? f.heading : 90) - 45;
        const icon = window.L.divIcon({
          className: "",
          html: '<div class="an-plane-pin' + (isDisrupted ? " is-disrupted" : "") + '" style="background:' + color + ';" title="' + esc(f.flight_id) + '">' +
                '<i class="bi bi-airplane-fill" style="transform: rotate(' + heading + 'deg); display:inline-block;"></i></div>',
          iconSize: [28, 28],
          iconAnchor: [14, 14]
        });
        const popup =
          '<div style="min-width:190px;">' +
            '<div class="d-flex justify-content-between align-items-center mb-1">' +
              "<strong>" + esc(f.flight_id) + "</strong>" +
              '<span style="font-size:10px; font-weight:700; color:#d97706;">' + esc((f.data_source || "mock").toUpperCase()) + "</span>" +
            "</div>" +
            '<div class="small mb-1">' + esc(f.airline) + " · " + esc(f.origin) + " → " + esc(f.destination) + "</div>" +
            '<div class="small">Status: <strong>' + esc(f.status.replace(/_/g, " ")) + "</strong>" + (f.delay_minutes ? " (+" + esc(f.delay_minutes) + "m)" : "") + "</div>" +
            '<div class="small">Gate: ' + esc(f.gate || "—") + " · Pax: " + esc(f.passenger_count || 0) + "</div>" +
            '<div class="small text-muted mt-1">' + esc(f.reason || "") + "</div>" +
            '<div class="mt-2"><a href="/simulation?flight=' + encodeURIComponent(f.flight_id) + "&airport=" + encodeURIComponent(f.airport_code) + '" class="small fw-semibold">Simulate Disruption →</a></div>' +
          "</div>";
        window.L.marker([f.lat, f.lng], { icon: icon }).bindPopup(popup).addTo(layerGroup);
      }
    });

    // Focus view on selected airport
    const meta = window.AERONEXUS_CONFIG.airports[airportFilter || "ALL"];
    if (meta && meta.lat && meta.lng) {
      map.setView([meta.lat, meta.lng], meta.zoom || 7, { animate: true });
    } else if (meta && meta.center) {
      map.setView(meta.center, meta.zoom || 5, { animate: true });
    }
    window.setTimeout(function () { map.invalidateSize(); }, 150);
  }

  window.AeroMap = { render: render };
})();
