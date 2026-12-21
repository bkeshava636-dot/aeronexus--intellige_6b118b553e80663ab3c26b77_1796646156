/* AeroNexus Flights Page Controller (M2 — Task 4.2.3) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let allItems = [];

  function openFlightDetail(f) {
    const html =
      '<div class="row g-3 small">' +
        '<div class="col-6"><strong>Flight ID:</strong> ' + esc(f.flight_id) + "</div>" +
        '<div class="col-6"><strong>Airline:</strong> ' + esc(f.airline) + "</div>" +
        '<div class="col-6"><strong>Route:</strong> ' + esc(f.origin) + " → " + esc(f.destination) + "</div>" +
        '<div class="col-6"><strong>Aircraft:</strong> ' + esc(f.aircraft_type || "—") + "</div>" +
        '<div class="col-6"><strong>Gate / Terminal:</strong> ' + esc(f.gate || "—") + " / " + esc(f.terminal || "—") + "</div>" +
        '<div class="col-6"><strong>ICAO24:</strong> <code>' + esc(f.icao24 || "—") + "</code></div>" +
        '<div class="col-6"><strong>Scheduled (IST):</strong> ' + esc(window.AeroState.formatTimeIST(f.scheduled_departure_utc, true)) + "</div>" +
        '<div class="col-6"><strong>Scheduled (UTC):</strong> ' + esc(window.AeroState.formatTimeUTC(f.scheduled_departure_utc)) + "</div>" +
        '<div class="col-6"><strong>Passengers:</strong> ' + esc(f.passenger_count || 0) + " (" + esc(f.connecting_passengers || 0) + " connecting)</div>" +
        '<div class="col-6"><strong>Delay:</strong> ' + (f.delay_minutes ? "+" + esc(f.delay_minutes) + " min" : "None") + "</div>" +
        '<div class="col-12"><strong>Reason / Status Note:</strong> ' + esc(f.reason || "—") + "</div>" +
        '<div class="col-12 d-flex gap-2 align-items-center"><strong>Data Source:</strong> ' + window.AeroUI.sourceBadge(f.data_source || "mock") + " " + window.AeroUI.severityBadge(f.severity) + "</div>" +
      "</div>";
    const footer =
      '<a href="/simulation?flight=' + encodeURIComponent(f.flight_id) + "&airport=" + encodeURIComponent(f.airport_code) + '" class="btn btn-primary btn-sm"><i class="bi bi-lightning-charge me-1"></i>Simulate Disruption</a>' +
      '<button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Close</button>';
    window.AeroUI.openDetailModal("Flight " + f.flight_id + " · " + f.origin + " → " + f.destination, html, footer);
  }

  function renderTable() {
    const q = (document.getElementById("flightSearch").value || "").trim().toLowerCase();
    const st = document.getElementById("flightStatusFilter").value;
    const sev = document.getElementById("flightSeverityFilter").value;

    const filtered = allItems.filter(function (f) {
      if (st && f.status !== st) return false;
      if (sev && (f.severity || "none") !== sev) return false;
      if (q) {
        const hay = [f.flight_id, f.airline, f.origin, f.destination, f.gate, f.reason].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    document.getElementById("flightsResultCount").textContent = filtered.length + " flight" + (filtered.length === 1 ? "" : "s");
    const tbody = document.getElementById("flightsTableBody");
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="12" class="text-center text-muted py-4">No flights match your filters.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered.map(function (f, i) {
      return (
        '<tr class="is-clickable" data-idx="' + i + '">' +
          '<td class="fw-bold">' + esc(f.flight_id) + "</td>" +
          "<td>" + esc(f.airline) + "</td>" +
          "<td>" + esc(f.origin) + " → " + esc(f.destination) + "</td>" +
          '<td class="tabular-nums">' + esc(window.AeroState.formatTimeIST(f.scheduled_departure_utc, false)) + "</td>" +
          '<td class="tabular-nums">' + esc(f.estimated_departure_utc ? window.AeroState.formatTimeIST(f.estimated_departure_utc, false) : "—") + "</td>" +
          "<td>" + window.AeroUI.statusBadge(f.status) + "</td>" +
          '<td class="tabular-nums">' + (f.delay_minutes ? ("+" + esc(f.delay_minutes) + "m") : "0m") + "</td>" +
          "<td>" + window.AeroUI.severityBadge(f.severity) + "</td>" +
          "<td>" + esc(f.gate || "—") + "</td>" +
          '<td class="tabular-nums">' + esc(f.passenger_count || 0) + ' <span class="text-muted">(' + esc(f.connecting_passengers || 0) + ")</span></td>" +
          "<td>" + window.AeroUI.sourceBadge(f.data_source || "mock") + "</td>" +
          '<td><a class="btn btn-sm btn-outline-primary py-0 px-2" href="/simulation?flight=' + encodeURIComponent(f.flight_id) + "&airport=" + encodeURIComponent(f.airport_code) + '" onclick="event.stopPropagation();">Sim</a></td>' +
        "</tr>"
      );
    }).join("");

    tbody.querySelectorAll("tr[data-idx]").forEach(function (row) {
      row.addEventListener("click", function () { openFlightDetail(filtered[Number(row.dataset.idx)]); });
    });
  }

  async function loadFlights() {
    const airport = window.AeroState.get().airport;
    try {
      const res = await window.AeroAPI.getFlights(airport);
      allItems = res.items || [];
      window.AeroUI.updateSourceBanner("flights-source-banner", res.data_source || "mock", "Flights scope: " + airport + " (" + (res.data_source || "mock").toUpperCase() + ").", res.updated_at_utc);
      window.AeroUI.setKpi("flt-total", allItems.length, "Active schedule view");
      window.AeroUI.setKpi("flt-ontime", allItems.filter(function (f) { return ["on_time", "departed", "boarding", "scheduled"].includes(f.status); }).length, "Operating normally");
      window.AeroUI.setKpi("flt-delayed", allItems.filter(function (f) { return f.status === "delayed"; }).length, "Requiring monitoring");
      window.AeroUI.setKpi("flt-cancelled", allItems.filter(function (f) { return f.status === "cancelled"; }).length, "Rebooking impacted");
      renderTable();
    } catch (err) {
      window.AeroUI.updateSourceBanner("flights-source-banner", "unavailable", "Failed to load flights: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["flightSearch", "flightStatusFilter", "flightSeverityFilter"].forEach(function (id) {
      const el = document.getElementById(id);
      if (el) el.addEventListener(id === "flightSearch" ? "input" : "change", renderTable);
    });
    document.getElementById("flightClearFilters").addEventListener("click", function () {
      document.getElementById("flightSearch").value = "";
      document.getElementById("flightStatusFilter").value = "";
      document.getElementById("flightSeverityFilter").value = "";
      renderTable();
    });
    const syncBtn = document.getElementById("syncLiveFlightsBtn");
    if (syncBtn) {
      syncBtn.addEventListener("click", async function () {
        const icon = document.getElementById("syncLiveIcon");
        const airport = window.AeroState.get().airport || "ALL";
        syncBtn.disabled = true;
        if (icon) icon.classList.add("an-spin");
        try {
          const resp = await fetch("/api/v1/flights/sync-live", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ airport_code: airport })
          });
          const data = await resp.json();
          if (!resp.ok) throw new Error((data.error && data.error.message) || "Live sync failed");
          window.AeroUI.showToast(
            "Synced " + (data.synced_flights || 0) + " " + String(data.data_source || "mock").toUpperCase() + " flight(s) for " + airport + ".",
            data.data_source === "live" ? "success" : "info"
          );
          await loadFlights();
        } catch (err) {
          window.AeroUI.showToast("Live sync failed: " + err.message, "danger");
        } finally {
          syncBtn.disabled = false;
          if (icon) icon.classList.remove("an-spin");
        }
      });
    }
    window.AeroState.on("airportChange", loadFlights);
    window.AeroState.on("refreshRequested", loadFlights);
    loadFlights();
  });
})();
