/* AeroNexus Recovery Plan Display Controller (M2 — Task 4.1.5) */
(function () {
  "use strict";

  const esc = window.AeroState.escapeHtml;
  let stateData = null;
  let priorityFilter = "ALL";

  function renderSummary() {
    const box = document.getElementById("recoverySummaryCard");
    if (!stateData || !stateData.recovery_plan) return;
    const plan = stateData.recovery_plan;
    const fl = stateData.flight || {};
    const dis = stateData.disruption || {};
    const gateText = plan.gate_change ? (esc(plan.gate_change.from) + " → " + esc(plan.gate_change.to)) : "Unchanged";

    box.innerHTML =
      '<div class="an-card-body">' +
        '<div class="d-flex flex-wrap justify-content-between align-items-start gap-3 mb-3">' +
          '<div>' +
            '<div class="d-flex flex-wrap align-items-center gap-2 mb-1">' +
              '<h2 class="h5 fw-bold mb-0">' + esc(fl.flight_id || "—") + " · " + esc(fl.origin || "") + " → " + esc(fl.destination || "") + "</h2>" +
              window.AeroUI.severityBadge(plan.severity) +
              window.AeroUI.statusBadge(plan.approval_status) +
              (plan.is_mock ? '<span class="an-badge an-badge-warning">MOCK — NOT REAL AI OUTPUT</span>' : "") +
              (dis.is_simulation ? '<span class="an-badge an-badge-sim">SIMULATED SCENARIO</span>' : "") +
            "</div>" +
            '<div class="small text-muted">' +
              "Plan ID: <code class='me-2'>" + esc(plan.plan_id) + "</code>" +
              "Generated: " + esc(window.AeroState.formatTimeIST(plan.generated_at_utc, true)) +
              " · Model: <strong>" + esc(plan.model_used || "mock-no-llm") + "</strong>" +
            "</div>" +
          "</div>" +
          '<div class="text-md-end">' +
            '<div class="small text-muted">Est. Recovery Window</div>' +
            '<div class="h4 fw-bold text-primary mb-0 tabular-nums">' + esc(plan.estimated_recovery_minutes) + " min</div>" +
          "</div>" +
        "</div>" +
        '<div class="p-3 rounded bg-light border-start border-4 border-primary mb-3">' +
          '<div class="small fw-bold text-uppercase text-muted mb-1">Disruption &amp; Recovery Summary</div>' +
          '<div class="small">' + esc(plan.summary) + "</div>" +
        "</div>" +
        '<div class="row g-2 small">' +
          '<div class="col-md-4"><span class="text-muted">Disruption Reason:</span> <strong>' + esc(dis.reason || "—") + "</strong></div>" +
          '<div class="col-md-4"><span class="text-muted">Delay:</span> <strong>+' + esc(dis.delay_minutes || 0) + " min</strong></div>" +
          '<div class="col-md-4"><span class="text-muted">Gate Reassignment:</span> <strong>' + gateText + "</strong></div>" +
        "</div>" +
      "</div>";
  }

  function renderImpacts() {
    const grid = document.getElementById("recoveryImpactGrid");
    if (!stateData || !stateData.recovery_plan) return;
    const plan = stateData.recovery_plan;
    const cards = [
      { title: "Passenger Impact", icon: "bi-people", color: "#d97706", bg: "#fffbeb", text: plan.passenger_impact_summary },
      { title: "Gate Change", icon: "bi-door-open", color: "#1d4ed8", bg: "#eff6ff", text: plan.gate_change ? ("Move from Gate " + plan.gate_change.from + " to Gate " + plan.gate_change.to + " to clear turnaround overlap.") : "No gate reassignment required." },
      { title: "Crew Impact", icon: "bi-person-badge", color: "#dc2626", bg: "#fef2f2", text: plan.crew_impact_summary },
      { title: "Baggage Impact", icon: "bi-luggage", color: "#6d28d9", bg: "#f5f3ff", text: plan.baggage_impact_summary }
    ];
    grid.innerHTML = cards.map(function (c) {
      return (
        '<div class="col-md-6 col-xl-3">' +
          '<div class="an-kpi-card">' +
            '<div class="an-kpi-top mb-2">' +
              '<span class="an-kpi-label">' + esc(c.title) + "</span>" +
              '<span class="an-kpi-icon" style="background:' + c.bg + "; color:" + c.color + ';"><i class="bi ' + c.icon + '"></i></span>' +
            "</div>" +
            '<div class="small text-secondary">' + esc(c.text || "—") + "</div>" +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  function renderActions() {
    const body = document.getElementById("recoveryActionsBody");
    if (!stateData || !stateData.recovery_plan) return;
    const actions = (stateData.recovery_plan.actions || []).filter(function (a) {
      return priorityFilter === "ALL" || a.priority === priorityFilter;
    });
    if (!actions.length) {
      body.innerHTML = '<div class="an-empty-state py-4">No actions match this priority filter.</div>';
      return;
    }
    body.innerHTML = actions.map(function (a) {
      return (
        '<div class="p-3 border-bottom">' +
          '<div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-1">' +
            '<div class="d-flex align-items-center gap-2">' +
              '<span class="badge an-priority-' + esc(String(a.priority || "p3").toLowerCase()) + '">' + esc(a.priority) + "</span>" +
              '<span class="fw-bold small">' + esc(a.title) + "</span>" +
              '<span class="an-badge an-badge-neutral text-capitalize">' + esc(a.category) + "</span>" +
            "</div>" +
            window.AeroUI.statusBadge(a.status) +
          "</div>" +
          '<p class="small text-secondary mb-2">' + esc(a.description) + "</p>" +
          '<div class="d-flex flex-wrap gap-3 text-muted" style="font-size:11.5px;">' +
            "<span><i class='bi bi-people me-1'></i>Owner: <strong>" + esc(a.owner_team) + "</strong></span>" +
            "<span><i class='bi bi-bullseye me-1'></i>Target: <strong>" + esc(a.target_resource || "—") + "</strong></span>" +
            "<span><i class='bi bi-clock me-1'></i>ETA: <strong>" + esc(a.eta_minutes != null ? a.eta_minutes + " min" : "—") + "</strong></span>" +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  function renderNotifications() {
    const body = document.getElementById("recoveryNotificationsBody");
    const list = (stateData && stateData.notifications) || [];
    if (!list.length) {
      body.innerHTML = '<div class="an-empty-state py-4 small">No notifications generated.</div>';
      return;
    }
    body.innerHTML = list.map(function (n) {
      return (
        '<div class="p-3 border-bottom small">' +
          '<div class="d-flex justify-content-between align-items-center mb-1">' +
            '<span class="fw-semibold text-uppercase">' + esc(n.channel) + " · " + esc(n.template_type.replace(/_/g, " ")) + "</span>" +
            window.AeroUI.statusBadge(n.status) +
          "</div>" +
          '<div class="text-muted">Recipient: <span class="font-mono">' + esc(n.recipient_masked) + "</span></div>" +
          (n.rebooking_url ? '<div class="text-muted mt-1" style="font-size:11px;">Link: <code>' + esc(n.rebooking_url) + "</code></div>" : "") +
        "</div>"
      );
    }).join("");
  }

  document.addEventListener("DOMContentLoaded", async function () {
    try {
      stateData = await window.AeroAPI.getRecovery(window.AeroState.get().airport);
      const isMock = stateData.recovery_plan && stateData.recovery_plan.is_mock;
      window.AeroUI.updateSourceBanner(
        "recovery-source-banner",
        isMock ? "mock" : (stateData.data_sources && stateData.data_sources.recovery_plan) || "mock",
        isMock ? "Seeded/mock recovery plan — live Groq recovery runs via /api/v1/pipeline/run." : "Live recovery plan supplied by backend.",
        stateData.updated_at_utc
      );
      renderSummary();
      renderImpacts();
      renderActions();
      renderNotifications();
    } catch (err) {
      window.AeroUI.updateSourceBanner("recovery-source-banner", "unavailable", "Unable to load recovery plan: " + err.message, null);
    }

    document.querySelectorAll("[data-priority-filter]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll("[data-priority-filter]").forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        priorityFilter = btn.dataset.priorityFilter || "ALL";
        renderActions();
      });
    });

    document.getElementById("approvePlanBtn").addEventListener("click", function () {
      if (!stateData || !stateData.recovery_plan) return;
      stateData.recovery_plan.approval_status = "approved";
      renderSummary();
      document.getElementById("planReviewNote").textContent = "Preview status: marked reviewed locally (not persisted to backend).";
      window.AeroUI.showToast("Preview approval state updated.", "info");
    });

    document.getElementById("rejectPlanBtn").addEventListener("click", function () {
      if (!stateData || !stateData.recovery_plan) return;
      stateData.recovery_plan.approval_status = "rejected";
      renderSummary();
      document.getElementById("planReviewNote").textContent = "Preview status: flagged for revision locally (not persisted).";
      window.AeroUI.showToast("Preview flagged for revision (local only).", "warning");
    });
  });
})();
