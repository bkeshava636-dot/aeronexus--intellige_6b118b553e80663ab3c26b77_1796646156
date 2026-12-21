/* AeroNexus API Client Adapter — Agreed M4 Contracts + Explicit Mock Fallback (M2) */
(function () {
  "use strict";

  const cfg = window.AERONEXUS_CONFIG;

  function buildUrl(path, params) {
    const url = new URL(path, window.location.origin);
    if (params) {
      Object.keys(params).forEach(function (k) {
        const val = params[k];
        if (val !== undefined && val !== null && val !== "") {
          url.searchParams.set(k, String(val));
        }
      });
    }
    return url.pathname + url.search;
  }

  async function fetchWithTimeout(url, options) {
    const controller = new AbortController();
    const timer = window.setTimeout(function () { controller.abort(); }, cfg.requestTimeoutMs);
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const headers = Object.assign({ "Accept": "application/json" }, (options && options.headers) || {});
    if (csrfMeta && csrfMeta.content) {
      headers["X-CSRFToken"] = csrfMeta.content;
    }
    try {
      const response = await fetch(url, Object.assign({}, options, {
        headers: headers,
        signal: controller.signal
      }));
      return response;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function loadMockFixture(key) {
    const fixtureUrl = cfg.mockFixtures[key];
    if (!fixtureUrl) {
      throw new Error("No mock fixture mapped for endpoint key: " + key);
    }
    const res = await fetchWithTimeout(fixtureUrl, { method: "GET" });
    if (!res.ok) {
      throw new Error("Failed to load mock fixture (" + res.status + "): " + fixtureUrl);
    }
    const data = await res.json();
    data._adapterSource = "mock_fixture";
    return data;
  }

  async function requestJson(key, params, options) {
    const endpoint = cfg.endpoints[key];
    if (!endpoint) {
      throw new Error("Unknown API endpoint key: " + key);
    }
    const url = buildUrl(endpoint, params);
    try {
      const res = await fetchWithTimeout(url, options || { method: "GET" });
      if (res.ok) {
        const payload = await res.json();
        const src = payload.data_source || (payload.recovery_plan && payload.recovery_plan.is_mock ? "mock" : "live");
        window.AeroState.setDataSource(src, { endpoint: endpoint, note: "HTTP " + res.status });
        window.AeroState.markSynced(payload.updated_at_utc);
        return payload;
      }

      // Parse documented error envelope if present
      let errPayload = null;
      try { errPayload = await res.json(); } catch (_) {}
      const apiMessage = (errPayload && errPayload.error && errPayload.error.message) || ("HTTP " + res.status);
      if (res.status === 404 || res.status === 503 || res.status === 501) {
        if (cfg.mockFallback && cfg.mockFixtures[key]) {
          const mockData = await loadMockFixture(key);
          window.AeroState.setDataSource("mock", { endpoint: endpoint, note: "Fallback after HTTP " + res.status });
          window.AeroState.markSynced(mockData.updated_at_utc);
          return mockData;
        }
      }
      const err = new Error(apiMessage);
      err.status = res.status;
      err.code = (errPayload && errPayload.error && errPayload.error.code) || "HTTP_" + res.status;
      throw err;
    } catch (networkErr) {
      if (cfg.mockFallback && (!options || options.method === "GET") && cfg.mockFixtures[key]) {
        const mockData = await loadMockFixture(key);
        window.AeroState.setDataSource("mock", { endpoint: endpoint, note: "Mock fallback: " + networkErr.message });
        window.AeroState.markSynced(mockData.updated_at_utc);
        return mockData;
      }
      throw networkErr;
    }
  }

  function filterByAirport(items, airport) {
    if (!Array.isArray(items)) return [];
    if (!airport || airport === "ALL") return items;
    return items.filter(function (item) {
      return item.airport_code === airport || item.origin === airport;
    });
  }

  const dashboardCache = {};

  async function getDashboard(airport) {
    const target = airport || "ALL";
    const now = Date.now();
    const cached = dashboardCache[target];
    if (cached && now - cached.ts < 2000) {
      return cached.promise;
    }
    const promise = (async function () {
      const data = await requestJson("dashboard", { airport: target });
      if (target !== "ALL" && data.by_airport && data.by_airport[target]) {
        const a = data.by_airport[target];
        return Object.assign({}, data, {
          airport_code: target,
          kpis: Object.assign({}, data.kpis, a),
          operational_status: Object.assign({}, data.operational_status, {
            overall: a.overall,
            weather: a.weather,
            runway_status: a.runway_status
          }),
          alerts: (data.alerts || []).filter(function (al) { return al.airport_code === target; })
        });
      }
      return data;
    })();
    dashboardCache[target] = { ts: now, promise: promise };
    promise.catch(function () { delete dashboardCache[target]; });
    return promise;
  }

  async function getFlights(airport) {
    const data = await requestJson("flights", { airport: airport || "ALL" });
    return Object.assign({}, data, {
      airport_code: airport || data.airport_code || "ALL",
      items: filterByAirport(data.items, airport)
    });
  }

  async function getResource(key, airport) {
    const data = await requestJson(key, { airport: airport || "ALL" });
    return Object.assign({}, data, {
      airport_code: airport || data.airport_code || "ALL",
      items: filterByAirport(data.items, airport)
    });
  }

  async function getPipeline(airport) {
    return requestJson("pipelineLatest", { airport: airport || "ALL" });
  }

  async function getRecovery(airport) {
    return requestJson("recoveryLatest", { airport: airport || "ALL" });
  }

  async function getReports(airport, range) {
    const data = await requestJson("reportsSummary", { airport: airport || "ALL", range: range || "24h" });
    if (airport && airport !== "ALL") {
      const rows = (data.audit_rows || []).filter(function (r) { return r.airport_code === airport; });
      return Object.assign({}, data, { airport_code: airport, audit_rows: rows });
    }
    return data;
  }

  async function runSimulation(payload, options) {
    const forceError = options && options.forceError;
    if (forceError) {
      await new Promise(function (r) { window.setTimeout(r, 450); });
      const err = new Error("Simulated backend error: disruption engine returned 503 SERVICE_UNAVAILABLE (UI error-state verification).");
      err.code = "SERVICE_UNAVAILABLE";
      err.status = 503;
      throw err;
    }

    // Attempt agreed M4 POST endpoint first
    try {
      const res = await fetchWithTimeout(cfg.endpoints.simulations, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        const result = await res.json();
        window.AeroState.setDataSource(result.data_source || "simulated", { endpoint: cfg.endpoints.simulations, note: "HTTP " + res.status });
        return result;
      }
      if (res.status >= 400 && res.status < 500 && res.status !== 404) {
        let body = null;
        try { body = await res.json(); } catch (_) {}
        const err = new Error((body && body.error && body.error.message) || ("Validation error (HTTP " + res.status + ")"));
        err.code = (body && body.error && body.error.code) || "VALIDATION_ERROR";
        err.status = res.status;
        throw err;
      }
      throw new Error("Backend simulation endpoint unavailable (HTTP " + res.status + ")");
    } catch (err) {
      // Only fall back to clearly labelled mock adapter if mockFallback is enabled and it wasn't a 4xx validation error
      if (!cfg.mockFallback || (err.status && err.status >= 400 && err.status < 500)) {
        throw err;
      }
      await new Promise(function (r) { window.setTimeout(r, 650); });
      const delay = payload.disruption_type === "cancellation" ? 0 : Number(payload.delay_minutes || 0);
      const severity = payload.severity_override || (
        payload.disruption_type === "cancellation" || delay >= 90 ? "critical" :
        delay >= 60 ? "high" : delay >= 30 ? "medium" : "low"
      );
      window.AeroState.setDataSource("simulated", { endpoint: cfg.endpoints.simulations, note: "Simulated fallback preview" });
      return {
        simulation_id: "SIM-MOCK-" + Date.now().toString().slice(-5),
        is_simulation: true,
        persisted_to_live_db: false,
        data_source: "simulated",
        _adapterNote: "Simulated fallback preview.",
        flight_id: payload.flight_id,
        airport_code: payload.airport_code,
        disruption_type: payload.disruption_type,
        delay_minutes: delay,
        classified_severity: severity,
        rule_triggered: payload.severity_override ? "MANUAL_OVERRIDE_PREVIEW" : "MOCK_PREVIEW_THRESHOLD",
        reason: payload.reason,
        impact_summary: {
          affected_passengers: payload.flight_id === "AI202" ? 174 : 158,
          at_risk_connections: severity === "critical" ? 32 : severity === "high" ? 19 : 8,
          knock_on_flights: severity === "critical" ? ["6E615", "UK876"] : ["6E418"],
          gate_conflict: payload.disruption_type === "gate_conflict" || delay >= 75,
          bags_at_risk: Math.max(8, Math.round(delay * 0.45)),
          crew_fdtl_risk: payload.disruption_type === "crew_shortage" || delay >= 85
        },
        pipeline_request_id: payload.include_agent_pipeline ? "REQ-SIM-MOCK-" + Date.now().toString().slice(-4) : null,
        created_at_utc: new Date().toISOString()
      };
    }
  }

  window.AeroAPI = {
    getDashboard: getDashboard,
    getFlights: getFlights,
    getPassengers: function (airport) { return getResource("passengers", airport); },
    getGates: function (airport) { return getResource("gates", airport); },
    getBaggage: function (airport) { return getResource("baggage", airport); },
    getCrew: function (airport) { return getResource("crew", airport); },
    getPipeline: getPipeline,
    getRecovery: getRecovery,
    getReports: getReports,
    runSimulation: runSimulation
  };
})();
