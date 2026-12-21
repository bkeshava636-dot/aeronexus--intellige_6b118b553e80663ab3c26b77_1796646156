/* AeroNexus Command Centre Dashboard Controller (M2 — Tasks 4.1 & 4.2.1) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let cachedFlights = [];
  let mapFilter = "all";

  function renderRecoverySnapshot(pipeline) {
    const box = document.getElementById("dashRecoverySnapshot");
    if (!box) return;
    const plan = pipeline && pipeline.recovery_plan;
    if (!plan) {
      box.innerHTML = '<div class="an-empty-state py-3">No recovery plan supplied.</div>';
      return;
    }
    const isMock = Boolean(plan.is_mock);
    const gate = plan.gate_change
      ? esc(plan.gate_change.from) + " → " + esc(plan.gate_change.to)
      : "No gate change";
    const topActions = (plan.actions || []).slice(0, 3).map(function (a) {
      return (
        '<div class="d-flex align-items-start gap-2 py-2 border-bottom">' +
          '<span class="badge an-priority-' + esc(String(a.priority || "p3").toLowerCase()) + '">' + esc(a.priority) + "</span>" +
          '<div class="small min-w-0">' +
            '<div class="fw-semibold">' + esc(a.title) + "</div>" +
            '<div class="text-muted">' + esc(a.owner_team) + " · ETA " + esc(a.eta_minutes) + "m</div>" +
          "</div>" +
        "</div>"
      );
    }).join("");

    box.innerHTML =
      '<div class="d-flex flex-wrap align-items-center gap-2 mb-2">' +
        '<span class="fw-bold small">' + esc(plan.plan_id) + "</span>" +
        window.AeroUI.severityBadge(plan.severity) +
        (isMock ? '<span class="an-badge an-badge-warning">MOCK (Not Real AI)</span>' : "") +
      "</div>" +
      '<p class="small text-secondary mb-2">' + esc(plan.summary) + "</p>" +
      '<div class="row g-2 small mb-2">' +
        '<div class="col-6"><div class="p-2 rounded bg-light"><div class="text-muted">Gate Change</div><div class="fw-bold">' + gate + "</div></div></div>" +
        '<div class="col-6"><div class="p-2 rounded bg-light"><div class="text-muted">Est. Recovery</div><div class="fw-bold tabular-nums">' + esc(plan.estimated_recovery_minutes) + " min</div></div></div>" +
      "</div>" +
      '<div class="mb-2">' + topActions + "</div>" +
      '<div class="text-end"><a href="/recovery" class="small fw-semibold">Inspect All ' + (plan.actions || []).length + ' Actions →</a></div>';
  }

  function renderWatchlist(flights) {
    const tbody = document.getElementById("dashWatchlistBody");
    if (!tbody) return;
    const priority = flights
      .slice()
      .sort(function (a, b) {
        const score = { cancelled: 3, delayed: 2, boarding: 1 };
        return (score[b.status] || 0) - (score[a.status] || 0) || (b.delay_minutes || 0) - (a.delay_minutes || 0);
      })
      .slice(0, 6);

    if (!priority.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted py-4">No flights match selected airport.</td></tr>';
      return;
    }

    tbody.innerHTML = priority.map(function (f) {
      return (
        "<tr>" +
          '<td class="fw-bold">' + esc(f.flight_id) + '<div class="small text-muted fw-normal">' + esc(f.airline) + "</div></td>" +
          "<td>" + esc(f.origin) + " → " + esc(f.destination) + "</td>" +
          "<td>" + window.AeroUI.statusBadge(f.status) + "</td>" +
          '<td class="tabular-nums">' + (f.delay_minutes ? ("+" + esc(f.delay_minutes) + "m") : "—") + "</td>" +
          "<td>" + esc(f.gate || "—") + "</td>" +
          '<td class="tabular-nums">' + esc(f.passenger_count || 0) + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(f.data_source || "mock") + "</td>" +
        "</tr>"
      );
    }).join("");
  }

  async function refreshDashboard() {
    const airport = window.AeroState.get().airport;
    try {
      const results = await Promise.all([
        window.AeroAPI.getDashboard(airport),
        window.AeroAPI.getFlights(airport),
        window.AeroAPI.getPipeline(airport)
      ]);
      const dash = results[0];
      const flightsRes = results[1];
      const pipeline = results[2];

      cachedFlights = flightsRes.items || [];
      const k = dash.kpis || {};
      const ops = dash.operational_status || {};
      const src = dash.data_source || "mock";

      window.AeroUI.updateSourceBanner(
        "dashboard-source-banner",
        src,
        src === "live"
          ? "Connected to live Flask backend APIs. Airport scope: " + airport + "."
          : "Showing seeded demo operational records (live APIs active for weather, schedules & AI). Scope: " + airport + ".",
        dash.updated_at_utc
      );

      // Primary KPIs
      window.AeroUI.setKpi("kpi-flights", k.total_flights ?? 0,
        '<span class="text-success fw-semibold">' + esc(k.on_time_flights ?? 0) + ' on time</span> · ' +
        '<span class="text-warning fw-semibold">' + esc(k.delayed_flights ?? 0) + " delayed</span> · " +
        '<span class="text-danger fw-semibold">' + esc(k.cancelled_flights ?? 0) + " cancelled</span>");
      window.AeroUI.setKpi("kpi-disruptions", k.active_disruptions ?? 0,
        window.AeroUI.severityBadge(k.critical_disruptions ? "critical" : "low") +
        " <span>" + esc(k.critical_disruptions ?? 0) + " critical events</span>");
      window.AeroUI.setKpi("kpi-passengers", Number(k.passengers_impacted ?? 0).toLocaleString(),
        '<span class="text-danger fw-semibold">' + esc(k.at_risk_connections ?? 0) + "</span> at-risk connections");
      window.AeroUI.setKpi("kpi-recovery", (k.recovery_progress_pct ?? 0) + "%",
        '<div class="an-progress w-100 mt-1"><div class="an-progress-bar bg-success" style="width:' + Math.min(100, Number(k.recovery_progress_pct || 0)) + '%;"></div></div>');

      // Status Strip
      const ov = document.getElementById("opsOverallStatus");
      if (ov) {
        ov.textContent = String(ops.overall || "elevated").toUpperCase();
        ov.className = "an-badge " + (ops.overall === "normal" ? "an-badge-success" : ops.overall === "high" ? "an-badge-danger" : "an-badge-warning");
      }
      const weatherEl = document.getElementById("opsWeatherText");
      if (weatherEl) weatherEl.textContent = ops.weather || "—";
      const runwayEl = document.getElementById("opsRunwayText");
      if (runwayEl) runwayEl.textContent = "Runways: " + (ops.runway_status || "—");
      const gatesEl = document.getElementById("opsGatesText");
      if (gatesEl) gatesEl.textContent = "Gates: " + (k.gates_available ?? 0) + " / " + (k.gates_total ?? 0) + " free";
      const avgDelayEl = document.getElementById("opsAvgDelay");
      if (avgDelayEl) avgDelayEl.textContent = k.avg_delay_minutes ?? 0;

      // Map Source Pill
      const mapBadge = document.getElementById("mapSourceBadge");
      if (mapBadge) {
        mapBadge.className = "an-source-pill an-source-" + (flightsRes.data_source || "mock");
        mapBadge.textContent = (flightsRes.data_source || "mock").toUpperCase();
      }
      window.AeroMap.render("dashboardFlightMap", cachedFlights, airport, mapFilter);

      // Alerts, Charts, Pipeline Snapshot, Recovery Snapshot, Watchlist
      window.AeroUI.renderAlertsList(document.getElementById("dashboardAlertsList"), dash.alerts || []);
      if (dash.charts) {
        window.AeroCharts.renderHourlyPerformance("hourlyPerformanceChart", dash.charts.hourly_delays);
        window.AeroCharts.renderSeverityDoughnut("severityBreakdownChart", dash.charts.severity_breakdown);
      }

      const pipeTrack = document.getElementById("dashPipelineTrack");
      const pipeSt = document.getElementById("dashPipelineStatus");
      const pipeSrc = document.getElementById("dashPipelineSource");
      if (pipeSt) {
        pipeSt.textContent = String(pipeline.execution_status || "pending").toUpperCase();
        pipeSt.className = "an-badge " + (pipeline.execution_status === "completed" ? "an-badge-success" : pipeline.execution_status === "failed" ? "an-badge-danger" : "an-badge-info");
      }
      if (pipeSrc) {
        pipeSrc.textContent = (pipeline.data_sources && pipeline.data_sources.recovery_plan ? pipeline.data_sources.recovery_plan : "mock").toUpperCase();
      }
      window.AeroUI.renderPipelineTrack(pipeTrack, pipeline, null, function () {
        window.location.href = "/pipeline";
      });

      renderRecoverySnapshot(pipeline);
      renderWatchlist(cachedFlights);
    } catch (err) {
      window.AeroUI.updateSourceBanner("dashboard-source-banner", "unavailable", "Failed to load dashboard data: " + err.message, null);
      window.AeroUI.showToast("Dashboard refresh failed: " + err.message, "danger");
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-map-filter]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll("[data-map-filter]").forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        mapFilter = btn.dataset.mapFilter || "all";
        window.AeroMap.render("dashboardFlightMap", cachedFlights, window.AeroState.get().airport, mapFilter);
      });
    });

    window.AeroState.on("airportChange", refreshDashboard);
    window.AeroState.on("refreshRequested", refreshDashboard);
    refreshDashboard();
  });
})();
