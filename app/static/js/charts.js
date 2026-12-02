/* Shared Chart.js helpers */

function renderTechSensorChart(canvasId, trendData) {
  const el = document.getElementById(canvasId);
  if (!el || !trendData || !trendData.labels || trendData.labels.length === 0) return;
  new Chart(el, {
    type: "line",
    data: {
      labels: trendData.labels,
      datasets: [
        {
          label: "Vibration",
          data: trendData.vibration,
          borderColor: "#0f766e",
          backgroundColor: "rgba(15, 118, 110, 0.1)",
          tension: 0.25,
          pointRadius: 0,
          yAxisID: "y",
        },
        {
          label: "Pressure",
          data: trendData.pressure,
          borderColor: "#b45309",
          tension: 0.25,
          pointRadius: 0,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { ticks: { maxTicksLimit: 6 } },
        y: { type: "linear", position: "left", title: { display: true, text: "Vibration" } },
        y1: { type: "linear", position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "Pressure" } },
      },
    },
  });
}

function renderShapChart(canvasId, items) {
  const el = document.getElementById(canvasId);
  if (!el || !items || items.length === 0) return;
  new Chart(el, {
    type: "bar",
    data: {
      labels: items.map((i) => i.label),
      datasets: [
        {
          label: "SHAP contribution",
          data: items.map((i) => i.shap),
          backgroundColor: items.map((i) => (i.shap >= 0 ? "#b91c1c" : "#0f766e")),
          borderRadius: 4,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { title: { display: true, text: "Impact on risk score" } },
      },
    },
  });
}

function renderLineChart(canvasId, labels, datasets, yTitle) {
  const el = document.getElementById(canvasId);
  if (!el || !labels || labels.length === 0) return;
  new Chart(el, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "bottom" } },
      scales: {
        x: { ticks: { maxTicksLimit: 8 } },
        y: { title: { display: !!yTitle, text: yTitle || "" } },
      },
    },
  });
}

function renderBarChart(canvasId, labels, datasets, yTitle) {
  const el = document.getElementById(canvasId);
  if (!el || !labels || labels.length === 0) return;
  new Chart(el, {
    type: "bar",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom" } },
      scales: {
        y: { beginAtZero: true, title: { display: !!yTitle, text: yTitle || "" } },
      },
    },
  });
}

function renderDoughnutChart(canvasId, labels, values, colors) {
  const el = document.getElementById(canvasId);
  if (!el || !labels || labels.length === 0) return;
  new Chart(el, {
    type: "doughnut",
    data: {
      labels,
      datasets: [{ data: values, backgroundColor: colors }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom" } },
    },
  });
}
