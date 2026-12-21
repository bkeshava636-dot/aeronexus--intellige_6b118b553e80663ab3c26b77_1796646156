/* AeroNexus Gates Controller (M2 — Task 4.2.3) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let allItems = [];

  function openGateModal(g) {
    window.AeroUI.openDetailModal(
      "Gate " + g.gate_id + " (" + g.airport_code + " · " + g.terminal + ")",
      '<div class="row g-2 small">' +
        '<div class="col-6"><strong>Status:</strong> ' + window.AeroUI.statusBadge(g.status) + "</div>" +
        '<div class="col-6"><strong>Stand Type:</strong> ' + esc(g.stand_type) + "</div>" +
        '<div class="col-6"><strong>Assigned Flight:</strong> ' + esc(g.assigned_flight_id || "None") + "</div>" +
        '<div class="col-6"><strong>Next Flight:</strong> ' + esc(g.next_flight_id || "None") + "</div>" +
        '<div class="col-6"><strong>Capacity:</strong> ' + esc(g.aircraft_capacity) + "</div>" +
        '<div class="col-6"><strong>Turnaround:</strong> ' + esc(g.turnaround_window) + "</div>" +
        '<div class="col-12"><strong>Conflict / Ops Note:</strong> ' + esc(g.conflict_note || "None") + "</div>" +
      "</div>"
    );
  }

  function getFiltered() {
    const q = (document.getElementById("gateSearch").value || "").trim().toLowerCase();
    const st = document.getElementById("gateStatusFilter").value;
    const term = document.getElementById("gateTerminalFilter").value;
    return allItems.filter(function (g) {
      if (st && g.status !== st) return false;
      if (term && g.terminal !== term) return false;
      if (q) {
        const hay = [g.gate_id, g.airport_code, g.terminal, g.assigned_flight_id, g.next_flight_id, g.conflict_note].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
  }

  function render() {
    const filtered = getFiltered();
    document.getElementById("gatesResultCount").textContent = filtered.length + " gate" + (filtered.length === 1 ? "" : "s");

    const grid = document.getElementById("gatesGrid");
    grid.innerHTML = filtered.length
      ? filtered.map(function (g, idx) {
          return (
            '<div class="an-gate-tile status-' + esc(g.status) + '" data-idx="' + idx + '">' +
              '<div class="d-flex justify-content-between align-items-center mb-1">' +
                '<span class="fw-bold">' + esc(g.gate_id) + '</span>' +
                '<span class="small text-muted">' + esc(g.airport_code) + "·" + esc(g.terminal) + "</span>" +
              "</div>" +
              '<div class="mb-2">' + window.AeroUI.statusBadge(g.status) + "</div>" +
              '<div class="small">Flight: <strong>' + esc(g.assigned_flight_id || "—") + "</strong></div>" +
              (g.conflict_note ? '<div class="small text-danger mt-1 text-truncate" title="' + esc(g.conflict_note) + '">' + esc(g.conflict_note) + "</div>" : "") +
            "</div>"
          );
        }).join("")
      : '<div class="text-muted small">No gates match filters.</div>';

    grid.querySelectorAll(".an-gate-tile").forEach(function (el) {
      el.addEventListener("click", function () { openGateModal(filtered[Number(el.dataset.idx)]); });
    });

    const tbody = document.getElementById("gatesTableBody");
    tbody.innerHTML = filtered.length
      ? filtered.map(function (g) {
          return (
            "<tr>" +
              '<td class="fw-bold">' + esc(g.gate_id) + "</td>" +
              "<td>" + esc(g.airport_code) + "</td>" +
              "<td>" + esc(g.terminal) + "</td>" +
              "<td>" + esc(g.stand_type) + "</td>" +
              "<td>" + window.AeroUI.statusBadge(g.status) + "</td>" +
              '<td class="fw-semibold">' + esc(g.assigned_flight_id || "—") + "</td>" +
              "<td>" + esc(g.next_flight_id || "—") + "</td>" +
              '<td class="small">' + esc(g.turnaround_window) + "</td>" +
              '<td class="small ' + (g.status === "conflict" ? "text-danger fw-semibold" : "text-muted") + '">' + esc(g.conflict_note || "—") + "</td>" +
              "<td>" + window.AeroUI.sourceBadge(g.data_source || "mock") + "</td>" +
            "</tr>"
          );
        }).join("")
      : '<tr><td colspan="10" class="text-center text-muted py-4">No gates match your filters.</td></tr>';
  }

  async function loadGates() {
    const airport = window.AeroState.get().airport;
    try {
      const res = await window.AeroAPI.getGates(airport);
      allItems = res.items || [];
      window.AeroUI.updateSourceBanner("gates-source-banner", res.data_source || "mock", "Gate allocation scope: " + airport + " (mock fixture).", res.updated_at_utc);
      window.AeroUI.setKpi("gate-total", allItems.length, "Contact & remote stands");
      window.AeroUI.setKpi("gate-available", allItems.filter(function (g) { return g.status === "available"; }).length, "Ready for reassignment");
      window.AeroUI.setKpi("gate-occupied", allItems.filter(function (g) { return g.status === "occupied"; }).length, "Active turnaround");
      window.AeroUI.setKpi("gate-conflict", allItems.filter(function (g) { return g.status === "conflict"; }).length, "Requires Gate Agent action");
      render();
    } catch (err) {
      window.AeroUI.updateSourceBanner("gates-source-banner", "unavailable", "Failed to load gates: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["gateSearch", "gateStatusFilter", "gateTerminalFilter"].forEach(function (id) {
      document.getElementById(id).addEventListener(id === "gateSearch" ? "input" : "change", render);
    });
    document.getElementById("gateClearFilters").addEventListener("click", function () {
      document.getElementById("gateSearch").value = "";
      document.getElementById("gateStatusFilter").value = "";
      document.getElementById("gateTerminalFilter").value = "";
      render();
    });
    window.AeroState.on("airportChange", loadGates);
    window.AeroState.on("refreshRequested", loadGates);
    loadGates();
  });
})();
