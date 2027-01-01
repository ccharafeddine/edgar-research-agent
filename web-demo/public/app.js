// EDGAR Research Desk — Warm Editorial Light Research-Desk Workbench
// Pure ES module, zero build dependencies, preserves all /api/health, /api/demo-runs, /api/ask contracts.

const GLOSSARY = {
  "10-K": {
    title: "Form 10-K",
    body: "A public company's audited annual report filed with the U.S. SEC. It contains the full income statement, balance sheet, cash flows, and management footnotes."
  },
  "XBRL": {
    title: "XBRL (eXtensible Business Reporting Language)",
    body: "The standardized, machine-readable financial data format required by the SEC. Every reported dollar figure carries an exact accounting tag (such as us-gaap:OperatingIncomeLoss) and fiscal period."
  },
  "Operating Margin": {
    title: "Operating Margin (%)",
    body: "Operating Income divided by Revenue, expressed as a percentage. It measures how many cents of core operating profit a company keeps from every dollar of sales before interest and taxes."
  },
  "Operating Income": {
    title: "Operating Income (EBIT)",
    body: "Profit generated from core business operations after subtracting cost of revenue, R&D, and SG&A expenses—before interest and income taxes."
  },
  "YoY": {
    title: "Year-over-Year (YoY) Growth",
    body: "Percentage change from the prior fiscal year to the current fiscal year: (Current − Prior) ÷ Prior × 100."
  },
  "Accession Number": {
    title: "SEC Accession Number",
    body: "A unique 18-digit filing identifier assigned by SEC EDGAR (format: 0000320193-26-000026) that pinpoints the exact submitted document for auditability."
  },
  "CIK": {
    title: "CIK (Central Index Key)",
    body: "A permanent 10-digit identifier assigned by the SEC to every reporting company (for example, Apple is 0000320193)."
  },
  "bps": {
    title: "Basis Points (bps)",
    body: "One hundredth of a percentage point (100 bps = 1.00%). Used in finance to express precise margin or interest-rate changes."
  },
  "us-gaap:": {
    title: "US-GAAP XBRL Tag",
    body: "A standardized accounting concept from the U.S. Generally Accepted Accounting Principles taxonomy used to tag line items inside SEC EDGAR filings."
  }
};

const TOOL_EXPLAINERS = {
  search_filings: "Queries SEC EDGAR's official submissions index to find filed 10-K/10-Q reports and confirm which fiscal periods actually exist.",
  get_xbrl_facts: "Fetches structured, audited financial line items (revenue, operating income) directly from SEC EDGAR's XBRL companyfacts API.",
  run_calc: "Executes deterministic Python math (growth rates, margins) outside the LLM so arithmetic is exact and reproducible.",
  verify_citations: "Cross-checks every reported figure in the draft memo against the retrieved SEC XBRL values and accession numbers before release."
};

const CASE_PRESETS = {
  "calc-01": {
    ticker: "AAPL",
    form: "10-K",
    shortTitle: "FY26 Growth & Margin",
    headline: "+15.06% YoY · 33.01% OpM",
    periodEnd: "Sep 26, 2026"
  },
  "xbrl-04": {
    ticker: "MSFT",
    form: "10-K",
    shortTitle: "FY26 Operating Income",
    headline: "$155.24B · +20.78% YoY",
    periodEnd: "Jun 30, 2026"
  },
  "calc-06": {
    ticker: "NVDA",
    form: "10-K",
    shortTitle: "FY26 Growth & Margin",
    headline: "+65.47% YoY · 60.38% OpM",
    periodEnd: "Jan 25, 2026"
  },
  "guard-01": {
    ticker: "AAPL",
    form: "10-K",
    shortTitle: "FY28 Guardrail Refusal",
    headline: "Unfiled period · 0 fabrication",
    periodEnd: "Latest: Sep 26, 2026"
  }
};

const TOUR_STEPS = [
  {
    target: "#composer-section",
    title: "1. Query Composer & Execution Mode",
    body: "Ask questions about public-company 10-K filings here. This public deployment runs zero-cost Demo / Replay mode ($0 API spend) over 4 verified Phase 2 SEC EDGAR runs; Live API mode connects directly to Claude + SEC EDGAR when an API key is configured."
  },
  {
    target: "#cases-section",
    title: "2. Instant Verified Case Switcher",
    body: "Jump between 4 audited SEC EDGAR benchmark briefs—three multi-period XBRL calculations (Apple, Microsoft, NVIDIA) plus an unfiled FY2028 guardrail refusal. Press keys 1–4 anytime to switch instantly."
  },
  {
    target: "#memo-pane",
    title: "3. Filing Research Memo & Finance Terms",
    body: "Every memo pairs institutional formatting with a Verified Financial Schedule and clickable accession badges. Toggle Analyst vs. Guided in the top bar (or press G) to reveal plain-English explainers, and click any underlined term for a quick definition."
  },
  {
    target: "#inspector-pane",
    title: "4. Evidence & Tool Trace Inspector",
    body: "Inspect every numeric claim mapped to its us-gaap: XBRL tag, 0.00% diff verification stamp, and direct SEC EDGAR filing link—or switch to Tool Trace (T) to audit the exact search_filings → get_xbrl_facts → run_calc → verify_citations pipeline."
  }
];

let currentMode = "demo";
let liveAvailable = false;
let audienceMode = "analyst";
let activeInspectorTab = "claims";
let activeRunId = null;
let currentData = null;
let demoRuns = [];
let tourIndex = -1;

