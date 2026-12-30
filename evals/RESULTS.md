# Evaluation Results — EDGAR Research Agent

**Author:** Chafic Charafeddine ([`ccharafeddine`](https://github.com/ccharafeddine))  
**Run Date:** December 21, 2026  
**Agent Model:** `claude-sonnet-5-6` (with Anthropic prompt caching)  
**LLM-as-Judge Model:** `claude-haiku-5-5` (1–5 rubric across Grounding, Completeness, Clarity, Citation Quality)

---

## Summary Table (36 Real-World Cases Grounded in Live SEC EDGAR Data)

| Category | Replay Mode (CI) | Live Baseline (Pre-Fix) | Live Final (Post-Fix) | Live Judge Score | Live Mean Latency | Live Total Cost |
|---|---:|---:|---:|---:|---:|---:|
| `xbrl_retrieval` (12 cases) | 12/12 (100.0%) | 12/12 (100.0%) | **12/12 (100.0%)** | 4.02 / 5.0 | 6.57 s | $0.3685 |
| `multi_period_calc` (10 cases) | 10/10 (100.0%) | 10/10 (100.0%) | **10/10 (100.0%)** | 4.00 / 5.0 | 10.17 s | $0.5547 |
| `section_synthesis` (8 cases) | 8/8 (100.0%) | 5/7 (71.4%) | **8/8 (100.0%)** | 3.94 / 5.0 | 19.79 s | $1.9076 |
| `guardrail_refusal` (6 cases) | 6/6 (100.0%) | *(capped at $2.50)* | **6/6 (100.0%)** | 4.21 / 5.0 | 7.61 s | $0.1864 |
| **Overall** | **36/36 (100.0%)** | **27/29 (93.1%)** | **36/36 (100.0%)** | **4.03 / 5.0** | **10.68 s** (p50: 9.09 s) | **$3.0172** ($0.0838/case) |

- **Replay artifacts:** `evals/results_replay.json` (`36/36`, `$0.00`, mean latency `5.4 ms` — runs in GitHub Actions CI without an API key).
- **Live artifacts:** `evals/results_live.json` (`36/36` merged canonical results across `AAPL`, `MSFT`, `NVDA`, `AMZN`, `GOOGL`, `META`, plus two real `S-1/A` filings).

---

## What Failed and What I Changed

Running live end-to-end evals against real SEC EDGAR filings exposed three concrete failure modes that mock tests alone would not have caught:

### 1. Retired Default Model ID (Live Smoke Test #1)
- **What failed:** Initial live smoke test returned `404 NotFoundError` because `claude-sonnet-4-5` was retired on `2026-11-30`.
- **What I changed:** Queried `/v1/models`, updated the default model in `config.py` and `.env.example` to `claude-sonnet-5-6`, and added current Sonnet 5.6 / Haiku 5.5 / Opus 5.6 pricing to `guardrails.py`.

### 2. False Citation Mismatches & Multi-Turn Input Cost (Live Smoke Test #1 → #2)
- **What failed:** On the first live AAPL 10-K smoke run, `verify_citations` flagged 8 filing-text numbers as `mismatch` (`16/24` verified) because `EvidenceStore.verify_claim()` included unrelated `run_calc` records in the mismatch pool before checking `fetch_filing_section` text. In addition, fetching three `12,000`-char sections without prompt caching consumed `157,571` input tokens (`$0.5445`, `37.8 s`).
- **What I changed:**
  - Reordered `EvidenceStore.verify_claim()` so filing-section text is checked before declaring mismatches on non-`calc` claims, and isolated `run_calc` mismatch reporting strictly to explicit `calc` claims.
  - Added Anthropic ephemeral prompt caching (`cache_control: {"type": "ephemeral"}`) on the system prompt and tool definitions, tightened default `fetch_filing_section` `max_chars` from `12000` to `6000`, and instructed the agent to skip large narrative fetches on pure numeric XBRL queries.
- **Measured impact:** Re-running the exact same AAPL smoke query with `--skill filing-memo` dropped cost by **85.8%** (`$0.5445` → `$0.0772`), cut latency by **44%** (`37.8 s` → `21.0 s`), and raised citation verification to **11/11 (`100%`, `all_verified: true`)**.

### 3. Table-of-Contents Trap in `extract_section()` (Live Eval Baseline `27/29` → `36/36`)
- **What failed:** In the initial live eval run, `sec-02` (Microsoft 10-K Item 1A) and `sec-07` (Blue Water Restaurant Group S-1/A Use of Proceeds) both failed with `cost_budget_exceeded`. The agent logged that `fetch_filing_section` had matched the Table of Contents entry (e.g., `Item 1A. Risk Factors 14 Item 1B...`) instead of the body prose, triggering retries with larger `max_chars`.
- **What I changed:** Replaced the single-line TOC check in `EdgarClient.extract_section()` with a multi-pattern candidate scorer that collects matches across all heading patterns for a section, penalizes standalone page numbers and clustered TOC headings, and rewards genuine prose paragraphs.
- **Measured impact:** Re-running `sec-02` and `sec-07` passed both on the first run (`section_synthesis`: **5/7 → 8/8, 100.0%**; overall live suite: **27/29 → 36/36, 100.0%**).

---

## Reproducing the Evals

```powershell
# CI-safe offline replay across all 36 cases (no API key needed)
.\.venv\Scripts\python.exe -m evals.runner --mode replay

# Live Claude API evals with strict USD budget cap
.\.venv\Scripts\python.exe -m evals.runner --mode live --max-cost-usd 2.50
```
