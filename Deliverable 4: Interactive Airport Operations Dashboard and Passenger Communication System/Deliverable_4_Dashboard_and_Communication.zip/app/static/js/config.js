/* AeroNexus Frontend Runtime Configuration & Agreed API Map (M2) */
(function () {
  "use strict";

  window.AERONEXUS_CONFIG = {
    apiPrefix: "/api/v1",
    requestTimeoutMs: 7000,
    autoRefreshMs: 30000,
    // Set mockFallback = false once M4 backend endpoints are strictly enforced in live testing.
    mockFallback: true,
    airports: {
      ALL: { code: "ALL", name: "All Airports", center: [18.1, 77.8], zoom: 5 },
      HYD: { code: "HYD", name: "Hyderabad (RGIA)", lat: 17.2403, lng: 78.4294, zoom: 7 },
      BOM: { code: "BOM", name: "Mumbai (CSMIA)", lat: 19.0896, lng: 72.8656, zoom: 7 },
      VTZ: { code: "VTZ", name: "Visakhapatnam (VTZ)", lat: 17.7212, lng: 83.2245, zoom: 7 }
    },
    airportCoords: {
      HYD: [17.2403, 78.4294],
      BOM: [19.0896, 72.8656],
      VTZ: [17.7212, 83.2245],
      DEL: [28.5562, 77.1000],
      BLR: [13.1986, 77.7066],
      MAA: [12.9941, 80.1709]
    },
    endpoints: {
      health: "/api/v1/health",
      dashboard: "/api/v1/dashboard/summary",
      flights: "/api/v1/flights",
      passengers: "/api/v1/passengers",
      gates: "/api/v1/gates",
      baggage: "/api/v1/baggage",
      crew: "/api/v1/crew",
      simulations: "/api/v1/simulations",
      pipelineLatest: "/api/v1/pipeline/latest",
      recoveryLatest: "/api/v1/recovery/latest",
      reportsSummary: "/api/v1/reports/summary",
      reportsExport: "/api/v1/reports/export"
    },
    mockFixtures: {
      dashboard: "/static/mock/dashboard.json",
      flights: "/static/mock/flights.json",
      passengers: "/static/mock/passengers.json",
      gates: "/static/mock/gates.json",
      baggage: "/static/mock/baggage.json",
      crew: "/static/mock/crew.json",
      pipelineLatest: "/static/mock/pipeline.json",
      recoveryLatest: "/static/mock/pipeline.json",
      reportsSummary: "/static/mock/reports.json"
    }
  };
})();