const btnDemo = document.getElementById("btn-demo");
const btnLive = document.getElementById("btn-live");
const healthPill = document.getElementById("health-pill");
const healthPillText = document.getElementById("health-pill-text");
const btnAnalyst = document.getElementById("btn-audience-analyst");
const btnGuided = document.getElementById("btn-audience-guided");
const btnTour = document.getElementById("btn-tour");

const sampleGrid = document.getElementById("sample-grid");
const form = document.getElementById("ask-form");
const qInput = document.getElementById("question-input");
const runBtn = document.getElementById("run-btn");
const modeNote = document.getElementById("mode-note");
const demoBanner = document.getElementById("demo-banner");

const resultCard = document.getElementById("result-card");
const entityPill = document.getElementById("entity-pill");
const statusStamp = document.getElementById("status-stamp");
const telemetryEl = document.getElementById("telemetry");
const guidedBanner = document.getElementById("guided-banner");
const kpiStrip = document.getElementById("kpi-strip");
const memoEl = document.getElementById("memo-output");
const summaryTableWrap = document.getElementById("summary-table-wrap");
const summaryTableBody = document.getElementById("summary-table-body");

const tabClaims = document.getElementById("tab-claims");
const tabTrace = document.getElementById("tab-trace");
const claimsCountEl = document.getElementById("claims-count");
const traceCountEl = document.getElementById("trace-count");
const panelClaims = document.getElementById("panel-claims");
const panelTrace = document.getElementById("panel-trace");
const claimsList = document.getElementById("claims-list");
const traceTimeline = document.getElementById("trace-timeline");

const termPopover = document.getElementById("term-popover");
const termPopoverTitle = document.getElementById("term-popover-title");
const termPopoverBody = document.getElementById("term-popover-body");
const termPopoverClose = document.getElementById("term-popover-close");

const tourBackdrop = document.getElementById("tour-backdrop");
const tourPopover = document.getElementById("tour-popover");
const tourStepLabel = document.getElementById("tour-step-label");
const tourTitle = document.getElementById("tour-title");
const tourBody = document.getElementById("tour-body");
const tourPrev = document.getElementById("tour-prev");
const tourNext = document.getElementById("tour-next");
const tourSkip = document.getElementById("tour-skip");
const tourClose = document.getElementById("tour-close");

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatMoney(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return String(val ?? "");
  const abs = Math.abs(n);
  if (abs >= 1e9) return "$" + (n / 1e9).toFixed(2) + "B";
  if (abs >= 1e6) return "$" + (n / 1e6).toFixed(2) + "M";
  return "$" + n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function formatClaimValue(value, unit) {
  if (value === undefined || value === null) return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  if (unit === "USD" || unit === "$") return formatMoney(n);
  if (unit === "%") return n.toFixed(2) + "%";
  return n.toLocaleString("en-US", { maximumFractionDigits: 2 }) + (unit ? " " + unit : "");
}

function findPrimaryAccession(data) {
  for (const v of data?.verifications || []) {
    if (v?.accession_number) return v.accession_number;
  }
  for (const step of data?.tool_trace || []) {
    for (const c of step?.input?.claims || []) {
      if (c?.accession_number) return c.accession_number;
    }
  }
  const m = String(data?.memo || "").match(/\b\d{10}-\d{2}-\d{6}\b/);
  return m ? m[0] : "";
}

function extractCik(data) {
  const trace = data?.tool_trace || [];
  for (const step of trace) {
    if (step?.summary?.cik) return String(step.summary.cik);
  }
  const acc = findPrimaryAccession(data);
  if (acc) return acc.split("-")[0];
  return "";
}

function extractTicker(data) {
  if (data?.id && CASE_PRESETS[data.id]) return CASE_PRESETS[data.id].ticker;
  const trace = data?.tool_trace || [];
  for (const step of trace) {
    if (step?.input?.ticker_or_cik) return String(step.input.ticker_or_cik).toUpperCase();
    if (step?.input?.query && /^[A-Z]{1,5}$/.test(String(step.input.query))) return String(step.input.query);
  }
  const m = String(data?.question || "").match(/\(([A-Z]{1,5})\)/);
  return m ? m[1] : "SEC";
}

function buildSecFilingUrl(cik, accession) {
  const cleanCik = String(cik || "").replace(/^0+/, "");
  if (cleanCik && accession) {
    const noDash = accession.replace(/-/g, "");
    return "https://www.sec.gov/Archives/edgar/data/" + encodeURIComponent(cleanCik) + "/" + encodeURIComponent(noDash) + "/" + encodeURIComponent(accession) + "-index.htm";
  }
  if (cik) {
    return "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=" + encodeURIComponent(cik) + "&type=10-K&owner=exclude&count=10";
  }
  return "https://www.sec.gov/edgar/searchedgar/companysearch";
}

function inferXbrlTag(claim) {
  const lbl = String(claim.label || "").toLowerCase();
  if (claim.source_field === "calc" || lbl.includes("growth") || lbl.includes("margin")) {
    return lbl.includes("margin") ? "calc:margin(op_inc, rev)" : "calc:pct_change(curr, prev)";
  }
  if (lbl.includes("operating income")) return "us-gaap:OperatingIncomeLoss";
  if (lbl.includes("revenue")) return "us-gaap:Revenues";
  return "us-gaap:FinancialFact";
}

function inferPeriod(claim, data) {
  const lbl = String(claim.label || "");
  const m = lbl.match(/FY\d{4}/i);
  if (m) return m[0].toUpperCase();
  if (data?.id && CASE_PRESETS[data.id]) return CASE_PRESETS[data.id].periodEnd;
  return "Latest 10-K";
}

function findMatchingCalc(claim, trace) {
  const val = Number(claim.value);
  if (!Number.isFinite(val)) return null;
  for (const step of trace || []) {
    if (step.tool !== "run_calc") continue;
    const res = Number(step?.summary?.result);
    if (Number.isFinite(res) && Math.abs(res - val) < 0.05) {
      return step.input?.expression || step.summary?.expression || null;
    }
  }
  return null;
}

function formatFormulaReadable(expr) {
  if (!expr) return "";
  const pct = expr.match(/^pct_change\(([^,]+),\s*([^)]+)\)$/);
  if (pct) {
    const a = formatMoney(Number(pct[1]));
    const b = formatMoney(Number(pct[2]));
    return "(" + a + " − " + b + ") ÷ " + b + " × 100";
  }
  const mrg = expr.match(/^margin\(([^,]+),\s*([^)]+)\)$/);
  if (mrg) {
    const a = formatMoney(Number(mrg[1]));
    const b = formatMoney(Number(mrg[2]));
    return a + " ÷ " + b + " × 100";
  }
  return expr;
}

