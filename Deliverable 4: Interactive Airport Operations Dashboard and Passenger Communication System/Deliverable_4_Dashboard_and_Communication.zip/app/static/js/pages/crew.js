/* AeroNexus Crew Roster Controller (M2 — Task 4.2.3) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let allItems = [];

  function renderTable() {
    const q = (document.getElementById("crewSearch").value || "").trim().toLowerCase();
    const role = document.getElementById("crewRoleFilter").value;
    const st = document.getElementById("crewStatusFilter").value;

    const filtered = allItems.filter(function (c) {
      if (role && c.role !== role) return false;
      if (st && c.status !== st) return false;
      if (q) {
        const hay = [c.crew_id, c.name, c.role, c.assigned_flight_id, c.qualification, c.base_airport].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    document.getElementById("crewResultCount").textContent = filtered.length + " crew member" + (filtered.length === 1 ? "" : "s");
    const tbody = document.getElementById("crewTableBody");
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="10" class="text-center text-muted py-4">No crew records match your filters.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered.map(function (c) {
      const pct = Math.min(100, Math.round((Number(c.duty_hours_used || 0) / Number(c.duty_limit_hours || 12)) * 100));
      const barCls = pct >= 85 ? "bg-danger" : pct >= 70 ? "bg-warning" : "bg-success";
      return (
        "<tr>" +
          '<td class="font-mono fw-bold">' + esc(c.crew_id) + "</td>" +
          "<td>" + esc(c.name) + "</td>" +
          '<td class="text-capitalize">' + esc(String(c.role || "").replace(/_/g, " ")) + "</td>" +
          "<td>" + esc(c.base_airport) + "</td>" +
          '<td class="fw-semibold">' + esc(c.assigned_flight_id || "Standby Pool") + "</td>" +
          "<td>" + window.AeroUI.statusBadge(c.status) + "</td>" +
          '<td style="min-width:140px;">' +
            '<div class="d-flex justify-content-between small tabular-nums mb-1"><span>' + esc(c.duty_hours_used) + "h</span><span class='text-muted'>/ " + esc(c.duty_limit_hours) + "h</span></div>" +
            '<div class="an-progress"><div class="an-progress-bar ' + barCls + '" style="width:' + pct + '%;"></div></div>' +
          "</td>" +
          "<td>" + window.AeroUI.severityBadge(c.fdtl_risk) + "</td>" +
          '<td class="small">' + esc(c.qualification) + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(c.data_source || "mock") + "</td>" +
        "</tr>"
      );
    }).join("");
  }

  async function loadCrew() {
    const airport = window.AeroState.get().airport;
    try {
      const res = await window.AeroAPI.getCrew(airport);
      allItems = res.items || [];
      window.AeroUI.updateSourceBanner("crew-source-banner", res.data_source || "mock", "Crew roster scope: " + airport + " (mock fixture).", res.updated_at_utc);
      window.AeroUI.setKpi("crew-total", allItems.length, "Active roster sample");
      window.AeroUI.setKpi("crew-onduty", allItems.filter(function (c) { return c.status === "on_duty"; }).length, "Currently assigned");
      window.AeroUI.setKpi("crew-standby", allItems.filter(function (c) { return c.status === "standby"; }).length, "Replacement eligible");
      window.AeroUI.setKpi("crew-fdtl", allItems.filter(function (c) { return c.fdtl_risk === "high"; }).length, "Near duty limit");
      renderTable();
    } catch (err) {
      window.AeroUI.updateSourceBanner("crew-source-banner", "unavailable", "Failed to load crew: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    ["crewSearch", "crewRoleFilter", "crewStatusFilter"].forEach(function (id) {
      document.getElementById(id).addEventListener(id === "crewSearch" ? "input" : "change", renderTable);
    });
    document.getElementById("crewClearFilters").addEventListener("click", function () {
      document.getElementById("crewSearch").value = "";
      document.getElementById("crewRoleFilter").value = "";
      document.getElementById("crewStatusFilter").value = "";
      renderTable();
    });
    window.AeroState.on("airportChange", loadCrew);
    window.AeroState.on("refreshRequested", loadCrew);
    loadCrew();
  });
})();
