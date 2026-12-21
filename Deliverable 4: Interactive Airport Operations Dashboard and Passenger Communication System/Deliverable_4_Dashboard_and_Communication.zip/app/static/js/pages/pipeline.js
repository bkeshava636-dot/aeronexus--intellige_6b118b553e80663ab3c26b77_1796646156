/* AeroNexus Six-Agent LangGraph Pipeline Visualiser (M2 — Task 4.1.4) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let baseState = null;
  let currentState = null;
  let selectedAgentKey = "flight_delay_agent";
  let replayTimers = [];

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function clearReplayTimers() {
    replayTimers.forEach(function (t) { window.clearTimeout(t); });
    replayTimers = [];
  }

  function buildScenario(scenario) {
    const st = clone(baseState);
    if (scenario === "fallback") {
      st.execution_status = "partial";
      st.recovery_plan.fallback_triggered = true;
      st.recovery_plan.model_used = "qwen/qwen3.8-27b (fallback)";
      st.agent_statuses.resolution_agent.summary = "Fallback triggered after primary timeout (mock)";
      st.errors = [{
        agent: "resolution_agent",
        code: "GROQ_PRIMARY_TIMEOUT",
        message: "Mock warning: primary Groq model timed out; fallback path engaged.",
        severity: "warning",
        recoverable: true,
        timestamp_utc: "2026-12-19T10:30:02Z"
      }];
    } else if (scenario === "failed") {
      st.execution_status = "failed";
      st.agent_statuses.resolution_agent.status = "failed";
      st.agent_statuses.resolution_agent.summary = "Both primary & fallback models unavailable";
      st.agent_statuses.resolution_agent.error_message = "LLM_PROVIDER_UNAVAILABLE (mock)";
      st.recovery_plan = null;
      st.errors = [{
        agent: "resolution_agent",
        code: "LLM_PROVIDER_UNAVAILABLE",
        message: "Mock failure: Resolution Agent could not reach Groq provider.",
        severity: "error",
        recoverable: false,
        timestamp_utc: "2026-12-19T10:30:02Z"
      }];
    } else if (scenario === "running") {
      st.execution_status = "running";
      st.agent_statuses.baggage_agent.status = "running";
      st.agent_statuses.baggage_agent.duration_ms = null;
      st.agent_statuses.baggage_agent.summary = "Evaluating transfer bag hold criteria…";
      st.agent_statuses.crew_agent.status = "pending";
      st.agent_statuses.crew_agent.duration_ms = null;
      st.agent_statuses.crew_agent.summary = "Awaiting baggage agent";
      st.agent_statuses.resolution_agent.status = "pending";
      st.agent_statuses.resolution_agent.duration_ms = null;
      st.agent_statuses.resolution_agent.summary = "Awaiting specialist findings";
    }
    return st;
  }

  function renderInspector(agentKey) {
    selectedAgentKey = agentKey;
    const def = window.AeroUI.AGENT_ORDER.find(function (a) { return a.key === agentKey; });
    if (!def || !currentState) return;
    const meta = (currentState.agent_statuses || {})[agentKey] || { status: "pending" };
    const finding = currentState[def.findingKey];

    document.getElementById("inspectorTitle").innerHTML = '<i class="bi ' + def.icon + '"></i> ' + esc(def.name);
    document.getElementById("inspectorModeBadge").textContent = def.mode;

    let bodyHtml =
      '<div class="d-flex flex-wrap align-items-center gap-2 mb-3">' +
        window.AeroUI.statusBadge(meta.status) +
        '<span class="small text-muted tabular-nums">Duration: <strong>' + esc(meta.duration_ms != null ? meta.duration_ms + " ms" : "—") + "</strong></span>" +
        '<span class="small text-muted">Started: ' + esc(window.AeroState.formatTimeIST(meta.started_at_utc, false)) + "</span>" +
      "</div>" +
      '<p class="small mb-3"><strong>Summary:</strong> ' + esc(meta.summary || "No output yet.") + "</p>";

    if (meta.error_message) {
      bodyHtml += '<div class="alert alert-danger py-2 small"><i class="bi bi-exclamation-triangle me-1"></i>' + esc(meta.error_message) + "</div>";
    }

    if (finding) {
      bodyHtml +=
        '<div class="small fw-semibold text-muted mb-1">Structured Output (<code>' + esc(def.findingKey) + "</code>)</div>" +
        '<pre class="an-json-viewer">' + esc(JSON.stringify(finding, null, 2)) + "</pre>";
    } else {
      bodyHtml += '<div class="an-empty-state py-3 small">No structured output recorded for this agent in the current state snapshot.</div>';
    }

    document.getElementById("inspectorBody").innerHTML = bodyHtml;
  }

  function renderAll() {
    if (!currentState) return;
    document.getElementById("pipelineRequestId").textContent = currentState.request_id || "—";
    const fl = currentState.flight || {};
    const dis = currentState.disruption || {};
    document.getElementById("pipelineFlightMeta").textContent =
      (fl.flight_id || "—") + " · " + (currentState.airport_code || "—") + " · " + (dis.disruption_type || "—").replace(/_/g, " ");

    const badge = document.getElementById("pipelineOverallBadge");
    badge.outerHTML = window.AeroUI.statusBadge(currentState.execution_status).replace("<span ", '<span id="pipelineOverallBadge" ');

    const totalMs = Object.values(currentState.agent_statuses || {}).reduce(function (acc, a) {
      return acc + (Number(a.duration_ms) || 0);
    }, 0);
    document.getElementById("pipelineTotalDuration").textContent = totalMs ? (totalMs + " ms") : "—";

    window.AeroUI.renderPipelineTrack(
      document.getElementById("pipelineMainTrack"),
      currentState,
      selectedAgentKey,
      function (key) {
        renderInspector(key);
        renderAll();
      }
    );

    renderInspector(selectedAgentKey);

    const errors = currentState.errors || [];
    document.getElementById("pipelineErrorCount").textContent = errors.length;
    document.getElementById("pipelineErrorCount").className = "an-badge " + (errors.length ? "an-badge-danger" : "an-badge-success");
    const errBox = document.getElementById("pipelineErrorsBody");
    if (!errors.length) {
      errBox.innerHTML = '<div class="an-empty-state py-4"><i class="bi bi-check-circle text-success"></i><div class="small">No execution errors recorded.</div></div>';
    } else {
      errBox.innerHTML = errors.map(function (e) {
        return (
          '<div class="p-3 border-bottom small">' +
            '<div class="d-flex justify-content-between mb-1"><strong>' + esc(e.code) + "</strong>" + window.AeroUI.severityBadge(e.severity === "error" ? "critical" : "medium") + "</div>" +
            '<div class="text-secondary">' + esc(e.message) + "</div>" +
            '<div class="text-muted mt-1" style="font-size:11px;">Agent: ' + esc(e.agent) + " · Recoverable: " + (e.recoverable ? "Yes" : "No") + "</div>" +
          "</div>"
        );
      }).join("");
    }

    document.getElementById("rawStateJson").textContent = JSON.stringify(currentState, null, 2);
  }

  function runMockReplay() {
    clearReplayTimers();
    const order = window.AeroUI.AGENT_ORDER;
    currentState = clone(baseState);
    currentState.execution_status = "running";
    order.forEach(function (a) {
      currentState.agent_statuses[a.key].status = "pending";
      currentState.agent_statuses[a.key].duration_ms = null;
      currentState.agent_statuses[a.key].summary = "Queued…";
    });
    renderAll();

    order.forEach(function (a, idx) {
      const startDelay = idx * 650;
      replayTimers.push(window.setTimeout(function () {
        selectedAgentKey = a.key;
        currentState.agent_statuses[a.key].status = "running";
        currentState.agent_statuses[a.key].summary = "Executing (mock replay)…";
        renderAll();
      }, startDelay));
      replayTimers.push(window.setTimeout(function () {
        currentState.agent_statuses[a.key] = clone(baseState.agent_statuses[a.key]);
        if (idx === order.length - 1) {
          currentState.execution_status = "completed";
          window.AeroUI.showToast("Mock sequential replay completed (6/6 agents).", "success");
        }
        renderAll();
      }, startDelay + 520));
    });
  }

  document.addEventListener("DOMContentLoaded", async function () {
    const scenarioSel = document.getElementById("pipelineScenarioSelect");
    const replayBtn = document.getElementById("replayPipelineBtn");
    const rawToggle = document.getElementById("toggleRawStateBtn");
    const rawWrap = document.getElementById("rawStateWrap");

    try {
      baseState = await window.AeroAPI.getPipeline(window.AeroState.get().airport);
      currentState = clone(baseState);
      const src = (baseState.data_sources && baseState.data_sources.recovery_plan) || "mock";
      window.AeroUI.updateSourceBanner(
        "pipeline-source-banner",
        src,
        "Visualising " + src.toUpperCase() + " AgentState payload from the six-agent LangGraph pipeline.",
        baseState.updated_at_utc
      );
      renderAll();
    } catch (err) {
      window.AeroUI.updateSourceBanner("pipeline-source-banner", "unavailable", "Failed to load pipeline state: " + err.message, null);
    }

    scenarioSel.addEventListener("change", function () {
      clearReplayTimers();
      currentState = buildScenario(scenarioSel.value);
      renderAll();
    });

    replayBtn.addEventListener("click", runMockReplay);
    rawToggle.addEventListener("click", function () { rawWrap.classList.toggle("d-none"); });
  });
})();
