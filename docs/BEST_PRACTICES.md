# Applied AI Best Practices: Grounding, Evals, Cost & Guardrails

**Project:** `edgar-research-agent` · **Author:** Chafic Charafeddine (`ccharafeddine`)

This one-page note summarizes the concrete engineering practices that made a multi-step SEC EDGAR financial research agent reliable, auditable, and cost-effective—backed strictly by measurements from this repository.

---

## 1. Grounding & Deterministic Citation Verification

LLMs should synthesize and reason over filings, never recall financial figures from pretraining weights or perform mental arithmetic.

- **Authoritative structured facts first:** Pull numeric metrics from SEC EDGAR's XBRL Company Facts API (`get_xbrl_facts`) with explicit `us-gaap` / `ifrs-full` / `dei` tag aliases, fiscal period end dates, units, and 18-digit SEC accession numbers—falling back to HTML narrative extraction only for qualitative sections (Item 1A, Item 7, S-1 Use of Proceeds).
- **AST-safe financial math:** Every growth rate, margin, and ratio goes through `run_calc`, an AST-validated evaluator that blocks imports, attribute traversal, lambdas, and unbounded exponents (`tests/test_tools.py`).
- **Run-scoped evidence binding:** Every tool result is recorded in an in-memory `EvidenceStore`. Before emitting a memo, the agent calls `verify_citations` (Python) or `verify_financial_claim` (TypeScript MCP/Web) to validate each numeric claim against live tool outputs with explicit unit-scale normalization and tolerance—returning `verified`, `mismatch`, or `unverified`.

---

## 2. Evaluation Design: Dual-Mode Harness & Catching Real Failures

An eval harness is only useful if it runs cheaply in CI *and* catches real failure modes live.

- **Deterministic replay for CI (`$0.00`):** All 36 cases run in `--mode replay` inside GitHub Actions (`5.4 ms` mean latency, `36/36` pass), verifying tool contracts, numeric/citation graders, and refusal logic on every commit without API keys or SEC network flakiness.
- **Live suite + LLM-as-judge:** The same 36 cases run live against SEC EDGAR and `claude-sonnet-5-6`, graded by deterministic numeric/accession checks plus a `claude-haiku-5-5` rubric judge (`36/36` pass, `4.03 / 5.0` mean judge, `$3.02` total / `$0.0838` per case).
- **Real failure caught & fixed:** On the first live pass, **2 of 29 cases failed** (`sec-02` Microsoft Item 1A and `sec-07` Blue Water S-1/A Use of Proceeds) because single-match regexes hit short Table-of-Contents lines instead of body prose, causing repeated retries until hitting the per-run cost cap. Scoring candidate matches by surrounding prose density vs. TOC markers lifted the suite from **93.1% (27/29) to 100.0% (36/36)**.

---

## 3. Cost & Latency Engineering

Multi-step tool-use loops pay repeatedly for system prompts, tool schemas, and large filing excerpts unless budgeted intentionally.

| Optimization | AAPL FY2026 10-K Smoke Run (11/11 citations verified) |
|---|---|
| Baseline (uncached, large section excerpts) | **`$0.5445`** · **`37.8 s`** |
| + Anthropic ephemeral prompt caching + `max_chars=6000` + `EvidenceStore` fix | **`$0.0772`** (**-85.8% cost**) · **`21.0 s`** (**-44.4% latency**) |

- **Cache static prefixes:** Marking the system prompt and final tool definition with `cache_control: { type: "ephemeral" }` keeps multi-turn tool loops cheap (live TypeScript web demo 3-step XBRL queries run in `8.6–9.0 s` for `$0.027–$0.029`).
- **Right-size narrative payloads:** Capping `fetch_filing_section` at `6,000` characters by default preserves analytical signal while preventing token blowups on 100-page 10-Ks.

---

## 4. Production Guardrails

- **Prompt-injection fencing:** Raw SEC HTML/narrative text is untrusted external content; every extracted excerpt is wrapped in `<untrusted_filing_text>` markers with system instructions to treat it strictly as data.
- **Hard runtime bounds:** Enforced tool allowlist, max steps (`12` Python / `6` Web Demo), max tool calls (`24`), and USD cost budget caps (`$0.50` CLI / `$0.25` Web Demo) prevent runaway loops.
- **Explicit refusal on unfiled data:** All `6/6` `guardrail_refusal` cases (e.g., Apple FY2028 revenue or nonexistent filings) refuse without fabricating figures (`4.21 / 5.0` judge average).
- **Secret hygiene & abuse protection:** `ANTHROPIC_API_KEY` is entered via a masked `127.0.0.1` form into a gitignored `.env`, never echoed to logs or browser responses, and live web endpoints enforce per-IP sliding-window rate limiting (`429` on overflow).