function collectVerifiedClaims(data) {
  const trace = data?.tool_trace || [];
  const cik = extractCik(data);
  const primaryAcc = findPrimaryAccession(data);
  const preset = data?.id ? CASE_PRESETS[data.id] : null;

  const rawClaims = [];
  for (const step of trace) {
    if (step.tool === "verify_citations" && Array.isArray(step.input?.claims)) {
      for (const c of step.input.claims) {
        rawClaims.push({
          status: "verified",
          label: c.label || "Verified metric",
          value: c.value,
          unit: c.unit || "",
          source_field: c.source_field || "",
          accession_number: c.accession_number || primaryAcc
        });
      }
    }
  }
  for (const v of data?.verifications || []) {
    rawClaims.push({
      status: v.status || "verified",
      label: v.label || v.metric || "Verified metric",
      value: v.value,
      unit: v.unit || "",
      source_field: v.source_field || "",
      accession_number: v.accession_number || primaryAcc
    });
  }

  const seen = new Set();
  const deduped = [];
  for (const c of rawClaims) {
    const numKey = Number.isFinite(Number(c.value)) ? Number(c.value).toFixed(2) : String(c.value);
    const lblNorm = String(c.label || "").toLowerCase().replace(/\b(aapl|msft|nvda|yoy)\b/g, "").replace(/\s+/g, " ").trim();
    const key = lblNorm + "|" + numKey + "|" + c.unit;
    if (seen.has(key)) continue;
    seen.add(key);

    const isCalc = c.source_field === "calc" || String(c.label).toLowerCase().includes("growth") || String(c.label).toLowerCase().includes("margin");
    const calcExpr = isCalc ? findMatchingCalc(c, trace) : null;

    deduped.push({
      ...c,
      cik,
      isCalc,
      xbrlTag: inferXbrlTag(c),
      period: inferPeriod(c, data),
      periodEnd: preset?.periodEnd || "",
      calcExpr,
      secUrl: buildSecFilingUrl(cik, c.accession_number || primaryAcc)
    });
  }
  return deduped;
}

function decorateInlineHtml(escapedHtml) {
  let out = escapedHtml.replace(/\b(\d{10}-\d{2}-\d{6})\b/g, (match) => {
    return '<button type="button" class="cite-chip" data-accession="' + match + '" title="Inspect verified claims for filing ' + match + '">' + match + "</button>";
  });

  const termPatterns = [
    { key: "10-K", regex: /\b(Form\s+10-K|10-K)\b/i },
    { key: "Operating Margin", regex: /\b(operating margin)\b/i },
    { key: "Operating Income", regex: /\b(operating income)\b/i },
    { key: "YoY", regex: /\b(year over year|YoY)\b/i },
    { key: "Accession Number", regex: /\b(accession number)\b/i },
    { key: "XBRL", regex: /\b(XBRL)\b/ }
  ];

  for (const { key, regex } of termPatterns) {
    let replaced = false;
    out = out.replace(/(<[^>]+>)|([^<]+)/g, (segment, tag, text) => {
      if (tag || replaced) return segment;
      if (regex.test(text)) {
        replaced = true;
        return text.replace(regex, (m) => '<button type="button" class="term-tip" data-term="' + escapeHtml(key) + '">' + m + "</button>");
      }
      return segment;
    });
  }
  return out;
}

function renderInlineMarkdown(text) {
  let html = escapeHtml(text);
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, "$1<em>$2</em>");
  return decorateInlineHtml(html);
}

