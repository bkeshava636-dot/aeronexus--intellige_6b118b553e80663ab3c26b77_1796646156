/* AeroNexus Chart.js Builders with Graceful Offline Fallback (M2) */
(function () {
  "use strict";

  const instances = {};

  function showChartFallback(canvasId, message) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !canvas.parentElement) return;
    canvas.parentElement.innerHTML =
      '<div class="an-empty-state py-4">' +
        '<i class="bi bi-bar-chart"></i>' +
        '<div class="small">' + window.AeroState.escapeHtml(message) + "</div>" +
      "</div>";
  }

  function upsertChart(canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return null;
    if (typeof window.Chart !== "function") {
      showChartFallback(canvasId, "Chart.js CDN unavailable offline — structured tables remain active.");
      return null;
    }
    if (instances[canvasId]) {
      instances[canvasId].destroy();
    }
    instances[canvasId] = new window.Chart(canvas.getContext("2d"), config);
    return instances[canvasId];
  }

  function renderHourlyPerformance(canvasId, data) {
    if (!data) return;
    upsertChart(canvasId, {
      type: "bar",
      data: {
        labels: data.labels || [],
        datasets: [
          { label: "On Time", data: data.on_time || [], backgroundColor: "#059669", borderRadius: 4 },
          { label: "Delayed", data: data.delayed || [], backgroundColor: "#d97706", borderRadius: 4 },
          { label: "Cancelled", data: data.cancelled || [], backgroundColor: "#dc2626", borderRadius: 4 }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } } },
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } }
        }
      }
    });
  }

  function renderSeverityDoughnut(canvasId, counts) {
    if (!counts) return;
    upsertChart(canvasId, {
      type: "doughnut",
      data: {
        labels: ["Low", "Medium", "High", "Critical"],
        datasets: [{
          data: [counts.low || 0, counts.medium || 0, counts.high || 0, counts.critical || 0],
          backgroundColor: ["#059669", "#2563eb", "#d97706", "#dc2626"],
          borderWidth: 2,
          borderColor: "#ffffff"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } } }
      }
    });
  }

  function renderAirportPerfChart(canvasId, data) {
    if (!data) return;
    upsertChart(canvasId, {
      type: "bar",
      data: {
        labels: data.labels || [],
        datasets: [
          { label: "On Time %", data: data.on_time_pct || [], backgroundColor: "#059669", borderRadius: 5 },
          { label: "Delayed %", data: data.delayed_pct || [], backgroundColor: "#d97706", borderRadius: 5 },
          { label: "Cancelled %", data: data.cancelled_pct || [], backgroundColor: "#dc2626", borderRadius: 5 }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: { y: { beginAtZero: true, max: 100, ticks: { callback: function (v) { return v + "%"; } } } }
      }
    });
  }

  function renderCausesChart(canvasId, data) {
    if (!data) return;
    upsertChart(canvasId, {
      type: "doughnut",
      data: {
        labels: data.labels || [],
        datasets: [{
          data: data.counts || [],
          backgroundColor: ["#1d4ed8", "#0ea5e9", "#d97706", "#dc2626", "#6d28d9"],
          borderWidth: 2,
          borderColor: "#ffffff"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "58%",
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } } }
      }
    });
  }

  function renderRecoveryTrend(canvasId, data) {
    if (!data) return;
    upsertChart(canvasId, {
      type: "line",
      data: {
        labels: data.labels || [],
        datasets: [
          {
            label: "Avg Recovery (min)",
            data: data.avg_minutes || [],
            borderColor: "#1d4ed8",
            backgroundColor: "rgba(29, 78, 216, 0.12)",
            fill: true,
            tension: 0.35,
            yAxisID: "y"
          },
          {
            label: "Passengers Impacted",
            data: data.pax_impacted || [],
            borderColor: "#d97706",
            backgroundColor: "rgba(217, 119, 6, 0.08)",
            borderDash: [5, 4],
            tension: 0.35,
            yAxisID: "y1"
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: {
          y: { position: "left", beginAtZero: true, title: { display: true, text: "Minutes" } },
          y1: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false }, title: { display: true, text: "Passengers" } }
        }
      }
    });
  }

  window.AeroCharts = {
    renderHourlyPerformance: renderHourlyPerformance,
    renderSeverityDoughnut: renderSeverityDoughnut,
    renderAirportPerfChart: renderAirportPerfChart,
    renderCausesChart: renderCausesChart,
    renderRecoveryTrend: renderRecoveryTrend
  };
})();
