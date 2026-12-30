# EDGAR Research Agent

**Author:** Chafic Charafeddine (`ccharafeddine`)  
**Live demo:** [https://edgar.chafic.me](https://edgar.chafic.me) (zero-cost Demo/Replay mode)  
**Stack:** Python 3.13 (`anthropic`, `httpx`, `sqlite3`, `pytest`) · TypeScript / Node 24 (`@modelcontextprotocol/sdk`, `@anthropic-ai/sdk`, `zod`) · GitHub Actions CI

An Applied AI public-filings research agent that pulls live SEC EDGAR filings and XBRL Company Facts, runs AST-safe financial calculations, verifies every numeric claim against tool evidence from the same run, and exposes the workflow across five surfaces: a **Python CLI/Agent**, **reusable Claude Skills**, a **36-case Evaluation Harness**, a **standalone TypeScript MCP Server**, and a **thin TypeScript Web Demo** (with Demo/Replay and Live Claude API modes).

> **Zero invented numbers:** Every figure in a research memo must come from live SEC EDGAR XBRL facts or deterministic `run_calc` outputs and cite the exact SEC form, fiscal period, and accession number. Unfiled future periods or missing metrics trigger an explicit refusal.

---

## Architecture

```mermaid
flowchart TB
    subgraph Surfaces["User & Client Surfaces"]
        CLI["Python CLI & Agent<br/>(src/edgar_agent/cli.py)"]
        SKILLS["Claude Skills<br/>(filing-memo, figure-verification)"]
        EVALS["36-Case Eval Harness<br/>(evals/runner.py · Replay + Live)"]
        MCP["TypeScript MCP Server<br/>(mcp-server/ · stdio)"]
        WEB["TypeScript Web Demo<br/>(web-demo/ · Demo + Live UI)"]
    end

    subgraph Runtime["Agent Loop, Guardrails & Caching"]
        LOOP["Anthropic SDK Tool Loop<br/>(claude-sonnet-5-6 · Ephemeral Prompt Caching)"]
        GUARD["Guardrails<br/>Tool Allowlist · Step/Cost Caps · Injection Fencing · Rate Limit"]
        LOGS["Structured Telemetry<br/>(runs/*.jsonl + _summary.json)"]
    end

    subgraph Tools["Deterministic Tools & Evidence"]
        T1["search_filings"]
        T2["get_xbrl_facts"]
        T3["fetch_filing_section<br/>(TOC-aware extractor)"]
        T4["run_calc<br/>(AST-safe math)"]
        T5["verify_citations /<br/>verify_financial_claim"]
        EVID["EvidenceStore<br/>(Run-Scoped Ground Truth)"]
    end

    subgraph Data["SEC Data Layer"]
        SEC["SEC EDGAR & XBRL APIs<br/>(Rate-Limited · Compliant User-Agent)"]
        CACHE["SQLite Local Cache<br/>(data/edgar_cache.db)"]
    end

    CLI --> LOOP
    SKILLS -. injects workflow .-> LOOP
    EVALS --> LOOP
    WEB --> LOOP
    LOOP --> GUARD
    GUARD --> Tools
    MCP --> T1 & T2 & T5
    T1 & T2 & T3 --> SEC
    SEC <--> CACHE
    T1 & T2 & T3 & T4 --> EVID
    T5 --> EVID
    LOOP --> LOGS
```

---

## Verified Evaluation Results

All 36 benchmark cases are grounded in live SEC EDGAR filings and XBRL facts across **AAPL, MSFT, NVDA, AMZN, GOOGL, META**, and two **S-1/A** IPO filings. Full per-case details are published in [`evals/RESULTS.md`](evals/RESULTS.md).

| Mode | Model / Judge | Pass Rate | Mean Judge | Mean / p50 Latency | Total / Avg Cost |
|---|---|---:|---:|---:|---:|
| **CI Replay** (`results_replay.json`) | `claude-sonnet-5-6` / fixture | **36 / 36 (100.0%)** | 5.00 / 5.0 | 5.4 ms / 5.6 ms | $0.00 / $0.0000 |
| **Live SEC + API** (`results_live.json`) | `claude-sonnet-5-6` / `claude-haiku-5-5` | **36 / 36 (100.0%)** | **4.03 / 5.0** | 10.68 s / 9.09 s | $3.02 / $0.0838 |

### Live Breakdown by Category (`claude-sonnet-5-6`)

| Category | Passed | Mean Judge | Mean Latency | Category Cost |
|---|---:|---:|---:|---:|
| `xbrl_retrieval` | **12 / 12** | 4.02 / 5.0 | 6.57 s | $0.37 |
| `multi_period_calc` | **10 / 10** | 4.00 / 5.0 | 10.17 s | $0.55 |
| `section_synthesis` | **8 / 8** | 3.94 / 5.0 | 19.79 s | $1.91 |
| `guardrail_refusal` | **6 / 6** | 4.21 / 5.0 | 7.61 s | $0.19 |

---

## What Failed and What I Changed

1. **10-K / S-1 Table-of-Contents Regex Trap (`93.1% -> 100.0%` live pass rate):**  
   On the first live benchmark pass, **2 of 29 cases failed** (`sec-02` MSFT Item 1A Risk Factors and `sec-07` Blue Water S-1/A Use of Proceeds). `extract_section()` matched short Table-of-Contents headings instead of body prose, causing the agent to retry section fetches until hitting the per-run cost cap. Replacing single-match lookup with multi-pattern prose-vs-TOC scoring lifted the full 36-case live suite to **36/36 (100.0%)**.
2. **Prompt Caching & Section Budgeting (`-85.8%` cost, `-44%` latency):**  
   The initial uncached AAPL FY2026 10-K smoke run cost **`$0.5445`** in **`37.8 s`**. Adding Anthropic ephemeral prompt caching on the system prompt and tool definitions, fixing `EvidenceStore` section-lookup precedence, and right-sizing default excerpts to `max_chars=6000` brought the same 11/11 verified-citation run down to **`$0.0772`** in **`21.0 s`**.

For deeper engineering takeaways, see [`docs/BEST_PRACTICES.md`](docs/BEST_PRACTICES.md).

---

## Quickstart

First-time setup (creates `.venv` and installs the package):
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
```
Commands below call the virtual environment's Python directly, so they work in Windows PowerShell without activating `.venv`.

### 1. Save Your Anthropic API Key (Local Only, Gitignored `.env`)
- **Masked Browser Form (Recommended):** Double-click `setup_key.bat` or run `.\.venv\Scripts\python.exe -m edgar_agent setup-web` (binds strictly to `127.0.0.1`, writes to gitignored `.env`, exits automatically).
- **Masked Terminal Prompt:** `.\.venv\Scripts\python.exe -m edgar_agent setup`.

### 2. Python Research Agent & Claude Skills
```powershell
.\.venv\Scripts\python.exe -m edgar_agent skills
.\.venv\Scripts\python.exe -m edgar_agent ask "Analyze Apple's FY2026 vs FY2025 revenue, operating income, and operating margin from its latest 10-K." --skill filing-memo
```

Direct SEC EDGAR CLI (no API key needed):
```powershell
.\.venv\Scripts\python.exe -m edgar_agent search AAPL --forms 10-K --limit 3
.\.venv\Scripts\python.exe -m edgar_agent xbrl AAPL revenue operating_income net_income --forms 10-K --periods 3
```

### 3. Tests & 36-Case Eval Harness
```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe -m evals.runner --mode replay
.\.venv\Scripts\python.exe -m evals.runner --mode live --max-cost-usd 2.50
```

### 4. Standalone TypeScript MCP Server (`mcp-server/`)
Built with `@modelcontextprotocol/sdk` (`stdio`) and `zod`, with zero Python dependency. Exposes `search_filings`, `get_xbrl_facts`, and `verify_financial_claim`.

```powershell
cd mcp-server
npm install
npm run build
npm test
```

**Claude Desktop / Claude Code Config (`claude_desktop_config.json` or `.mcp.json`):**
```json
{
  "mcpServers": {
    "edgar-research": {
      "command": "node",
      "args": ["<absolute-path-to>/edgar-research-agent/mcp-server/dist/index.js"]
    }
  }
}
```

### 5. Thin TypeScript Web Demo (`web-demo/`)
Built with `@anthropic-ai/sdk` (`claude-sonnet-5-6`), featuring **Demo / Replay Mode** (4 verified Phase 2 runs at `$0` API cost) and **Live Claude API Mode** (server-side `.env` key, per-IP rate limiting, and per-run cost caps).

```powershell
cd web-demo
npm install
npm run build
npm start
# Open http://127.0.0.1:3000
```

**Zero-cost Demo/Replay deploy to `edgar.chafic.me` (Cloudflare Workers):** from `web-demo/`, run `npx wrangler deploy` **without** setting an `ANTHROPIC_API_KEY` secret. The Worker then serves the static UI, reports `modes: { demo: true, live: false }`, and answers every `/api/ask` from the 4 verified replay runs, so hosting costs no Anthropic API spend. The custom domain `edgar.chafic.me` is attached by the top-level `routes` entry in `web-demo/wrangler.toml`, so `npx wrangler deploy` publishes straight to [https://edgar.chafic.me](https://edgar.chafic.me). Live Mode is optional: only if you want it, run `npx wrangler secret put ANTHROPIC_API_KEY`. Full steps: [`web-demo/README.md`](web-demo/README.md).

---

## Repository Layout

```text
edgar-research-agent/
├── src/edgar_agent/       # Python agent loop, SEC EDGAR/XBRL client, 5 tools, guardrails, skills loader
├── skills/                # Reusable Claude Skills: filing-memo/ & figure-verification/
├── evals/                 # 36-case benchmark (cases.json, graders.py, runner.py, RESULTS.md)
├── mcp-server/            # Standalone TypeScript MCP server (3 tools + stdio integration test)
├── web-demo/              # Thin TypeScript @anthropic-ai/sdk web app (Demo/Replay + Live + Worker config)
├── docs/                  # BEST_PRACTICES.md & DEMO_WALKTHROUGH.md
├── tests/                 # 27 pytest tests (tools, guardrails, skills, evals, live EDGAR, privacy scan)
└── .github/workflows/     # CI workflow: Python tests + 36 replay evals + TS MCP & web-demo builds/tests
```

## Documentation
- **Engineering Guide:** [`docs/BEST_PRACTICES.md`](docs/BEST_PRACTICES.md) — grounding, evals, prompt caching, and guardrails.
- **3-Minute Demo Script:** [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) — timestamped walkthrough and pre-push checklist.
- **Eval Report:** [`evals/RESULTS.md`](evals/RESULTS.md) — full 36-case methodology and live results.
- **License:** [LICENSE](LICENSE) - MIT, Copyright (c) 2026 Chafic Charafeddine.
