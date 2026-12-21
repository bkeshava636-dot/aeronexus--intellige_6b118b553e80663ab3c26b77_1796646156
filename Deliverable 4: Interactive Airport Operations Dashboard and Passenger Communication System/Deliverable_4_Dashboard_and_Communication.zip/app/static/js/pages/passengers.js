/* AeroNexus Passengers & Manifests Controller (M2 — Task 4.2.3) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let allItems = [];

  function populateFlightFilter() {
    const sel = document.getElementById("paxFlightFilter");
    const prev = sel.value;
    const flights = Array.from(new Set(allItems.map(function (p) { return p.flight_id; }))).sort();
    sel.innerHTML = '<option value="">All Flights</option>' + flights.map(function (fl) {
      return '<option value="' + esc(fl) + '">' + esc(fl) + "</option>";
    }).join("");
    if (flights.includes(prev)) sel.value = prev;
  }

  function renderTable() {
    const q = (document.getElementById("paxSearch").value || "").trim().toLowerCase();
    const fl = document.getElementById("paxFlightFilter").value;
    const risk = document.getElementById("paxRiskFilter").value;
    const st = document.getElementById("paxStatusFilter").value;

    const filtered = allItems.filter(function (p) {
      if (fl && p.flight_id !== fl) return false;
      if (risk && p.connection_risk !== risk) return false;
      if (st && p.booking_status !== st) return false;
      if (q) {
        const hay = [p.pnr, p.name, p.flight_id, p.seat, p.special_assistance, p.connection_flight_id].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    document.getElementById("paxResultCount").textContent = filtered.length + " record" + (filtered.length === 1 ? "" : "s");
    const tbody = document.getElementById("paxTableBody");
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="11" class="text-center text-muted py-4">No passenger records match your filters.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered.map(function (p) {
      const riskBadge = p.connection_risk === "none" ? '<span class="an-badge an-badge-neutral">None</span>' : window.AeroUI.severityBadge(p.connection_risk);
      return (
        "<tr>" +
          '<td class="font-mono fw-bold">' + esc(p.pnr) + "</td>" +
          "<td>" + esc(p.name) + '<div class="small text-muted font-mono">' + esc(p.contact_masked) + "</div></td>" +
          '<td class="fw-semibold">' + esc(p.flight_id) + '<div class="small text-muted">' + esc(p.airport_code) + "</div></td>" +
          "<td>" + esc(p.seat) + '<div class="small text-muted">' + esc(p.cabin_class) + "</div></td>" +
          "<td>" + window.AeroUI.statusBadge(p.booking_status) + "</td>" +
          "<td>" + esc(p.connection_flight_id || "—") + "</td>" +
          "<td>" + riskBadge + "</td>" +
          "<td>" + (p.special_assistance && p.special_assistance !== "None" ? '<span class="an-badge an-badge-sim">' + esc(p.special_assistance) + "</span>" : '<span class="text-muted">—</span>') + "</td>" +
          '<td class="tabular-nums">' + esc(p.baggage_count || 0) + "</td>" +
          "<td>" + window.AeroUI.statusBadge(p.notification_status) + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(p.data_source || "mock") + "</td>" +
        "</tr>"
      );
    }).join("");
  }

  async function loadPassengers() {
    const airport = window.AeroState.get().airport;
    try {
      const res = await window.AeroAPI.getPassengers(airport);
      allItems = res.items || [];
      window.AeroUI.updateSourceBanner("pax-source-banner", res.data_source || "mock", "Synthetic masked manifest fixtures (no real PII). Scope: " + airport, res.updated_at_utc);
      window.AeroUI.setKpi("pax-total", allItems.length, "Synthetic sample records");
      window.AeroUI.setKpi("pax-atrisk", allItems.filter(function (p) { return p.connection_risk === "high"; }).length, "Missed-connect protection");
      window.AeroUI.setKpi("pax-assist", allItems.filter(function (p) { return p.special_assistance && p.special_assistance !== "None"; }).length, "Priority escort list");
      window.AeroUI.setKpi("pax-rebook", allItems.filter(function (p) { return p.booking_status === "rebooking_required"; }).length, "Pending rebooking");
      populateFlightFilter();
      renderTable();
    } catch (err) {
      window.AeroUI.updateSourceBanner("pax-source-banner", "unavailable", "Failed to load passengers: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["paxSearch", "paxFlightFilter", "paxRiskFilter", "paxStatusFilter"].forEach(function (id) {
      document.getElementById(id).addEventListener(id === "paxSearch" ? "input" : "change", renderTable);
    });
    document.getElementById("paxClearFilters").addEventListener("click", function () {
      document.getElementById("paxSearch").value = "";
      document.getElementById("paxFlightFilter").value = "";
      document.getElementById("paxRiskFilter").value = "";
      document.getElementById("paxStatusFilter").value = "";
      renderTable();
    });
    window.AeroState.on("airportChange", loadPassengers);
    window.AeroState.on("refreshRequested", loadPassengers);
    loadPassengers();
  });
})();