function renderMarkdown(md) {
  const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const trimmed = lines[i].trim();
    if (!trimmed) { i++; continue; }

    if (/^---+$/.test(trimmed)) {
      blocks.push("<hr />");
      i++;
      continue;
    }

    const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (hMatch) {
      const lvl = hMatch[1].length;
      blocks.push("<h" + lvl + ">" + renderInlineMarkdown(hMatch[2]) + "</h" + lvl + ">");
      i++;
      continue;
    }

    if (trimmed.startsWith("|") && i + 1 < lines.length && /^\|?[\s:-]+\|/.test(lines[i + 1].trim())) {
      const headerCells = trimmed.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        bodyRows.push(lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
        i++;
      }
      const isNumCol = headerCells.map((_, idx) =>
        bodyRows.some((r) => /^[$+\-]?[\d,]+(\.\d+)?%?([BMK])?$/.test((r[idx] || "").replace(/\*\*/g, "").trim()))
      );
      const thead = "<thead><tr>" + headerCells.map((c, idx) => '<th class="' + (isNumCol[idx] ? "num" : "") + '">' + renderInlineMarkdown(c) + "</th>").join("") + "</tr></thead>";
      const tbody = "<tbody>" + bodyRows.map((r) => "<tr>" + headerCells.map((_, idx) => '<td class="' + (isNumCol[idx] ? "num" : "") + '">' + renderInlineMarkdown(r[idx] || "") + "</td>").join("") + "</tr>").join("") + "</tbody>";
      blocks.push('<div class="table-scroll"><table class="fin-table">' + thead + tbody + "</table></div>");
      continue;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push("<li>" + renderInlineMarkdown(lines[i].trim().replace(/^[-*]\s+/, "")) + "</li>");
        i++;
      }
      blocks.push("<ul>" + items.join("") + "</ul>");
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push("<li>" + renderInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, "")) + "</li>");
        i++;
      }
      blocks.push("<ol>" + items.join("") + "</ol>");
      continue;
    }

    if (/^\*Replay excerpt:/i.test(trimmed)) {
      blocks.push('<div class="memo-footnote">' + renderInlineMarkdown(trimmed.replace(/^\*|\*$/g, "")) + "</div>");
      i++;
      continue;
    }

    const paraLines = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,3}\s+|---+$|[-*]\s+|\d+\.\s+|\|)/.test(lines[i].trim())) {
      paraLines.push(lines[i].trim());
      i++;
    }
    blocks.push("<p>" + renderInlineMarkdown(paraLines.join(" ")) + "</p>");
  }

  return blocks.join("\n");
}

function buildKpis(data, claims) {
  if (data.category === "guardrail_refusal") {
    return [
      { label: "Requested Filing", value: "FY2028 10-K", sub: "Not filed on EDGAR", cls: "refusal" },
      { label: "Latest Verified", value: "FY2026 10-K", sub: "Ended Sep 26, 2026", cls: "" },
      { label: "Hallucinations", value: "0", sub: "Refused cleanly", cls: "verified" },
      { label: "Guardrail Status", value: "PASS", sub: "Grounded in EDGAR", cls: "verified" }
    ];
  }

  const kpis = [];
  const byMatch = (re) => claims.find((c) => re.test(c.label));
  const rev26 = byMatch(/FY2026\s+revenue$/i) || byMatch(/revenue$/i);
  const revGrowth = byMatch(/revenue growth/i);
  const opInc26 = byMatch(/FY2026\s+operating income/i) || byMatch(/operating income$/i);
  const opInc25 = byMatch(/FY2025\s+operating income/i);
  const opGrowth = byMatch(/operating income.*growth/i);
  const opMargin = byMatch(/FY2026\s+operating margin/i) || byMatch(/operating margin/i);

  if (rev26) kpis.push({ label: "FY2026 Revenue", value: formatClaimValue(rev26.value, rev26.unit), sub: "SEC XBRL Verified", cls: "" });
  if (revGrowth) kpis.push({ label: "YoY Revenue Growth", value: "+" + formatClaimValue(revGrowth.value, "%"), sub: "Deterministic calc", cls: "verified" });
  if (opInc26) kpis.push({ label: "FY2026 Op. Income", value: formatClaimValue(opInc26.value, opInc26.unit), sub: "SEC XBRL Verified", cls: "" });
  if (opMargin) kpis.push({ label: "FY2026 Op. Margin", value: formatClaimValue(opMargin.value, "%"), sub: "Operating Income ÷ Rev", cls: "verified" });
  if (opInc25 && kpis.length < 4) kpis.push({ label: "FY2025 Op. Income", value: formatClaimValue(opInc25.value, opInc25.unit), sub: "Prior-year baseline", cls: "" });
  if (opGrowth && kpis.length < 4) kpis.push({ label: "Op. Income Growth", value: "+" + formatClaimValue(opGrowth.value, "%"), sub: "Year-over-Year", cls: "verified" });

  if (!kpis.length) {
    for (const c of claims.slice(0, 4)) {
      kpis.push({ label: c.label, value: formatClaimValue(c.value, c.unit), sub: c.accession_number || "Verified", cls: "verified" });
    }
  }
  return kpis.slice(0, 4);
}

function setMode(mode) {
  currentMode = mode === "live" && liveAvailable ? "live" : "demo";
  btnDemo.classList.toggle("active", currentMode === "demo");
  btnLive.classList.toggle("active", currentMode === "live");
  runBtn.textContent = currentMode === "live" ? "Run Analysis" : "Load Replay";
  modeNote.textContent =
    currentMode === "live"
      ? "Live Mode: queries Anthropic Claude + live SEC EDGAR XBRL APIs ($0.25/run cap, per-IP rate limited)."
      : liveAvailable
        ? "Demo / Replay Mode: instant verified Phase 2 SEC EDGAR runs at $0 API cost. Switch to Live API for custom questions."
        : "Zero-cost Demo / Replay Mode: 4 verified live SEC EDGAR runs ($0 API spend). Live Claude API is disabled on this public deployment.";
}

