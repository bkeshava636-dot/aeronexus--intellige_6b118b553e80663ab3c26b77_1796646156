/* AeroNexus Operational Reporting Controller (M2 — Task 4.2.4) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let currentReport = null;

  function triggerDownload(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function exportRows(format) {
    if (!currentReport) return;
    const airport = window.AeroState.get().airport;
    const range = document.getElementById("reportRangeSelect").value;
    const rows = currentReport.audit_rows || [];

    // Try agreed backend export contract first; fall back clearly to client-side mock download
    const exportUrl = window.AERONEXUS_CONFIG.endpoints.reportsExport +
      "?format=" + encodeURIComponent(format) +
      "&airport=" + encodeURIComponent(airport) +
      "&range=" + encodeURIComponent(range);

    fetch(exportUrl, { method: "HEAD" }).then(function (res) {
      if (res.ok && res.headers.get("content-type") && res.headers.get("content-type").indexOf("text/html") === -1) {
        window.location.href = exportUrl;
        window.AeroUI.showToast("Export requested from backend (" + format.toUpperCase() + ").", "success");
        return;
      }
      throw new Error("Backend export not ready");
    }).catch(function () {
      const ts = new Date().toISOString().slice(0, 10);
      if (format === "json") {
        triggerDownload("aeronexus-mock-report-" + airport + "-" + ts + ".json", JSON.stringify(currentReport, null, 2), "application/json");
      } else {
        const header = ["timestamp_utc", "airport_code", "flight_id", "type", "severity", "pax_impact", "recovery_minutes", "status", "data_source"];
        const lines = [header.join(",")].concat(rows.map(function (r) {
          return header.map(function (h) { return '"' + String(r[h] == null ? "" : r[h]).replace(/"/g, '""') + '"'; }).join(",");
        }));
        triggerDownload("aeronexus-mock-report-" + airport + "-" + ts + ".csv", lines.join("\n"), "text/csv;charset=utf-8");
      }
      window.AeroUI.showToast("Downloaded " + format.toUpperCase() + " export.", "info");
    });
  }

  async function loadReports() {
    const airport = window.AeroState.get().airport;
    const range = document.getElementById("reportRangeSelect").value;
    document.getElementById("reportAirportLabel").textContent = airport;
    try {
      currentReport = await window.AeroAPI.getReports(airport, range);
      const src = currentReport.data_source || "mock";
      window.AeroUI.updateSourceBanner(
        "reports-source-banner",
        src,
        src === "live"
          ? "Live operational reporting data from backend."
          : "Operational report analytics (mock/seeded records).",
        currentReport.updated_at_utc
      );

      const k = currentReport.kpis || {};
      window.AeroUI.setKpi("rep-otp", (k.otp_pct ?? 0) + "%", "Target SLA: ≥ 82%");
      window.AeroUI.setKpi("rep-disruptions", k.total_disruptions ?? 0, "Window: " + range);
      window.AeroUI.setKpi("rep-recovery", (k.avg_recovery_minutes ?? 0) + " min", "Mean resolution duration");
      window.AeroUI.setKpi("rep-pax", k.passengers_reaccommodated ?? 0, "Protected & rebooked");

      window.AeroCharts.renderAirportPerfChart("reportAirportPerfChart", currentReport.airport_performance);
      window.AeroCharts.renderCausesChart("reportCauseChart", currentReport.disruption_causes);
      window.AeroCharts.renderRecoveryTrend("reportTrendChart", currentReport.recovery_trend);

      const tbody = document.getElementById("reportAuditBody");
      const rows = currentReport.audit_rows || [];
      if (!rows.length) {
        tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted py-4">No audit entries for selected airport.</td></tr>';
      } else {
        tbody.innerHTML = rows.map(function (r) {
          return (
            "<tr>" +
              '<td class="tabular-nums small">' + esc(window.AeroState.formatTimeIST(r.timestamp_utc, true)) + "</td>" +
              "<td>" + esc(r.airport_code) + "</td>" +
              '<td class="fw-bold">' + esc(r.flight_id) + "</td>" +
              "<td>" + esc(r.type) + "</td>" +
              "<td>" + window.AeroUI.severityBadge(r.severity) + "</td>" +
              '<td class="tabular-nums">' + esc(r.pax_impact) + "</td>" +
              '<td class="tabular-nums">' + esc(r.recovery_minutes) + " min</td>" +
              "<td>" + window.AeroUI.statusBadge(r.status) + "</td>" +
              "<td>" + window.AeroUI.sourceBadge(r.data_source || "mock") + "</td>" +
            "</tr>"
          );
        }).join("");
      }
    } catch (err) {
      window.AeroUI.updateSourceBanner("reports-source-banner", "unavailable", "Failed to load reports: " + err.message, null);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.getElementById("reportRangeSelect").addEventListener("change", loadReports);
    document.getElementById("exportCsvBtn").addEventListener("click", function () { exportRows("csv"); });
    document.getElementById("exportJsonBtn").addEventListener("click", function () { exportRows("json"); });
    window.AeroState.on("airportChange", loadReports);
    window.AeroState.on("refreshRequested", loadReports);
    loadReports();
  });
})();
