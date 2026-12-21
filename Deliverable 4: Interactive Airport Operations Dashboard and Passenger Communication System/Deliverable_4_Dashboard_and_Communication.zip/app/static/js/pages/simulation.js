/* AeroNexus Disruption Simulation Controller (M2 — Task 4.2.2) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  const sessionHistory = [];
  let allFlights = [];

  function populateFlightOptions(airport, preselectFlight) {
    const sel = document.getElementById("simFlight");
    if (!sel) return;
    const list = allFlights.filter(function (f) { return f.airport_code === airport; });
    if (!list.length) {
      sel.innerHTML = '<option value="">No flights available</option>';
      return;
    }
    sel.innerHTML = list.map(function (f) {
      return '<option value="' + esc(f.flight_id) + '">' + esc(f.flight_id) + " — " + esc(f.airline) + " (" + esc(f.origin) + "→" + esc(f.destination) + ")</option>";
    }).join("");
    if (preselectFlight && list.some(function (f) { return f.flight_id === preselectFlight; })) {
      sel.value = preselectFlight;
    }
  }

  function renderHistory() {
    const tbody = document.getElementById("simHistoryBody");
    if (!tbody) return;
    if (!sessionHistory.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-3">No simulations run in this session.</td></tr>';
      return;
    }
    tbody.innerHTML = sessionHistory.map(function (h) {
      return (
        "<tr>" +
          '<td class="font-mono small fw-semibold">' + esc(h.simulation_id) + "</td>" +
          "<td>" + esc(h.flight_id) + " (" + esc(h.airport_code) + ")</td>" +
          "<td>" + esc(String(h.disruption_type || "").replace(/_/g, " ")) + "</td>" +
          "<td>" + window.AeroUI.severityBadge(h.classified_severity) + "</td>" +
          "<td>" + window.AeroUI.sourceBadge(h.data_source || "simulated") + "</td>" +
          '<td class="tabular-nums small">' + esc(window.AeroState.formatTimeIST(h.created_at_utc, false)) + "</td>" +
        "</tr>"
      );
    }).join("");
  }

  function renderResult(res) {
    const body = document.getElementById("simResultBody");
    const badge = document.getElementById("simResultBadge");
    if (badge) {
      badge.textContent = "SIMULATED";
      badge.className = "an-badge an-badge-sim";
    }
    const imp = res.impact_summary || {};
    body.innerHTML =
      '<div class="alert alert-info py-2 small mb-3">' +
        '<i class="bi bi-shield-lock me-1"></i>' +
        '<strong>Non-destructive simulation:</strong> <code>persisted_to_live_db: false</code>. ' +
        esc(res._adapterNote || "Executed via AeroNexus simulation engine.") +
      "</div>" +
      '<div class="d-flex flex-wrap align-items-center justify-content-between gap-2 pb-3 mb-3 border-bottom">' +
        '<div>' +
          '<div class="small text-muted">Simulation ID</div>' +
          '<div class="fw-bold font-mono">' + esc(res.simulation_id) + "</div>" +
        "</div>" +
        '<div class="d-flex align-items-center gap-2">' +
          window.AeroUI.severityBadge(res.classified_severity) +
          window.AeroUI.sourceBadge(res.data_source || "simulated") +
        "</div>" +
      "</div>" +
      '<div class="row g-2 mb-3">' +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">Flight</div><div class="fw-bold">' + esc(res.flight_id) + " (" + esc(res.airport_code) + ")</div></div></div>" +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">Passengers Affected</div><div class="fw-bold fs-5 tabular-nums">' + esc(imp.affected_passengers ?? 0) + "</div></div></div>" +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">At-Risk Connections</div><div class="fw-bold fs-5 text-danger tabular-nums">' + esc(imp.at_risk_connections ?? 0) + "</div></div></div>" +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">Bags at Risk</div><div class="fw-bold fs-5 text-warning tabular-nums">' + esc(imp.bags_at_risk ?? 0) + "</div></div></div>" +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">Gate Conflict</div><div class="fw-bold">' + (imp.gate_conflict ? '<span class="text-danger">Yes</span>' : '<span class="text-success">No</span>') + "</div></div></div>" +
        '<div class="col-6 col-md-4"><div class="p-3 rounded bg-light"><div class="small text-muted">Crew FDTL Risk</div><div class="fw-bold">' + (imp.crew_fdtl_risk ? '<span class="text-danger">Yes</span>' : '<span class="text-success">No</span>') + "</div></div></div>" +
      "</div>" +
      '<div class="small mb-3">' +
        '<div><strong>Rule Triggered:</strong> <code>' + esc(res.rule_triggered || "—") + "</code></div>" +
        '<div><strong>Knock-on Flights:</strong> ' + esc((imp.knock_on_flights || []).join(", ") || "None flagged") + "</div>" +
      "</div>" +
      '<div class="d-flex flex-wrap gap-2">' +
        (res.pipeline_request_id ? '<a href="/pipeline" class="btn btn-sm btn-primary"><i class="bi bi-diagram-3 me-1"></i>View 6-Agent Pipeline</a>' : "") +
        '<a href="/recovery" class="btn btn-sm btn-outline-primary"><i class="bi bi-shield-check me-1"></i>Open Recovery Plan</a>' +
      "</div>";
  }

  function setAlert(type, message) {
    const box = document.getElementById("simAlertContainer");
    if (!box) return;
    if (!message) { box.innerHTML = ""; return; }
    box.innerHTML =
      '<div class="alert alert-' + esc(type) + ' alert-dismissible fade show small" role="alert">' +
        esc(message) +
        '<button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>' +
      "</div>";
  }

  function setLoading(loading) {
    const btn = document.getElementById("simSubmitBtn");
    const spinner = document.getElementById("simSpinner");
    if (btn) btn.disabled = loading;
    if (spinner) spinner.classList.toggle("d-none", !loading);
  }

  document.addEventListener("DOMContentLoaded", async function () {
    const params = new URLSearchParams(window.location.search);
    const paramAirport = (params.get("airport") || "").toUpperCase();
    const paramFlight = (params.get("flight") || "").toUpperCase();

    const airportSel = document.getElementById("simAirport");
    const typeSel = document.getElementById("simType");
    const rangeEl = document.getElementById("simDelayRange");
    const numEl = document.getElementById("simDelayMinutes");
    const dispEl = document.getElementById("simDelayDisplay");
    const delayGroup = document.getElementById("delayMinutesGroup");
    const form = document.getElementById("simulationForm");

    if (["HYD", "BOM", "VTZ"].includes(paramAirport)) {
      airportSel.value = paramAirport;
    } else if (["HYD", "BOM", "VTZ"].includes(window.AeroState.get().airport)) {
      airportSel.value = window.AeroState.get().airport;
    }

    try {
      const res = await window.AeroAPI.getFlights("ALL");
      allFlights = res.items || [];
      window.AeroUI.updateSourceBanner("sim-source-banner", "simulated", "Isolated what-if simulation mode — live operational records are never overwritten.", res.updated_at_utc);
      populateFlightOptions(airportSel.value, paramFlight);
    } catch (err) {
      setAlert("danger", "Unable to load flight list for simulation: " + err.message);
    }

    airportSel.addEventListener("change", function () { populateFlightOptions(airportSel.value); });

    function syncDelay(val) {
      const n = Math.max(0, Math.min(720, Number(val) || 0));
      rangeEl.value = Math.max(15, Math.min(360, n));
      numEl.value = n;
      dispEl.textContent = n + " min";
    }
    rangeEl.addEventListener("input", function () { syncDelay(rangeEl.value); });
    numEl.addEventListener("input", function () { syncDelay(numEl.value); });

    typeSel.addEventListener("change", function () {
      const isCancel = typeSel.value === "cancellation";
      delayGroup.style.opacity = isCancel ? "0.5" : "1";
      numEl.disabled = isCancel;
      rangeEl.disabled = isCancel;
      if (isCancel) syncDelay(0);
      else if (Number(numEl.value) < 15) syncDelay(60);
    });

    document.getElementById("simResetBtn").addEventListener("click", function () {
      form.reset();
      form.classList.remove("was-validated");
      numEl.disabled = false;
      rangeEl.disabled = false;
      delayGroup.style.opacity = "1";
      syncDelay(60);
      setAlert("", "");
      document.getElementById("simResultBadge").textContent = "Idle";
      document.getElementById("simResultBadge").className = "an-badge an-badge-neutral";
      document.getElementById("simResultBody").innerHTML = '<div class="an-empty-state py-5"><i class="bi bi-lightning-charge"></i><div>Form reset. Configure a scenario to run again.</div></div>';
    });

    form.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      setAlert("", "");
      const isCancel = typeSel.value === "cancellation";
      const delayVal = isCancel ? 0 : Number(numEl.value);
      numEl.setCustomValidity(!isCancel && (delayVal < 15 || delayVal > 720) ? "Invalid delay" : "");

      if (!form.checkValidity()) {
        form.classList.add("was-validated");
        setAlert("warning", "Please fix the highlighted simulation fields before running.");
        return;
      }

      const payload = {
        airport_code: airportSel.value,
        flight_id: document.getElementById("simFlight").value,
        disruption_type: typeSel.value,
        delay_minutes: delayVal,
        severity_override: document.getElementById("simSeverity").value || null,
        reason: document.getElementById("simReason").value.trim(),
        include_agent_pipeline: document.getElementById("simIncludePipeline").checked,
        is_simulation: true
      };

      const forceError = document.getElementById("simForceError").checked;
      setLoading(true);
      try {
        const result = await window.AeroAPI.runSimulation(payload, { forceError: forceError });
        renderResult(result);
        sessionHistory.unshift(result);
        renderHistory();
        setAlert("success", "Simulation " + result.simulation_id + " completed (non-destructive preview).");
        window.AeroUI.showToast("Simulation completed (" + result.classified_severity.toUpperCase() + ")", "success");
      } catch (err) {
        setAlert("danger", "Simulation failed: " + err.message);
        document.getElementById("simResultBadge").textContent = "Error";
        document.getElementById("simResultBadge").className = "an-badge an-badge-danger";
        document.getElementById("simResultBody").innerHTML =
          '<div class="an-empty-state py-4 text-danger">' +
            '<i class="bi bi-x-octagon-fill text-danger"></i>' +
            '<div class="fw-bold mb-1">Simulation Request Failed</div>' +
            '<div class="small">' + esc(err.message) + "</div>" +
          "</div>";
      } finally {
        setLoading(false);
      }
    });
  });
})();
