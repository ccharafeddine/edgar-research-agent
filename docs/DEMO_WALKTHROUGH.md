# 3-Minute Demo Walkthrough Script & Pre-Push Checklist

**Project:** `edgar-research-agent` · **Presenter:** Chafic Charafeddine (`ccharafeddine`)

---

> All commands below are written for **Windows PowerShell 5.1** (one command per line; `&&` is not supported there).

## Timestamped 3-Minute Walkthrough Script

### 0:00 – 0:30 · Problem & Architecture Overview
**On screen:** Open `README.md` scrolled to the Mermaid architecture diagram.  
**Say:**  
"Hi, I'm Chafic Charafeddine. I built **EDGAR Research Agent** to solve a real problem in public-markets and IPO research: LLMs are great at synthesizing 10-Ks and S-1s, but they can't be trusted to recall numbers from memory or do mental math. This repo pairs Claude Sonnet with live SEC EDGAR and XBRL APIs, an AST-safe calculator, and a deterministic citation verifier—exposed across a Python CLI, two Claude Skills, a 36-case eval harness, a standalone TypeScript MCP server, and a TypeScript web demo."

### 0:30 – 1:15 · Live Python Agent + Claude Skill (`filing-memo`)
**On screen:** Terminal in the repository root folder (`edgar-research-agent`). Run:
```powershell
.\.venv\Scripts\python.exe -m edgar_agent ask "Analyze Apple's FY2026 vs FY2025 revenue, operating income, and operating margin from its latest 10-K." --skill filing-memo
```
**Say:**  
"Here I'm running the Python agent with my `filing-memo` Claude Skill. Watch the tool trace: it pulls Apple's latest 10-K metadata and XBRL facts from SEC EDGAR, computes YoY growth and operating margin inside `run_calc`, and calls `verify_citations` to check every number against the run's EvidenceStore before printing the memo. Every figure cites the exact SEC accession number—and with Anthropic ephemeral prompt caching, this full run costs about eight cents."

### 1:15 – 2:00 · 36-Case Eval Harness & Real Failure Caught
**On screen:** Open `evals/RESULTS.md` and run the instant CI replay check:
```powershell
.\.venv\Scripts\python.exe -m evals.runner --mode replay
```
**Say:**  
"To prove reliability beyond a single demo, I built a 36-case eval harness across Apple, Microsoft, Nvidia, Amazon, Alphabet, Meta, and two S-1/A IPO filings—covering XBRL retrieval, multi-period math, narrative synthesis, and refusing unfiled future periods. Replay mode runs all 36 cases in milliseconds at zero cost in GitHub Actions CI. Live mode hit 36 out of 36 with a 4.03 out of 5 Haiku judge average—and it actually caught a real bug on the first pass, where Table-of-Contents lines tricked my section extractor on Microsoft Item 1A and an S-1 Use of Proceeds. Scoring prose density lifted live accuracy from 93% to 100%."

### 2:00 – 2:40 · TypeScript MCP Server & Web Demo
**On screen:** Run the MCP stdio test, then open `http://127.0.0.1:3000` in the browser:
```powershell
cd mcp-server
npm test
cd ..\web-demo
npm start
```
**Say:**  
"On the TypeScript side, `mcp-server` wraps three core SEC tools—search, XBRL facts, and claim verification—over stdio with zero Python dependency so Claude Desktop or Claude Code can call them directly. And here's the thin TypeScript web demo built with `@anthropic-ai/sdk`: reviewers can browse four verified replay runs at zero cost—including a guardrail refusal—or switch to Live Mode to run custom SEC queries with verification badges, tool traces, and per-IP rate limiting."

### 2:40 – 3:00 · Guardrails & Wrap-Up
**On screen:** Briefly show `docs/BEST_PRACTICES.md`.  
**Say:**  
"Everything is wrapped with prompt-injection fencing for raw filing HTML, tool allowlists, step and dollar caps, and a privacy/CI suite that runs cleanly on every push. Thanks for watching."

---

## Pre-Recording & GitHub Push Checklist

### Before Recording
- [ ] Confirm `.env` is present (never open `.env` on screen).
- [ ] Clear terminal scrollback and set font size to 14–16 pt for readability.
- [ ] Start `web-demo` (`cd web-demo`, then `npm start`) in a second terminal so `http://127.0.0.1:3000` loads immediately.

### Before Pushing to GitHub (`ccharafeddine`)
- [ ] Run full Python tests & privacy scan: `.\.venv\Scripts\pytest.exe -v`
- [ ] Run replay evals: `.\.venv\Scripts\python.exe -m evals.runner --mode replay`
- [ ] Run TypeScript tests: `cd mcp-server; npm test` and `cd ..\web-demo; npm test`
- [ ] Verify `.env`, `node_modules/`, `dist/`, and `.venv/` are excluded: `git status --short`
- [ ] Verify local git identity: `git config --local --list` (`Chafic Charafeddine <ccharafeddine@protonmail.com>`)
- [ ] Stage, commit, and push to your `ccharafeddine` GitHub repository:
```powershell
git add .
git commit -m "feat: SEC EDGAR research agent (Python CLI, Skills, 36-case evals, TS MCP server & web demo)"
git remote add origin https://github.com/ccharafeddine/edgar-research-agent.git
git push -u origin main
```