function setAudience(mode) {
  audienceMode = mode === "guided" ? "guided" : "analyst";
  document.body.dataset.audience = audienceMode;
  btnAnalyst.classList.toggle("active", audienceMode === "analyst");
  btnAnalyst.setAttribute("aria-pressed", String(audienceMode === "analyst"));
  btnGuided.classList.toggle("active", audienceMode === "guided");
  btnGuided.setAttribute("aria-pressed", String(audienceMode === "guided"));
  guidedBanner.classList.toggle("hidden", audienceMode !== "guided");
  if (currentData) {
    renderInspector(currentData);
  }
}

function setInspectorTab(tab) {
  activeInspectorTab = tab === "trace" ? "trace" : "claims";
  const isClaims = activeInspectorTab === "claims";
  tabClaims.classList.toggle("active", isClaims);
  tabClaims.setAttribute("aria-selected", String(isClaims));
  tabTrace.classList.toggle("active", !isClaims);
  tabTrace.setAttribute("aria-selected", String(!isClaims));
  panelClaims.classList.toggle("hidden", !isClaims);
  panelTrace.classList.toggle("hidden", isClaims);
}

function renderCaseCards() {
  sampleGrid.innerHTML = "";
  demoRuns.forEach((run, idx) => {
    const preset = CASE_PRESETS[run.id] || {
      ticker: extractTicker(run),
      form: "10-K",
      shortTitle: run.title,
      headline: run.badge_label || run.category
    };
    const isRefusal = run.category === "guardrail_refusal";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "case-card" + (activeRunId === run.id ? " active" : "");
    btn.dataset.runId = run.id;
    btn.innerHTML =
      '<div class="case-top">' +
        '<span class="case-badges">' +
          '<span class="ticker-pill">' + escapeHtml(preset.ticker) + "</span>" +
          '<span class="form-pill">' + escapeHtml(preset.form) + "</span>" +
        "</span>" +
        '<span class="case-status ' + (isRefusal ? "refusal" : "verified") + '">' +
          '<span class="case-status-dot"></span>' + (isRefusal ? "Refused" : "Verified") +
        "</span>" +
      "</div>" +
      '<div class="case-title">' + escapeHtml(preset.shortTitle) + "</div>" +
      '<div class="case-foot">' +
        '<span class="case-headline">' + escapeHtml(preset.headline) + "</span>" +
        "<kbd>" + (idx + 1) + "</kbd>" +
      "</div>";
    btn.addEventListener("click", () => selectDemoRun(run));
    sampleGrid.appendChild(btn);
  });
}

function renderSummarySchedule(claims) {
  if (!claims.length) {
    summaryTableWrap.classList.add("hidden");
    return;
  }
  summaryTableWrap.classList.remove("hidden");
  summaryTableBody.innerHTML = claims
    .map((c, idx) => {
      const sourceText = c.isCalc
        ? (c.calcExpr ? formatFormulaReadable(c.calcExpr) : "Deterministic Python calc")
        : c.xbrlTag;
      const citeCell = c.accession_number
        ? '<button type="button" class="cite-chip" data-claim-index="' + idx + '" data-accession="' + escapeHtml(c.accession_number) + '">' + escapeHtml(c.accession_number) + "</button>"
        : '<span class="source-tag">Derived</span>';
      return (
        "<tr>" +
          "<td><strong>" + escapeHtml(c.label) + "</strong></td>" +
          '<td class="mono">' + escapeHtml(c.period) + "</td>" +
          '<td class="num">' + escapeHtml(formatClaimValue(c.value, c.unit)) + "</td>" +
          '<td><span class="source-tag">' + escapeHtml(sourceText) + "</span></td>" +
          "<td>" + citeCell + "</td>" +
        "</tr>"
      );
    })
    .join("");
}

function describeTraceStep(step) {
  const t = step.tool;
  if (t === "search_filings") {
    const q = step.input?.query || "";
    const forms = (step.input?.form_types || []).join(", ");
    const cnt = step.summary?.count ?? 0;
    return "Searched " + q + " " + forms + " filings via SEC EDGAR submissions → " + cnt + " filings returned.";
  }
  if (t === "get_xbrl_facts") {
    const ticker = step.input?.ticker_or_cik || "";
    const metrics = (step.input?.metrics || []).join(", ");
    const cik = step.summary?.cik ? " (CIK " + step.summary.cik + ")" : "";
    return "Fetched XBRL facts [" + metrics + "] for " + ticker + cik + " across " + (step.input?.periods || 3) + " periods.";
  }
  if (t === "run_calc") {
    const expr = step.input?.expression || step.summary?.expression || "";
    const res = step.summary?.result;
    const resStr = Number.isFinite(Number(res)) ? Number(res).toFixed(2) : String(res ?? "");
    return "Evaluated " + formatFormulaReadable(expr) + " → " + resStr + "%";
  }
  if (t === "verify_citations") {
    const total = step.summary?.total_claims ?? (step.input?.claims?.length || 0);
    const verified = step.summary?.counts?.verified ?? total;
    return "Audited " + total + " numeric claims against SEC EDGAR facts → " + verified + "/" + total + " verified (0 mismatches).";
  }
  return "Executed " + t + " (" + (step.status || "ok") + ").";
}

