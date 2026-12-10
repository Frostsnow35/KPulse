const state = { runs: [], selected: null, detail: null };

const byId = (id) => document.getElementById(id);
const fmt = (value, digits = 2) => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: digits });
};
const pct = (value) => value === null || value === undefined ? "—" : `${fmt(Number(value) * 100, 1)}%`;
const delay = (value) => value === null || value === undefined ? "未检出" : `${fmt(value, 1)} ms`;
const escapeText = (value) => String(value ?? "—");

async function getJson(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`请求失败 (${response.status})`);
  return response.json();
}

function create(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function selectedRun() {
  return state.runs.find((run) => run.id === state.selected) || null;
}

function renderOverview() {
  const valid = state.runs.filter((run) => run.status === "completed");
  byId("run-count").textContent = `${state.runs.length} 组实验`;
  byId("valid-run-count").textContent = String(valid.length);
  const scores = valid.flatMap((run) => [
    { name: "MAD", value: run.mad_f1, run },
    { name: "Isolation Forest", value: run.isolation_forest_f1, run },
  ]).filter((item) => item.value !== null && item.value !== undefined);
  scores.sort((a, b) => Number(b.value) - Number(a.value));
  byId("best-f1").textContent = scores.length ? fmt(scores[0].value, 3) : "—";
  byId("best-f1-model").textContent = scores.length ? `${scores[0].name} · ${fmt(scores[0].run.memory_mb, 0)} MiB` : "等待有效评估结果";
  const losses = valid.reduce((total, run) => total + Number(run.lost || 0), 0);
  byId("total-loss").textContent = valid.length ? String(losses) : "—";
  const run = selectedRun();
  byId("selected-run-title").textContent = run ? `${fmt(run.memory_mb, 0)} MiB` : "—";
  byId("selected-run-state").textContent = run
    ? (run.status === "completed" ? "采集和标签校验通过" : run.failure_reason || "数据不完整，未纳入模型比较")
    : "选择下方压力等级";
}

function renderCards() {
  const container = byId("run-cards");
  container.replaceChildren();
  byId("empty-state").hidden = state.runs.length > 0;
  for (const run of state.runs) {
    const button = create("button", "run-card");
    button.type = "button";
    button.dataset.runId = run.id;
    button.title = run.failure_reason || "";
    button.setAttribute("aria-pressed", String(run.id === state.selected));
    const top = create("div", "run-card-top");
    top.append(
      create("span", "run-memory", `${fmt(run.memory_mb, 0)} MiB`),
      create("span", `run-status ${run.status === "completed" ? "" : "failed"}`,
        run.status === "completed" ? "校验通过" : "不完整"),
    );
    top.querySelector(".run-status").prepend(create("i"));
    const bottom = create("div", "run-card-bottom");
    const mad = create("span");
    mad.append(document.createTextNode("MAD F1 "), create("b", "", fmt(run.mad_f1, 2)));
    const forest = create("span");
    forest.append(document.createTextNode("IF F1 "), create("b", "", fmt(run.isolation_forest_f1, 2)));
    bottom.append(mad, forest);
    button.append(top, bottom);
    button.addEventListener("click", () => selectRun(run.id));
    container.append(button);
  }
}

async function selectRun(id) {
  state.selected = id;
  state.detail = null;
  renderCards();
  renderOverview();
  try {
    state.detail = await getJson(`/api/run/${encodeURIComponent(id)}`);
    renderDetail();
  } catch (error) {
    showError(error.message);
  }
}

function modelRow(name, key, model) {
  const row = create("tr");
  const label = create("td");
  label.append(create("i", `model-mark ${key === "isolation_forest" ? "forest" : ""}`), document.createTextNode(name));
  row.append(label);
  const metrics = model?.metrics || {};
  for (const value of [metrics.precision, metrics.recall, metrics.f1]) {
    const cell = create("td", value === metrics.f1 ? "metric-highlight" : "", fmt(value, 3));
    row.append(cell);
  }
  row.append(create("td", "", delay(model?.detection_delay_ms)));
  return row;
}

function renderModels(detail) {
  const rows = byId("model-rows");
  rows.replaceChildren();
  rows.append(
    modelRow("MAD", "mad", detail.models?.mad),
    modelRow("Isolation Forest", "isolation_forest", detail.models?.isolation_forest),
  );
  const evaluation = detail.evaluation || {};
  const baseline = Number(evaluation.baseline_rows || 0);
  const scored = Number(evaluation.scoring_rows || 0);
  byId("evaluation-samples").textContent = scored
    ? `${baseline} 基线 · ${scored} 评估`
    : "尚无有效评估";
  const mad = detail.models?.mad?.metrics || {};
  const forest = detail.models?.isolation_forest?.metrics || {};
  const summaries = [
    ["真实异常窗口", evaluation.positive_rows],
    ["MAD 误报 / 漏检", `${mad.fp ?? "—"} / ${mad.fn ?? "—"}`],
    ["IF 误报 / 漏检", `${forest.fp ?? "—"} / ${forest.fn ?? "—"}`],
  ];
  const box = byId("confusion-summary");
  box.replaceChildren();
  for (const [label, value] of summaries) {
    const item = create("div", "confusion-item");
    item.append(create("span", "", label), create("b", "", escapeText(value)));
    box.append(item);
  }
}

function qualityItem(label, value) {
  const item = create("div", "quality-item");
  item.append(create("span", "", label), create("b", "", value));
  return item;
}

function renderQuality(detail) {
  const run = detail.run || {};
  const collector = detail.collector || {};
  const capture = detail.capture || {};
  const resources = detail.resources || {};
  const coverage = Number(capture.coverage_ratio);
  const passed = run.status === "completed" && Number.isFinite(coverage) && coverage === 1;
  const badge = byId("capture-badge");
  badge.className = `quality-badge ${passed ? "" : "incomplete"}`;
  badge.textContent = passed ? "CAPTURE VERIFIED" : "INCOMPLETE";
  const fields = [
    ["已交付事件", fmt(collector.events, 0)],
    ["tracepoint 写退出", fmt(collector.write_exits, 0)],
    ["丢失率", pct(collector.loss_rate)],
    ["预期写调用", fmt(capture.expected_write_calls, 0)],
    ["采集完整度", pct(capture.coverage_ratio)],
    ["峰值 RSS", resources.max_rss_kb == null ? "—" : `${fmt(resources.max_rss_kb / 1024, 1)} MiB`],
    ["系统 CPU", resources.system_seconds == null ? "—" : `${fmt(resources.system_seconds, 3)} s`],
    ["内存压力", `${fmt(detail.parameters?.memory_mb, 0)} MiB`],
    ["窗口大小", `${fmt(detail.parameters?.window_seconds, 1)} s`],
  ];
  const grid = byId("quality-metrics");
  grid.replaceChildren(...fields.map(([label, value]) => qualityItem(label, value)));
  byId("quality-note").textContent = passed
    ? `核对 ${fmt(capture.expected_write_calls, 0)} 次工作负载写调用；异常窗口标签来自单调时钟注入标记。`
    : `${run.failure_reason || "计数未完全对齐或没有有效注入窗口"}；该运行不会用于模型质量结论。`;
}

function renderAlerts(detail) {
  const container = byId("alert-list");
  container.replaceChildren();
  const mad = detail.mad || [];
  const forest = detail.isolation_forest || [];
  const byStart = new Map();
  for (const [model, rows] of [["MAD", mad], ["IF", forest]]) {
    for (const row of rows) {
      if (!row.anomaly) continue;
      const key = String(row.window_start_ns);
      const item = byStart.get(key) || { row, models: [], truth: row.ground_truth_anomaly === true };
      item.models.push(model);
      item.truth = row.ground_truth_anomaly === true;
      byStart.set(key, item);
    }
  }
  const alerts = [...byStart.values()].sort((a, b) => Number(a.row.relative_seconds) - Number(b.row.relative_seconds));
  byId("alert-count").textContent = `${alerts.length} 个窗口`;
  if (!alerts.length) {
    container.append(create("div", "alert-empty", "当前运行没有模型告警。"));
    return;
  }
  for (const alert of alerts.slice(0, 6)) {
    const row = create("div", "alert-row");
    row.append(
      create("span", "alert-name", alert.models.join(" + ")),
      create("span", "alert-time", `${fmt(alert.row.relative_seconds, 1)} s`),
      create("span", `alert-label ${alert.truth ? "positive" : "negative"}`, alert.truth ? "注入命中" : "评估窗误报"),
    );
    container.append(row);
  }
}

function drawChart(detail) {
  const canvas = byId("trend-chart");
  const bounds = canvas.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(bounds.width * ratio);
  canvas.height = Math.round(bounds.height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const width = bounds.width;
  const height = bounds.height;
  const pad = { left: 52, right: 12, top: 15, bottom: 31 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const rows = detail.windows || [];
  if (!rows.length) {
    ctx.fillStyle = "#60716f";
    ctx.font = "11px Manrope, sans-serif";
    ctx.fillText("没有可绘制的聚合窗口", pad.left, height / 2);
    byId("chart-caption").textContent = "该运行没有聚合窗口。";
    return;
  }
  const xValues = rows.map((row) => Number(row.relative_seconds || 0));
  const yValues = rows.map((row) => Number(row.write_bytes_rate || 0));
  const xMin = Math.min(0, ...xValues);
  const xMax = Math.max(...xValues, 1);
  const yMax = Math.max(...yValues, 1) * 1.12;
  const x = (value) => pad.left + ((value - xMin) / (xMax - xMin || 1)) * plotW;
  const y = (value) => pad.top + plotH - (value / yMax) * plotH;

  ctx.clearRect(0, 0, width, height);
  ctx.font = "9px 'DM Mono', monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = yMax * tick / 4;
    const position = y(value);
    ctx.strokeStyle = "#223039";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.left, position);
    ctx.lineTo(width - pad.right, position);
    ctx.stroke();
    ctx.fillStyle = "#71817d";
    ctx.fillText(fmt(value, 0), pad.left - 8, position);
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = xMin + (xMax - xMin) * tick / 4;
    const position = x(value);
    ctx.fillStyle = "#71817d";
    ctx.fillText(`${fmt(value, 0)}s`, position, height - pad.bottom + 9);
  }

  const phases = detail.phases || {};
  if (phases.spike_start_seconds != null && phases.spike_end_seconds != null) {
    ctx.fillStyle = "rgba(140, 227, 200, .10)";
    ctx.fillRect(
      x(phases.spike_start_seconds),
      pad.top,
      Math.max(2, x(phases.spike_end_seconds) - x(phases.spike_start_seconds)),
      plotH,
    );
    ctx.strokeStyle = "rgba(140, 227, 200, .55)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(x(phases.spike_start_seconds), pad.top);
    ctx.lineTo(x(phases.spike_start_seconds), pad.top + plotH);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  ctx.strokeStyle = "#8ce3c8";
  ctx.lineWidth = 2;
  ctx.beginPath();
  rows.forEach((row, index) => {
    const px = x(Number(row.relative_seconds || 0));
    const py = y(Number(row.write_bytes_rate || 0));
    if (index === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  });
  ctx.stroke();

  const madByStart = new Map((detail.mad || []).map((row) => [String(row.window_start_ns), row]));
  const forestByStart = new Map((detail.isolation_forest || []).map((row) => [String(row.window_start_ns), row]));
  for (const point of rows) {
    const key = String(point.window_start_ns);
    const px = x(Number(point.relative_seconds || 0));
    const py = y(Number(point.write_bytes_rate || 0));
    for (const [index, [map, color]] of [
      [madByStart, "#f1b56b"],
      [forestByStart, "#83b4ff"],
    ].entries()) {
      if (map.get(key)?.anomaly) {
        ctx.beginPath();
        ctx.arc(px, py - index * 7, 4, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();
        ctx.strokeStyle = "#0b1116";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }
  }
  const coverage = detail.run?.capture_ratio;
  byId("chart-caption").textContent = `窗口速率与模型告警 · 采集完整度 ${pct(coverage)} · 竖线表示 I/O 注入开始`;
}

function renderDetail() {
  const detail = state.detail;
  if (!detail) return;
  renderModels(detail);
  renderQuality(detail);
  renderAlerts(detail);
  drawChart(detail);
}

function showError(message) {
  byId("run-count").textContent = message;
  byId("chart-caption").textContent = message;
}

async function start() {
  try {
    state.runs = await getJson("/api/runs");
    renderOverview();
    renderCards();
    if (state.runs.length) {
      const firstValid = state.runs.find((run) => run.status === "completed");
      await selectRun((firstValid || state.runs[0]).id);
    } else {
      drawChart({ windows: [] });
    }
  } catch (error) {
    showError(error.message);
  }
}

window.addEventListener("resize", () => {
  if (state.detail) drawChart(state.detail);
});
start();
