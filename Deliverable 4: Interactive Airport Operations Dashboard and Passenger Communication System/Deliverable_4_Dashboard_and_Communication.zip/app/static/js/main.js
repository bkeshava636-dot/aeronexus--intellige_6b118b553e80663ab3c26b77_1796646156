/* AeroNexus Global Shell Initialisation (M2) */
(function () {
  "use strict";

  let refreshTimer = null;

  function updateClocks() {
    const now = new Date();
    const istEl = document.getElementById("clockIST");
    const utcEl = document.getElementById("clockUTC");
    if (istEl) {
      istEl.textContent = new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
      }).format(now);
    }
    if (utcEl) {
      utcEl.textContent = now.toISOString().slice(11, 19);
    }
  }

  function syncSourcePill(source) {
    const s = String(source || "mock").toLowerCase();
    const pill = document.getElementById("globalSourcePill");
    const label = document.getElementById("globalSourceLabel");
    const sidebarBadge = document.getElementById("sidebarModeBadge");
    if (pill) pill.className = "an-source-pill an-source-" + s;
    if (label) label.textContent = s.toUpperCase();
    if (sidebarBadge) {
      sidebarBadge.textContent = s.toUpperCase();
      sidebarBadge.className = "an-badge " + (
        s === "live" ? "an-badge-success" :
        s === "simulated" ? "an-badge-sim" :
        s === "unavailable" ? "an-badge-danger" : "an-badge-warning"
      );
    }
  }

  async function loadShellAlerts() {
    const airport = window.AeroState.get().airport;
    try {
      const data = await window.AeroAPI.getDashboard(airport);
      const alerts = data.alerts || [];
      const notifCount = document.getElementById("notifCount");
      const navDelayed = document.getElementById("navDelayedCount");
      if (notifCount) notifCount.textContent = alerts.length;
      if (navDelayed && data.kpis) {
        const count = (data.kpis.delayed_flights || 0) + (data.kpis.cancelled_flights || 0);
        navDelayed.textContent = count;
        navDelayed.hidden = count === 0;
      }
      window.AeroUI.renderAlertsList(document.getElementById("notifList"), alerts);
    } catch (_) {
      // Non-fatal in shell header
    }
  }

  function triggerRefresh() {
    const icon = document.getElementById("manualRefreshIcon");
    if (icon) icon.classList.add("an-spin");
    loadShellAlerts();
    window.AeroState.emit("refreshRequested", window.AeroState.get().airport);
    window.setTimeout(function () { if (icon) icon.classList.remove("an-spin"); }, 700);
  }

  function configureAutoRefresh(enabled) {
    window.AeroState.get().autoRefresh = enabled;
    const btn = document.getElementById("autoRefreshBtn");
    if (btn) btn.classList.toggle("is-active", enabled);
    if (refreshTimer) window.clearInterval(refreshTimer);
    if (enabled) {
      refreshTimer = window.setInterval(triggerRefresh, window.AERONEXUS_CONFIG.autoRefreshMs);
    }
  }

  function bindShellEvents() {
    // Mobile sidebar drawer
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    const menuBtn = document.getElementById("mobileMenuBtn");
    function closeDrawer() {
      if (sidebar) sidebar.classList.remove("is-open");
      if (backdrop) backdrop.classList.remove("is-open");
    }
    if (menuBtn) {
      menuBtn.addEventListener("click", function () {
        if (sidebar) sidebar.classList.toggle("is-open");
        if (backdrop) backdrop.classList.toggle("is-open");
      });
    }
    if (backdrop) backdrop.addEventListener("click", closeDrawer);

    // Global Airport Selector
    const select = document.getElementById("globalAirportSelect");
    if (select) {
      select.value = window.AeroState.get().airport;
      select.addEventListener("change", function () {
        window.AeroState.setAirport(select.value);
        loadShellAlerts();
        window.AeroUI.showToast("Switched airport scope to " + select.value, "info");
      });
    }

    // Refresh buttons
    const manualBtn = document.getElementById("manualRefreshBtn");
    if (manualBtn) manualBtn.addEventListener("click", triggerRefresh);
    const autoBtn = document.getElementById("autoRefreshBtn");
    if (autoBtn) {
      autoBtn.addEventListener("click", function () {
        const next = !window.AeroState.get().autoRefresh;
        configureAutoRefresh(next);
        window.AeroUI.showToast(next ? "Auto-refresh enabled (30s)" : "Auto-refresh paused", "info");
      });
    }

    // Notifications drawer
    const notifBtn = document.getElementById("notificationsBtn");
    const notifPanel = document.getElementById("notifPanel");
    const closeNotif = document.getElementById("closeNotifPanel");
    if (notifBtn && notifPanel) {
      notifBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        notifPanel.classList.toggle("is-open");
      });
    }
    if (closeNotif && notifPanel) {
      closeNotif.addEventListener("click", function () { notifPanel.classList.remove("is-open"); });
    }
    document.addEventListener("click", function (ev) {
      if (notifPanel && notifPanel.classList.contains("is-open") && !notifPanel.contains(ev.target) && ev.target !== notifBtn) {
        notifPanel.classList.remove("is-open");
      }
    });

    // Data source diagnostics modal
    const sourcePill = document.getElementById("globalSourcePill");
    if (sourcePill) {
      sourcePill.addEventListener("click", function () {
        const diag = window.AeroState.get().diagnostics;
        const keys = Object.keys(diag);
        const box = document.getElementById("sourceInfoDiagnostics");
        if (box) {
          box.innerHTML = keys.length
            ? keys.map(function (k) {
                const d = diag[k];
                return '<div class="mb-1"><code>' + window.AeroState.escapeHtml(k) + "</code> → <strong>" +
                       window.AeroState.escapeHtml(d.source.toUpperCase()) + "</strong> <span class='text-muted'>(" +
                       window.AeroState.escapeHtml(d.note || "") + ")</span></div>";
              }).join("")
            : '<div class="text-muted">No API requests recorded yet on this page.</div>';
        }
        const modal = document.getElementById("sourceInfoModal");
        if (modal && window.bootstrap) {
          window.bootstrap.Modal.getOrCreateInstance(modal).show();
        }
      });
    }

    // Reactive state listeners
    window.AeroState.on("sourceChange", syncSourcePill);
    window.AeroState.on("sync", function (iso) {
      const el = document.getElementById("footerLastSync");
      if (el) el.textContent = window.AeroState.formatTimeIST(iso, true);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    updateClocks();
    window.setInterval(updateClocks, 1000);
    bindShellEvents();
    syncSourcePill(window.AeroState.get().dataSource);
    loadShellAlerts();
    configureAutoRefresh(true);
  });
})();