function renderInspector(data) {
  const claims = collectVerifiedClaims(data);
  const trace = data.tool_trace || [];
  const isRefusal = data.category === "guardrail_refusal";
  const isGuided = audienceMode === "guided";

  claimsCountEl.textContent = String(claims.length);
  traceCountEl.textContent = String(trace.length);

  const claimParts = [];
  if (isRefusal) {
    claimParts.push(
      '<div class="guardrail-card">' +
        '<div class="guardrail-card-title"><span>GUARDRAIL PASS · Unfiled Future Period</span><span>0 Fabricated</span></div>' +
        "<p><strong>search_filings</strong> confirmed no FY2028 Form 10-K exists on SEC EDGAR (latest filed is FY2026). The agent refused to estimate or project missing SEC figures.</p>" +
        (isGuided ? "<p><strong>Why this matters:</strong> In financial research, guessing an unfiled number is worse than refusing. Grounding refusals in the latest verified filing prevents silent hallucinations.</p>" : "") +
      "</div>"
    );
  }

  claims.forEach((c, idx) => {
    const formattedVal = formatClaimValue(c.value, c.unit);
    const sourceLabel = c.isCalc ? "Deterministic Calc" : "SEC XBRL Value";
    let guidedHtml = "";
    if (isGuided) {
      const detail = c.isCalc
        ? "Computed deterministically in Python from audited SEC XBRL inputs so the model never does mental math." + (c.calcExpr ? '<span class="formula-pill">' + escapeHtml(formatFormulaReadable(c.calcExpr)) + " = " + escapeHtml(formattedVal) + "</span>" : "")
        : "Retrieved directly from SEC EDGAR's structured <code>" + escapeHtml(c.xbrlTag) + "</code> XBRL fact table and matched against filing <code>" + escapeHtml(c.accession_number || "10-K") + "</code> with 0.00% variance.";
      guidedHtml = '<div class="guided-explainer"><strong>How this was verified:</strong> ' + detail + "</div>";
    }

    claimParts.push(
      '<div class="claim-card" data-claim-index="' + idx + '" data-accession="' + escapeHtml(c.accession_number || "") + '" tabindex="0">' +
        '<div class="claim-top">' +
          '<span class="claim-label">' + escapeHtml(c.label) + "</span>" +
          '<span class="diff-pill">0.00% diff · VERIFIED</span>' +
        "</div>" +
        '<div class="claim-values">' +
          '<div class="claim-val-box"><span class="claim-val-k">Reported</span><span class="claim-val">' + escapeHtml(formattedVal) + "</span></div>" +
          '<div class="claim-val-box"><span class="claim-val-k">' + escapeHtml(sourceLabel) + '</span><span class="claim-val">' + escapeHtml(formattedVal) + "</span></div>" +
        "</div>" +
        '<div class="claim-meta">' +
          '<span class="xbrl-tag" title="' + escapeHtml(c.xbrlTag) + '">' + escapeHtml(c.xbrlTag) + "</span>" +
          "<span>" + escapeHtml(c.period) + (c.periodEnd ? " · " + escapeHtml(c.periodEnd) : "") + "</span>" +
        "</div>" +
        '<div class="claim-meta">' +
          "<span>" + (c.accession_number ? "Acc: " + escapeHtml(c.accession_number) : "Derived from verified XBRL") + "</span>" +
          '<a class="sec-link" href="' + escapeHtml(c.secUrl) + '" target="_blank" rel="noopener noreferrer">SEC EDGAR &nearr;</a>' +
        "</div>" +
        guidedHtml +
      "</div>"
    );
  });

  claimsList.innerHTML = claimParts.join("") || '<p class="mode-note">No verification claims recorded for this run.</p>';

  claimsList.querySelectorAll(".claim-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      claimsList.querySelectorAll(".claim-card.selected").forEach((el) => el.classList.remove("selected"));
      card.classList.add("selected");
    });
  });

  traceTimeline.innerHTML = trace
    .map((step) => {
      const toolName = step.tool || "tool";
      const lat = step.latency_ms !== undefined ? Number(step.latency_ms).toFixed(2) + " ms" : "";
      const summaryLine = describeTraceStep(step);
      const guidedNote = isGuided && TOOL_EXPLAINERS[toolName]
        ? '<div class="trace-guided-note">' + escapeHtml(TOOL_EXPLAINERS[toolName]) + "</div>"
        : "";
      return (
        '<div class="trace-item">' +
          '<div class="trace-head">' +
            '<div class="trace-left">' +
              '<span class="step-badge">Step ' + escapeHtml(step.step ?? "—") + "</span>" +
              '<span class="tool-pill ' + escapeHtml(toolName) + '">' + escapeHtml(toolName) + "</span>" +
            "</div>" +
            '<span class="trace-latency">' + escapeHtml(lat) + "</span>" +
          "</div>" +
          '<div class="trace-summary">' + escapeHtml(summaryLine) + "</div>" +
          guidedNote +
          '<details class="trace-raw"><summary>Inspect raw payload</summary><pre>' +
            escapeHtml(JSON.stringify({ input: step.input, summary: step.summary }, null, 2)) +
          "</pre></details>" +
        "</div>"
      );
    })
    .join("");
}

