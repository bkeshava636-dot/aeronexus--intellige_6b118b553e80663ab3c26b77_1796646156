/* AeroNexus Reusable UI Renderers & Helpers (M2) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;

  function statusBadge(status) {
    const s = String(status || "unknown").toLowerCase();
    const map = {
      on_time: ["an-badge-success", "On Time"],
      departed: ["an-badge-success", "Departed"],
      landed: ["an-badge-success", "Landed"],
      completed: ["an-badge-success", "Completed"],
      available: ["an-badge-success", "Available"],
      loaded: ["an-badge-success", "Loaded"],
      sorted: ["an-badge-success", "Sorted"],
      on_duty: ["an-badge-success", "On Duty"],
      rebooked: ["an-badge-success", "Rebooked"],
      approved: ["an-badge-success", "Approved"],
      normal: ["an-badge-success", "Normal"],
      boarding: ["an-badge-info", "Boarding"],
      scheduled: ["an-badge-info", "Scheduled"],
      running: ["an-badge-info", "Running"],
      occupied: ["an-badge-info", "Occupied"],
      checked_in: ["an-badge-info", "Checked In"],
      confirmed: ["an-badge-info", "Confirmed"],
      standby: ["an-badge-info", "Standby"],
      in_progress: ["an-badge-info", "In Progress"],
      delayed: ["an-badge-warning", "Delayed"],
      elevated: ["an-badge-warning", "Elevated"],
      rerouted: ["an-badge-warning", "Rerouted"],
      hold: ["an-badge-warning", "Hold"],
      maintenance: ["an-badge-warning", "Maintenance"],
      rebooking_required: ["an-badge-warning", "Rebooking Req."],
      proposed: ["an-badge-warning", "Proposed"],
      pending_review: ["an-badge-warning", "Pending Review"],
      partial: ["an-badge-warning", "Partial"],
      cancelled: ["an-badge-danger", "Cancelled"],
      failed: ["an-badge-danger", "Failed"],
      conflict: ["an-badge-danger", "Conflict"],
      at_risk: ["an-badge-danger", "At Risk"],
      rest_required: ["an-badge-danger", "Rest Required"],
      rejected: ["an-badge-danger", "Rejected"],
      simulated: ["an-badge-sim", "Simulated"],
      pending: ["an-badge-neutral", "Pending"],
      skipped: ["an-badge-neutral", "Skipped"],
      not_configured: ["an-badge-neutral", "Not Configured"]
    };
    const entry = map[s] || ["an-badge-neutral", s.replace(/_/g, " ")];
    return '<span class="an-badge ' + entry[0] + '">' + esc(entry[1]) + "</span>";
  }

  function severityBadge(severity) {
    const s = String(severity || "none").toLowerCase();
    const cls = {
      critical: "an-badge-danger",
      high: "an-badge-warning",
      medium: "an-badge-info",
      low: "an-badge-success",
      none: "an-badge-neutral"
    }[s] || "an-badge-neutral";
    return '<span class="an-badge ' + cls + '">' + esc(s.toUpperCase()) + "</span>";
  }

  function sourceBadge(source) {
    const s = String(source || "mock").toLowerCase();
    const cls = {
      live: "an-source-live",
      mock: "an-source-mock",
      simulated: "an-source-simulated",
      cached: "an-source-cached",
      unavailable: "an-source-unavailable"
    }[s] || "an-source-mock";
    return '<span class="an-source-pill ' + cls + '"><span class="dot"></span>' + esc(s.toUpperCase()) + "</span>";
  }

  function updateSourceBanner(bannerId, source, text, updatedUtc) {
    const el = document.getElementById(bannerId);
    if (!el) return;
    const s = String(source || "mock").toLowerCase();
    el.className = "an-source-banner is-" + s;
    const textEl = document.getElementById(bannerId + "-text");
    const badgeEl = document.getElementById(bannerId + "-badge");
    const updEl = document.getElementById(bannerId + "-updated");
    if (textEl && text) textEl.textContent = text;
    if (badgeEl) {
      badgeEl.textContent = s.toUpperCase();
      badgeEl.className = "an-badge " + (
        s === "live" ? "an-badge-success" :
        s === "simulated" ? "an-badge-sim" :
        s === "unavailable" ? "an-badge-danger" : "an-badge-warning"
      );
    }
    if (updEl) updEl.textContent = updatedUtc ? ("Updated " + window.AeroState.formatTimeIST(updatedUtc, true)) : "";
  }

  function setKpi(idPrefix, value, metaHtml) {
    const valEl = document.getElementById(idPrefix + "-value");
    const metaEl = document.getElementById(idPrefix + "-meta");
    if (valEl) valEl.textContent = value;
    if (metaEl && metaHtml !== undefined) metaEl.innerHTML = metaHtml;
  }

  function renderAlertsList(container, alerts) {
    if (!container) return;
    if (!alerts || !alerts.length) {
      container.innerHTML = '<div class="an-empty-state py-4"><i class="bi bi-check-circle text-success"></i><div>No active disruption alerts for this selection.</div></div>';
      return;
    }
    container.innerHTML = alerts.map(function (a) {
      const sev = esc(a.severity || "low");
      return (
        '<div class="an-alert-item">' +
          '<div class="an-alert-bar ' + sev + '"></div>' +
          '<div class="flex-grow-1 min-w-0">' +
            '<div class="d-flex align-items-center justify-content-between gap-2 mb-1">' +
              '<span class="fw-bold small">' + esc(a.flight_id) + " · " + esc(a.airport_code) + "</span>" +
              severityBadge(a.severity) +
            "</div>" +
            '<div class="small text-secondary mb-1">' + esc(a.message) + "</div>" +
            '<div class="d-flex align-items-center justify-content-between text-muted" style="font-size:11px;">' +
              "<span>" + esc(window.AeroState.formatTimeIST(a.timestamp_utc, true)) + "</span>" +
              "<span>" + esc((a.data_source || "mock").toUpperCase()) + "</span>" +
            "</div>" +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  const AGENT_ORDER = [
    { key: "flight_delay_agent", step: 1, name: "Flight Delay Agent", mode: "Deterministic Python", findingKey: "flight_delay_findings", icon: "bi-clock-history" },
    { key: "passenger_agent", step: 2, name: "Passenger Agent", mode: "Deterministic Python", findingKey: "passenger_findings", icon: "bi-people" },
    { key: "gate_agent", step: 3, name: "Gate Agent", mode: "Deterministic Python", findingKey: "gate_findings", icon: "bi-door-open" },
    { key: "baggage_agent", step: 4, name: "Baggage Agent", mode: "Deterministic Python", findingKey: "baggage_findings", icon: "bi-luggage" },
    { key: "crew_agent", step: 5, name: "Crew Agent", mode: "Deterministic Python", findingKey: "crew_findings", icon: "bi-person-badge" },
    { key: "resolution_agent", step: 6, name: "Resolution Agent", mode: "Groq LLM (Primary/Fallback)", findingKey: "recovery_plan", icon: "bi-stars" }
  ];

  function renderPipelineTrack(container, pipelineState, selectedKey, onSelect) {
    if (!container) return;
    const statuses = (pipelineState && pipelineState.agent_statuses) || {};
    const html = AGENT_ORDER.map(function (agent, idx) {
      const meta = statuses[agent.key] || { status: "pending", duration_ms: null, summary: "Awaiting execution" };
      const st = String(meta.status || "pending").toLowerCase();
      const arrow = idx < AGENT_ORDER.length - 1
        ? '<div class="an-agent-arrow" aria-hidden="true"><i class="bi bi-chevron-right"></i></div>'
        : "";
      const dur = meta.duration_ms != null ? (meta.duration_ms + " ms") : "—";
      const selCls = selectedKey === agent.key ? " is-selected" : "";
      return (
        '<div class="an-agent-node status-' + esc(st) + selCls + '" data-agent-key="' + esc(agent.key) + '" role="button" tabindex="0">' +
          '<div class="d-flex justify-content-between align-items-center">' +
            '<span class="an-agent-step">Agent ' + agent.step + "</span>" +
            '<i class="bi ' + agent.icon + ' text-primary"></i>' +
          "</div>" +
          '<div class="an-agent-name">' + esc(agent.name) + "</div>" +
          '<div class="an-agent-mode">' + esc(agent.mode) + "</div>" +
          '<div class="small text-secondary" style="line-height:1.35;">' + esc(meta.summary || "—") + "</div>" +
          '<div class="an-agent-meta">' +
            statusBadge(st) +
            '<span class="tabular-nums">' + esc(dur) + "</span>" +
          "</div>" +
        "</div>" +
        arrow
      );
    }).join("");
    container.innerHTML = html;

    if (typeof onSelect === "function") {
      container.querySelectorAll(".an-agent-node").forEach(function (node) {
        node.addEventListener("click", function () { onSelect(node.dataset.agentKey); });
        node.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            onSelect(node.dataset.agentKey);
          }
        });
      });
    }
  }

  function showToast(message, variant) {
    const container = document.getElementById("toastContainer");
    if (!container) return;
    const tone = variant || "info";
    const bg = { success: "#065f46", danger: "#991b1b", warning: "#92400e", info: "#0b1b34" }[tone] || "#0b1b34";
    const toast = document.createElement("div");
    toast.className = "rounded shadow-lg text-white px-3 py-2 small d-flex align-items-center gap-2";
    toast.style.background = bg;
    toast.innerHTML = '<i class="bi bi-info-circle"></i><span>' + esc(message) + "</span>";
    container.appendChild(toast);
    window.setTimeout(function () { toast.remove(); }, 3800);
  }

  function openDetailModal(title, bodyHtml, footerHtml) {
    const modalEl = document.getElementById("detailModal");
    if (!modalEl) return;
    document.getElementById("detailModalTitle").textContent = title;
    document.getElementById("detailModalBody").innerHTML = bodyHtml;
    const footer = document.getElementById("detailModalFooter");
    if (footer && footerHtml) {
      footer.innerHTML = footerHtml;
    } else if (footer) {
      footer.innerHTML = '<button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Close</button>';
    }
    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
  }

  window.AeroUI = {
    AGENT_ORDER: AGENT_ORDER,
    statusBadge: statusBadge,
    severityBadge: severityBadge,
    sourceBadge: sourceBadge,
    updateSourceBanner: updateSourceBanner,
    setKpi: setKpi,
    renderAlertsList: renderAlertsList,
    renderPipelineTrack: renderPipelineTrack,
    showToast: showToast,
    openDetailModal: openDetailModal
  };
})();
