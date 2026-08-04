(function () {
  let chart;

  function money(n) {
    return "$" + Number(n).toFixed(4);
  }

  function fmt(n) {
    return Number(n).toLocaleString();
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : str;
    return div.innerHTML;
  }

  async function loadUsage() {
    let data;
    try {
      const res = await fetch("/api/usage");
      data = await res.json();
    } catch (err) {
      console.error("Failed to load usage data", err);
      return;
    }

    document.getElementById("model-name").textContent = data.summary.model_name;
    document.getElementById("stat-requests").textContent = fmt(data.summary.total_requests);
    document.getElementById("stat-input").textContent = fmt(data.summary.total_input_tokens);
    document.getElementById("stat-output").textContent = fmt(data.summary.total_output_tokens);
    document.getElementById("stat-cost").textContent = money(data.summary.total_cost_usd);

    renderSessionTable(data.per_session);
    renderRecentTable(data.recent_requests);
    renderChart(data.recent_requests.slice().reverse());
  }

  function renderSessionTable(rows) {
    const body = document.querySelector("#session-table tbody");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6" class="empty-row">No sessions yet — start a chat to see usage here.</td></tr>';
      return;
    }
    body.innerHTML = rows
      .map(
        (row) => `
      <tr>
        <td>${escapeHtml(row.user_name)}</td>
        <td>${escapeHtml(row.target_role) || "—"}</td>
        <td>${fmt(row.requests)}</td>
        <td>${fmt(row.input_tokens)}</td>
        <td>${fmt(row.output_tokens)}</td>
        <td class="num">${money(row.cost_usd)}</td>
      </tr>`
      )
      .join("");
  }

  function renderRecentTable(rows) {
    const body = document.querySelector("#recent-table tbody");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6" class="empty-row">No requests logged yet.</td></tr>';
      return;
    }
    body.innerHTML = rows
      .map((row) => {
        const time = new Date(row.created_at).toLocaleString();
        return `
      <tr>
        <td>${time}</td>
        <td>${escapeHtml(row.user_name)}</td>
        <td>${fmt(row.input_tokens)}</td>
        <td>${fmt(row.output_tokens)}</td>
        <td>${fmt(row.total_tokens)}</td>
        <td class="num">${money(row.estimated_cost_usd)}</td>
      </tr>`;
      })
      .join("");
  }

  function renderChart(rows) {
    const ctx = document.getElementById("usage-chart");
    if (!ctx) return;

    const labels = rows.map((r, i) => "#" + (i + 1));
    const inputData = rows.map((r) => r.input_tokens);
    const outputData = rows.map((r) => r.output_tokens);

    if (chart) chart.destroy();
    chart = new Chart(ctx, {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Input tokens", data: inputData, backgroundColor: "#b8892b", borderRadius: 3 },
          { label: "Output tokens", data: outputData, backgroundColor: "#1f8a75", borderRadius: 3 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: { stacked: true, grid: { color: "#e7eaef" }, beginAtZero: true },
        },
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 10, font: { family: "Inter", size: 12 } } },
        },
      },
    });
  }

  const exportBtn = document.getElementById("export-csv");
  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      window.location.href = "/api/usage/export";
    });
  }

  loadUsage();
  setInterval(loadUsage, 15000);
})();