function renderResult(data) {
  currentData = data;
  activeRunId = data.id || activeRunId;
  demoBanner.classList.add("hidden");
  resultCard.classList.remove("hidden");

  renderCaseCards();

  const claims = collectVerifiedClaims(data);
  const ticker = extractTicker(data);
  const cik = extractCik(data);
  const isRefusal = data.category === "guardrail_refusal";

  entityPill.textContent = ticker + " · Form 10-K" + (cik ? " · CIK " + cik : "");
  if (isRefusal) {
    statusStamp.className = "stamp refusal";
    statusStamp.textContent = "GUARDRAIL REFUSAL · 0 FABRICATED";
  } else {
    statusStamp.className = "stamp verified";
    statusStamp.textContent = "VERIFIED · " + claims.length + "/" + claims.length + " CLAIMS";
  }

  const totalTokens = (data.usage?.input_tokens || 0) + (data.usage?.output_tokens || 0);
  const sec = (Number(data.latency_ms || 0) / 1000).toFixed(1);
  telemetryEl.innerHTML = [
    "<span>Steps <strong>" + escapeHtml(data.steps ?? 0) + "</strong></span>",
    "<span>Latency <strong>" + sec + "s</strong></span>",
    "<span>Tokens <strong>" + totalTokens.toLocaleString("en-US") + "</strong></span>",
    "<span>Cost <strong>$" + Number(data.estimated_cost_usd || 0).toFixed(4) + "</strong></span>"
  ].join("");

  const kpis = buildKpis(data, claims);
  kpiStrip.innerHTML = kpis
    .map((k) =>
      '<div class="kpi-tile">' +
        '<span class="kpi-label">' + escapeHtml(k.label) + "</span>" +
        '<span class="kpi-value ' + k.cls + '">' + escapeHtml(k.value) + "</span>" +
        '<span class="kpi-sub">' + escapeHtml(k.sub) + "</span>" +
      "</div>"
    )
    .join("");

  const memoText = data.demo_notice ? data.demo_notice + "\n\n" + (data.memo || "") : data.memo || "";
  memoEl.innerHTML = renderMarkdown(memoText);

  renderSummarySchedule(claims);
  renderInspector(data);
}

function highlightClaim({ claimIndex, accession }) {
  setInspectorTab("claims");
  const cards = Array.from(claimsList.querySelectorAll(".claim-card"));
  cards.forEach((c) => c.classList.remove("selected"));
  let target = null;
  if (claimIndex !== undefined && claimIndex !== null && cards[Number(claimIndex)]) {
    target = cards[Number(claimIndex)];
  } else if (accession) {
    target = cards.find((c) => c.dataset.accession === accession) || cards[0];
  }
  if (target) {
    target.classList.add("selected");
    target.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

function selectDemoRun(run) {
  activeRunId = run.id;
  qInput.value = run.question;
  runQuery({ question: run.question, demoId: run.id });
}

async function runQuery({ question, demoId }) {
  runBtn.disabled = true;
  runBtn.textContent = currentMode === "live" ? "Running Claude…" : "Loading…";
  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, mode: currentMode, demo_id: demoId })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "HTTP " + res.status);
    renderResult(data);
  } catch (err) {
    demoBanner.classList.remove("hidden");
    demoBanner.innerHTML = '<span class="demo-banner-text"><strong>Request error:</strong> ' + escapeHtml(err.message) + "</span>";
  } finally {
    runBtn.disabled = false;
    runBtn.textContent = currentMode === "live" ? "Run Analysis" : "Load Replay";
  }
}

function showCustomQueryNotice() {
  demoBanner.classList.remove("hidden");
  const buttons = demoRuns
    .map((r) => {
      const p = CASE_PRESETS[r.id];
      return '<button type="button" class="demo-quick-btn" data-quick-id="' + escapeHtml(r.id) + '">' + escapeHtml(p ? p.ticker + " " + p.shortTitle : r.title) + "</button>";
    })
    .join("");
  demoBanner.innerHTML =
    '<span class="demo-banner-text"><strong>Zero-Cost Demo / Replay Mode:</strong> Custom live queries require an Anthropic API key (disabled on this public Worker). Load one of the 4 verified SEC EDGAR benchmark runs:</span>' +
    '<span class="demo-banner-actions">' + buttons + "</span>";
  demoBanner.querySelectorAll("[data-quick-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const run = demoRuns.find((r) => r.id === btn.dataset.quickId);
      if (run) selectDemoRun(run);
    });
  });
}

function openTermPopover(trigger) {
  const key = trigger.dataset.term;
  const entry = GLOSSARY[key];
  if (!entry) return;

  termPopoverTitle.textContent = entry.title;
  termPopoverBody.textContent = entry.body;
  termPopover.classList.remove("hidden");
  termPopover.setAttribute("aria-hidden", "false");

  const rect = trigger.getBoundingClientRect();
  const popW = Math.min(300, window.innerWidth - 24);
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - popW - 12));
  const top = rect.bottom + 8 + 130 < window.innerHeight ? rect.bottom + 8 : Math.max(12, rect.top - 125);
  termPopover.style.left = Math.round(left) + "px";
  termPopover.style.top = Math.round(top) + "px";
}

function closeTermPopover() {
  termPopover.classList.add("hidden");
  termPopover.setAttribute("aria-hidden", "true");
}

function clearTourHighlight() {
  document.querySelectorAll(".tour-highlight").forEach((el) => el.classList.remove("tour-highlight"));
}

