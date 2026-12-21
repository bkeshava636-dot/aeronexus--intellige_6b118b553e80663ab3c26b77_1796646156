/* AeroNexus Shared UI State, Formatters & Event Bus (M2) */
(function () {
  "use strict";

  const STORAGE_AIRPORT_KEY = "aeronexus.selectedAirport";
  const listeners = {};

  function getInitialAirport() {
    const params = new URLSearchParams(window.location.search);
    const urlCode = (params.get("airport") || "").toUpperCase();
    if (["ALL", "HYD", "BOM", "VTZ"].includes(urlCode)) return urlCode;
    const stored = (window.localStorage.getItem(STORAGE_AIRPORT_KEY) || "").toUpperCase();
    if (["ALL", "HYD", "BOM", "VTZ"].includes(stored)) return stored;
    const bodyDefault = (document.body.dataset.defaultAirport || "ALL").toUpperCase();
    return ["ALL", "HYD", "BOM", "VTZ"].includes(bodyDefault) ? bodyDefault : "ALL";
  }

  const state = {
    airport: getInitialAirport(),
    dataSource: "mock",
    autoRefresh: true,
    lastSyncUtc: null,
    diagnostics: {}
  };

  function emit(eventName, payload) {
    (listeners[eventName] || []).forEach(function (fn) {
      try { fn(payload); } catch (err) { console.error("[AeroNexus] Listener error:", err); }
    });
  }

  function on(eventName, fn) {
    if (!listeners[eventName]) listeners[eventName] = [];
    listeners[eventName].push(fn);
  }

  function setAirport(code) {
    const next = (code || "ALL").toUpperCase();
    if (!["ALL", "HYD", "BOM", "VTZ"].includes(next)) return;
    state.airport = next;
    try { window.localStorage.setItem(STORAGE_AIRPORT_KEY, next); } catch (_) {}
    emit("airportChange", next);
  }

  function setDataSource(source, meta) {
    state.dataSource = source || "mock";
    if (meta && meta.endpoint) {
      state.diagnostics[meta.endpoint] = {
        source: state.dataSource,
        note: meta.note || "",
        checkedAtUtc: new Date().toISOString()
      };
    }
    emit("sourceChange", state.dataSource);
  }

  function markSynced(utcIso) {
    state.lastSyncUtc = utcIso || new Date().toISOString();
    emit("sync", state.lastSyncUtc);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatTimeIST(isoString, includeDate) {
    if (!isoString) return "—";
    const dt = new Date(isoString);
    if (Number.isNaN(dt.getTime())) return String(isoString);
    const opts = {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false
    };
    if (includeDate) {
      opts.day = "2-digit";
      opts.month = "short";
    }
    return new Intl.DateTimeFormat("en-IN", opts).format(dt) + (includeDate ? " IST" : "");
  }

  function formatTimeUTC(isoString) {
    if (!isoString) return "—";
    const dt = new Date(isoString);
    if (Number.isNaN(dt.getTime())) return String(isoString);
    return dt.toISOString().slice(11, 19) + " UTC";
  }

  window.AeroState = {
    get: function () { return state; },
    on: on,
    emit: emit,
    setAirport: setAirport,
    setDataSource: setDataSource,
    markSynced: markSynced,
    escapeHtml: escapeHtml,
    formatTimeIST: formatTimeIST,
    formatTimeUTC: formatTimeUTC
  };
})();
