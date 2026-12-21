/* AeroNexus Baggage Controller (M2 — Task 4.2.3) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let allItems = [];

  function renderTable() {
    const q = (document.getElementById("bagSearch").value || "").trim().toLowerCase();
    const st = document.getElementById("bagStatusFilter").value;
    const type = document.getElementById("bagTypeFilter").value;

    const filtered = allItems.filter(function (b) {
      if (st && b.status !== st) return false;
      if (type && b.bag_type !== type) return false;
      if (q) {
        const hay = [b.bag_tag, b.pnr, b.flight_id, b.origin_belt, b.carousel, b.transfer_flight_id].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    document.getElementById("bagResultCount").textContent = filtered.length + " bag" + (filtered.length === 1 ? "" : "s");
    const tbody = document.getElementById("bagTableBody");
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="10" class="text-center text-muted py-4">No baggage tags match your filters.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered.map(function (b) {
      return (
        "<tr>" +
          '<td class="font-mono fw-bold">' + esc(b.bag_tag) + "</td>" +
          '<td class="font-mono">' + esc(b.pnr) + "</td>" +
          '<td class="fw-semibold">' + esc(b.flight_id) + '<div class="small text-muted">' + esc(b.airport_code) + "</div></td>" +
          '<td><span class="an-badge an-badge-neutral text-capitalize">' + esc(b.bag_type) + "</span></td>" +
          '<td class="tabular-nums">' + esc(b.weight_kg) + " kg</td>" +
          "<td>" + window.AeroUI.statusBadge(b.status) + "</td>" +
          "<td>" + esc(b.origin_belt) + " / " + esc(b.carousel) + "</td>" +
          "<td>" + esc(b.transfer_flight_id || "—") + "</td>" +
          '<td class="tabular-nums small">' + esc(window.AeroState.formatTimeIST(b.last_scan_utc, false)) + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(b.data_source || "mock") + "</td>" +
        "</tr>"
      );
    }).join("");
  }

  async function loadBaggage() {
    const airport = window.AeroState.get().airport;
    try {
      const res = await window.AeroAPI.getBaggage(airport);
      allItems = res.items || [];
      window.AeroUI.updateSourceBanner("bag-source-banner", res.data_source || "mock", "Baggage scope: " + airport + " (mock fixture).", res.updated_at_utc);
      window.AeroUI.setKpi("bag-total", allItems.length, "Active tags in view");
      window.AeroUI.setKpi("bag-atrisk", allItems.filter(function (b) { return b.status === "at_risk"; }).length, "Transfer deadline risk");
      window.AeroUI.setKpi("bag-rerouted", allItems.filter(function (b) { return b.status === "rerouted" || b.status === "hold"; }).length, "Awaiting reconciliation");
      window.AeroUI.setKpi("bag-loaded", allItems.filter(function (b) { return b.status === "loaded" || b.status === "sorted"; }).length, "Cleared for departure");
      renderTable();
    } catch (err) {
      window.AeroUI.updateSourceBanner("bag-source-banner", "unavailable", "Failed to load baggage: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["bagSearch", "bagStatusFilter", "bagTypeFilter"].forEach(function (id) {
      document.getElementById(id).addEventListener(id === "bagSearch" ? "input" : "change", renderTable);
    });
    document.getElementById("bagClearFilters").addEventListener("click", function () {
      document.getElementById("bagSearch").value = "";
      document.getElementById("bagStatusFilter").value = "";
      document.getElementById("bagTypeFilter").value = "";
      renderTable();
    });
    window.AeroState.on("airportChange", loadBaggage);
    window.AeroState.on("refreshRequested", loadBaggage);
    loadBaggage();
  });
})();