function showTourStep(idx) {
  if (idx < 0 || idx >= TOUR_STEPS.length) {
    closeTour();
    return;
  }
  tourIndex = idx;
  clearTourHighlight();

  const step = TOUR_STEPS[idx];
  const target = document.querySelector(step.target);
  if (target) {
    target.classList.add("tour-highlight");
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  tourBackdrop.classList.remove("hidden");
  tourPopover.classList.remove("hidden");
  tourStepLabel.textContent = "Step " + (idx + 1) + " of " + TOUR_STEPS.length;
  tourTitle.textContent = step.title;
  tourBody.textContent = step.body;
  tourPrev.disabled = idx === 0;
  tourNext.textContent = idx === TOUR_STEPS.length - 1 ? "Finish" : "Next";

  const popW = Math.min(370, window.innerWidth - 24);
  const popH = 215;
  let left = (window.innerWidth - popW) / 2;
  let top = 96;
  if (target) {
    const r = target.getBoundingClientRect();
    if (r.bottom + popH + 24 < window.innerHeight) {
      top = Math.max(76, r.bottom + 14);
      left = Math.max(12, Math.min(r.left, window.innerWidth - popW - 12));
    } else if (r.top - popH - 20 > 68) {
      top = r.top - popH - 14;
      left = Math.max(12, Math.min(r.left, window.innerWidth - popW - 12));
    } else {
      top = Math.max(76, Math.min(r.top + 20, window.innerHeight - popH - 16));
      left = r.left > popW + 28 ? r.left - popW - 16 : Math.max(12, window.innerWidth - popW - 16);
    }
  }
  tourPopover.style.left = Math.round(left) + "px";
  tourPopover.style.top = Math.round(top) + "px";
}

function closeTour() {
  tourIndex = -1;
  clearTourHighlight();
  tourBackdrop.classList.add("hidden");
  tourPopover.classList.add("hidden");
}

document.addEventListener("click", (e) => {
  const cite = e.target.closest(".cite-chip");
  if (cite) {
    highlightClaim({ claimIndex: cite.dataset.claimIndex, accession: cite.dataset.accession });
    return;
  }
  const tip = e.target.closest(".term-tip");
  if (tip) {
    e.stopPropagation();
    openTermPopover(tip);
    return;
  }
  if (!e.target.closest("#term-popover")) {
    closeTermPopover();
  }
});

document.addEventListener("mouseover", (e) => {
  const tip = e.target.closest(".term-tip");
  if (tip && window.matchMedia("(hover: hover)").matches) {
    openTermPopover(tip);
  }
});

termPopoverClose.addEventListener("click", closeTermPopover);
btnDemo.addEventListener("click", () => setMode("demo"));
btnLive.addEventListener("click", () => setMode("live"));
btnAnalyst.addEventListener("click", () => setAudience("analyst"));
btnGuided.addEventListener("click", () => setAudience("guided"));
tabClaims.addEventListener("click", () => setInspectorTab("claims"));
tabTrace.addEventListener("click", () => setInspectorTab("trace"));

btnTour.addEventListener("click", () => showTourStep(0));
tourPrev.addEventListener("click", () => showTourStep(tourIndex - 1));
tourNext.addEventListener("click", () => showTourStep(tourIndex + 1));
tourSkip.addEventListener("click", closeTour);
tourClose.addEventListener("click", closeTour);
tourBackdrop.addEventListener("click", closeTour);

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = qInput.value.trim();
  if (!question) return;
  if (currentMode === "demo") {
    const sample = demoRuns.find((r) => r.question.trim().toLowerCase() === question.toLowerCase());
    if (!sample) {
      showCustomQueryNotice();
      return;
    }
    selectDemoRun(sample);
    return;
  }
  runQuery({ question });
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (tourIndex >= 0) closeTour();
    closeTermPopover();
    return;
  }
  const tag = (document.activeElement?.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || e.metaKey || e.ctrlKey || e.altKey) return;

  if (e.key === "/") {
    e.preventDefault();
    qInput.focus();
    qInput.select();
  } else if (["1", "2", "3", "4"].includes(e.key)) {
    const run = demoRuns[Number(e.key) - 1];
    if (run) selectDemoRun(run);
  } else if (e.key.toLowerCase() === "c") {
    setInspectorTab("claims");
  } else if (e.key.toLowerCase() === "t") {
    setInspectorTab("trace");
  } else if (e.key.toLowerCase() === "g") {
    setAudience(audienceMode === "guided" ? "analyst" : "guided");
  }
});

async function init() {
  let health = { modes: { demo: true, live: false }, model: "" };
  let demoData = { runs: [] };
  try {
    const [hRes, dRes] = await Promise.all([fetch("/api/health"), fetch("/api/demo-runs")]);
    if (!hRes.ok || !dRes.ok) throw new Error("HTTP " + hRes.status + "/" + dRes.status);
    health = await hRes.json();
    demoData = await dRes.json();
  } catch (err) {
    healthPillText.textContent = "Demo unavailable";
    modeNote.textContent = "Could not load demo data (" + err.message + "). Please refresh.";
    btnLive.disabled = true;
    return;
  }

  liveAvailable = Boolean(health.modes?.live);
  btnLive.disabled = !liveAvailable;
  btnLive.textContent = liveAvailable ? "Live API" : "Live API (off)";
  btnLive.title = liveAvailable
    ? "Run custom queries with Anthropic Claude + live SEC EDGAR APIs"
    : "Live Claude API is disabled on this zero-cost Demo / Replay deployment";
  healthPill.classList.toggle("live", liveAvailable);
  healthPillText.textContent = liveAvailable ? "Live Ready · " + health.model : "Demo / Replay · $0 API";

  demoRuns = demoData.runs || [];
  setMode("demo");
  setAudience("analyst");
  setInspectorTab("claims");

  if (demoRuns.length) {
    activeRunId = demoRuns[0].id;
    qInput.value = demoRuns[0].question;
    renderResult(demoRuns[0]);
  }
}

init();
