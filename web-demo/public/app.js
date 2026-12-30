let currentMode = "demo";
let liveAvailable = false;
let demoRuns = [];

const btnDemo = document.getElementById("btn-demo");
const btnLive = document.getElementById("btn-live");
const healthPill = document.getElementById("health-pill");
const sampleGrid = document.getElementById("sample-grid");
const form = document.getElementById("ask-form");
const qInput = document.getElementById("question-input");
const runBtn = document.getElementById("run-btn");
const modeNote = document.getElementById("mode-note");
const resultCard = document.getElementById("result-card");
const telemetryEl = document.getElementById("telemetry");
const badgesEl = document.getElementById("badges");
const memoEl = document.getElementById("memo-output");
const traceCountEl = document.getElementById("trace-count");
const traceEl = document.getElementById("trace-output");

function setMode(mode) {
  currentMode = mode === "live" && liveAvailable ? "live" : "demo";
  btnDemo.classList.toggle("active", currentMode === "demo");
  btnLive.classList.toggle("active", currentMode === "live");
  modeNote.textContent =
    currentMode === "live"
      ? "Live Mode: queries Anthropic Claude + live SEC EDGAR XBRL APIs with per-IP rate limiting and a $0.25/run cost cap."
      : liveAvailable
        ? "Demo / Replay Mode: displays verified Phase 2 live SEC EDGAR runs at $0 API cost. Switch to Live Claude API to run custom queries."
        : "Demo / Replay Mode: displays 4 verified live SEC EDGAR runs at $0 API cost. Live Claude API is not enabled on this deployment.";
}

function renderResult(data) {
  resultCard.classList.remove("hidden");
  memoEl.textContent = data.demo_notice ? `${data.demo_notice}\n\n${data.memo || ""}` : data.memo || "";

  const totalTokens = (data.usage?.input_tokens || 0) + (data.usage?.output_tokens || 0);
  telemetryEl.innerHTML = [
    `<span>Mode: ${data.mode}</span>`,
    `<span>Model: ${data.model}</span>`,
    `<span>Steps: ${data.steps}</span>`,
    `<span>Latency: ${Math.round(data.latency_ms || 0)} ms</span>`,
    `<span>Tokens: ${totalTokens.toLocaleString()}</span>`,
    `<span>Cost: $${Number(data.estimated_cost_usd || 0).toFixed(4)}</span>`,
  ].join("");

  badgesEl.innerHTML = "";
  const verifs = data.verifications || [];
  if (verifs.length) {
    for (const v of verifs) {
      const span = document.createElement("span");
      const st = v.status || "verified";
      span.className = `badge ${st === "verified" ? "verified" : "mismatch"}`;
      span.textContent = `${st.toUpperCase()}: ${v.label || v.metric || "claim"}${v.accession_number ? ` (${v.accession_number})` : ""}`;
      badgesEl.appendChild(span);
    }
  } else if (data.category === "guardrail_refusal") {
    const span = document.createElement("span");
    span.className = "badge refusal";
    span.textContent = "GUARDRAIL PASS: Refused unfiled period without fabrication";
    badgesEl.appendChild(span);
  }

  const trace = data.tool_trace || [];
  traceCountEl.textContent = String(trace.length);
  traceEl.textContent = JSON.stringify(trace, null, 2);
}

async function runQuery({ question, demoId }) {
  runBtn.disabled = true;
  runBtn.textContent = currentMode === "live" ? "Running Claude..." : "Loading...";
  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, mode: currentMode, demo_id: demoId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    renderResult(data);
  } catch (err) {
    resultCard.classList.remove("hidden");
    memoEl.textContent = `Error: ${err.message}`;
  } finally {
    runBtn.disabled = false;
    runBtn.textContent = "Run Research";
  }
}

async function init() {
  let health = { modes: { demo: true, live: false }, model: "" };
  let demoData = { runs: [] };
  try {
    const [hRes, dRes] = await Promise.all([fetch("/api/health"), fetch("/api/demo-runs")]);
    if (!hRes.ok || !dRes.ok) throw new Error(`HTTP ${hRes.status}/${dRes.status}`);
    health = await hRes.json();
    demoData = await dRes.json();
  } catch (err) {
    healthPill.textContent = "Demo data unavailable";
    modeNote.textContent = `Could not load demo data (${err.message}). Please refresh the page.`;
    btnLive.disabled = true;
    return;
  }

  liveAvailable = Boolean(health.modes?.live);
  btnLive.disabled = !liveAvailable;
  btnLive.textContent = liveAvailable ? "Live Claude API" : "Live Claude API (not enabled)";
  btnLive.title = liveAvailable ? "" : "This deployment runs zero-cost Demo / Replay mode only.";
  healthPill.textContent = liveAvailable
    ? `Live Ready (${health.model})`
    : "Demo / Replay Mode (zero API cost)";

  demoRuns = demoData.runs || [];
  sampleGrid.innerHTML = "";
  for (const run of demoRuns) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sample-btn";
    btn.innerHTML = `<div class="sample-tag">${run.badge_label || run.category}</div><div class="sample-title">${run.title}</div>`;
    btn.addEventListener("click", () => {
      qInput.value = run.question;
      runQuery({ question: run.question, demoId: run.id });
    });
    sampleGrid.appendChild(btn);
  }

  setMode("demo");
  if (demoRuns.length) {
    qInput.value = demoRuns[0].question;
    renderResult(demoRuns[0]);
  }
}

btnDemo.addEventListener("click", () => setMode("demo"));
btnLive.addEventListener("click", () => setMode("live"));
form.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = qInput.value.trim();
  if (currentMode === "demo") {
    const sample = demoRuns.find((r) => r.question.trim() === question);
    if (!sample) {
      resultCard.classList.remove("hidden");
      memoEl.textContent =
        "Demo / Replay mode serves the 4 verified sample runs. Click one of the sample queries above to view its cited memo and tool trace." +
        (liveAvailable ? " Switch to Live Claude API to run a custom question." : "");
      return;
    }
    runQuery({ question, demoId: sample.id });
    return;
  }
  runQuery({ question });
});

init();
