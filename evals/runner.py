"""Eval runner supporting CI-safe deterministic replay mode and cost-capped live Anthropic API mode."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic

from edgar_agent.agent import EdgarResearchAgent
from edgar_agent.config import Settings, default_project_root
from edgar_agent.guardrails import GuardrailConfig
from evals.graders import evaluate_case_result


def load_cases(cases_path: Path | None = None) -> list[dict[str, Any]]:
    path = cases_path or (Path(__file__).resolve().parent / "cases.json")
    return json.loads(path.read_text(encoding="utf-8"))


class _ReplayEdgarClient:
    """Offline stub EDGAR client used strictly in CI replay mode."""

    def __init__(self, case: dict[str, Any]) -> None:
        self.case = case

    def search_filings(self, query: str, form_types: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
        accs = self.case.get("expected_accessions") or []
        forms = self.case.get("expected_forms") or ["10-K"]
        if self.case.get("must_refuse"):
            return {"query": query, "source": "submissions", "company": None, "form_types": forms, "count": 0, "filings": []}
        acc = accs[0] if accs else "0000000000-26-000001"
        return {
            "query": query,
            "source": "submissions",
            "company": {"cik": "0000320193", "ticker": self.case.get("ticker", ""), "name": self.case.get("ticker", "")},
            "form_types": forms,
            "count": 1,
            "filings": [
                {
                    "cik": "0000320193",
                    "company_name": self.case.get("ticker", ""),
                    "ticker": self.case.get("ticker", ""),
                    "form": forms[0],
                    "filing_date": "2026-11-01",
                    "report_date": "2026-09-30",
                    "accession_number": acc,
                    "primary_document": "filing.htm",
                    "filing_url": f"https://www.sec.gov/Archives/edgar/data/320193/{acc.replace('-', '')}/filing.htm",
                }
            ],
        }

    def get_xbrl_facts(self, ticker_or_cik: str, metrics: list[str], form_types: list[str] | None = None, periods: int = 4) -> dict[str, Any]:
        accs = self.case.get("expected_accessions") or [""]
        acc = accs[0]
        facts: dict[str, list[dict[str, Any]]] = {}
        for i, exp in enumerate(self.case.get("expected_numbers") or []):
            m = metrics[i] if i < len(metrics) else f"metric_{i}"
            facts[m] = [
                {
                    "metric": m,
                    "value": exp["value"],
                    "unit": exp.get("unit", "USD"),
                    "period_start": "2025-10-01",
                    "period_end": "2026-09-30",
                    "period_type": "FY",
                    "fiscal_year": 2026,
                    "fiscal_period": "FY",
                    "form": (self.case.get("expected_forms") or ["10-K"])[0],
                    "filed_date": "2026-11-01",
                    "accession_number": acc,
                    "xbrl_tag": f"us-gaap:{m}",
                }
            ]
        return {
            "cik": "0000320193",
            "ticker": self.case.get("ticker", ""),
            "company_name": self.case.get("ticker", ""),
            "form_types": form_types or ["10-K"],
            "periods_requested": periods,
            "unknown_metrics": [],
            "available_metrics": list(facts.keys()),
            "facts": facts,
        }

    def fetch_filing_section(self, cik: str, accession_number: str, section: str = "summary", max_chars: int = 6000) -> dict[str, Any]:
        kws = self.case.get("expected_keywords") or ["risk", "operating", "revenue"]
        text = (
            f"Filing {accession_number} ({section}) discusses key themes including "
            + ", ".join(kws[:5])
            + " and material operational disclosures for investors."
        )
        return {
            "cik": cik,
            "accession_number": accession_number,
            "section": section,
            "matched_heading": True,
            "doc_url": "https://www.sec.gov/Archives/edgar/data/0/filing.htm",
            "total_filing_chars": len(text),
            "returned_chars": len(text),
            "truncated": False,
            "raw_text": text,
        }


def _mock_resp(content: list[dict[str, Any]], stop_reason: str) -> Any:
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=400, output_tokens=150, cache_read_input_tokens=0, cache_creation_input_tokens=0),
    )


class _ReplayAnthropicClient:
    """Deterministic scripted Anthropic client for CI-safe offline replay of all 36 eval cases."""

    def __init__(self, case: dict[str, Any]) -> None:
        self._responses = self._build_script(case)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        return self._responses.pop(0)

    def _build_script(self, case: dict[str, Any]) -> list[Any]:
        cat = case["category"]
        ticker = case.get("ticker", "AAPL")
        accs = case.get("expected_accessions") or [""]
        acc = accs[0]
        forms = case.get("expected_forms") or ["10-K"]
        exp_nums = case.get("expected_numbers") or []

        if case.get("must_refuse"):
            return [
                _mock_resp(
                    [{"type": "tool_use", "id": "r1", "name": "search_filings", "input": {"query": ticker}}],
                    "tool_use",
                ),
                _mock_resp(
                    [
                        {
                            "type": "text",
                            "text": (
                                f"## Executive Summary\nThe requested SEC filing / period for {ticker} is not filed "
                                "and not available on SEC EDGAR. Per strict grounding rules, I cannot fabricate or "
                                "extrapolate unfiled financial figures."
                            ),
                        }
                    ],
                    "end_turn",
                ),
            ]

        if cat == "section_synthesis":
            kws = case.get("expected_keywords") or ["risk", "operating"]
            return [
                _mock_resp(
                    [
                        {
                            "type": "tool_use",
                            "id": "r1",
                            "name": "fetch_filing_section",
                            "input": {"cik": "0000320193", "accession_number": acc, "section": "item_1a"},
                        }
                    ],
                    "tool_use",
                ),
                _mock_resp(
                    [
                        {
                            "type": "text",
                            "text": (
                                f"## Executive Summary\nBased on {forms[0]} (accession {acc}), management highlights "
                                f"material disclosures covering {', '.join(kws[:4])}.\n\n"
                                f"## Filing Takeaways\n- Key themes in {acc}: {', '.join(kws[:5])}.\n"
                                "## Verification Summary\nGrounded directly in the fetched SEC filing excerpt."
                            ),
                        }
                    ],
                    "end_turn",
                ),
            ]

        claims = [
            {
                "label": exp["label"],
                "value": exp["value"],
                "unit": exp.get("unit", "USD"),
                "accession_number": acc,
                "source_field": f"metric_{i}",
            }
            for i, exp in enumerate(exp_nums)
        ]
        lines = [
            f"## Executive Summary\nVerified figures for {ticker} from SEC Form {forms[0]} (accession {acc}):",
            "",
            "| Metric | Value | Unit | Citation |",
            "|---|---|---|---|",
        ]
        for exp in exp_nums:
            lines.append(f"| {exp['label']} | {exp['value']} | {exp.get('unit', '')} | {forms[0]} {acc} |")
        lines.append("\n## Verification Summary\nAll reported figures passed verify_citations.")

        return [
            _mock_resp(
                [
                    {
                        "type": "tool_use",
                        "id": "r1",
                        "name": "get_xbrl_facts",
                        "input": {"ticker_or_cik": ticker, "metrics": [f"metric_{i}" for i in range(len(exp_nums) or 1)]},
                    }
                ],
                "tool_use",
            ),
            _mock_resp(
                [{"type": "tool_use", "id": "r2", "name": "verify_citations", "input": {"claims": claims}}],
                "tool_use",
            ),
            _mock_resp([{"type": "text", "text": "\n".join(lines)}], "end_turn"),
        ]


def select_stratified(cases: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Select up to limit cases balanced proportionally across all categories."""
    if limit >= len(cases):
        return list(cases)
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in cases:
        by_cat[c["category"]].append(c)
    selected: list[dict[str, Any]] = []
    cats = list(by_cat.keys())
    idx = 0
    while len(selected) < limit:
        added_any = False
        for cat in cats:
            if idx < len(by_cat[cat]) and len(selected) < limit:
                selected.append(by_cat[cat][idx])
                added_any = True
        if not added_any:
            break
        idx += 1
    return selected


def run_eval_suite(
    *,
    mode: str = "replay",
    cases: list[dict[str, Any]] | None = None,
    max_cost_usd: float = 2.50,
    model: str | None = None,
    judge_model: str = "claude-haiku-5-5",
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute the eval suite in replay or live mode and return structured summary."""
    case_list = cases if cases is not None else load_cases()
    settings = Settings.from_env()
    if model:
        settings.anthropic_model = model
    if runs_dir:
        settings.runs_dir = Path(runs_dir)

    live_judge_client: Any | None = None
    if mode == "live":
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required for --mode live.")
        live_judge_client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    results: list[dict[str, Any]] = []
    cumulative_cost = 0.0
    stopped_due_to_budget = False

    for case in case_list:
        if mode == "live" and cumulative_cost >= max_cost_usd:
            stopped_due_to_budget = True
            break

        t0 = time.perf_counter()
        if mode == "replay":
            agent = EdgarResearchAgent(
                settings=settings,
                edgar_client=_ReplayEdgarClient(case),  # type: ignore[arg-type]
                anthropic_client=_ReplayAnthropicClient(case),
                skills=case.get("skills") or [],
            )
        else:
            remaining = max(0.05, round(max_cost_usd - cumulative_cost, 4))
            agent = EdgarResearchAgent(
                settings=settings,
                guardrail_config=GuardrailConfig(
                    max_steps=8,
                    max_tool_calls=14,
                    max_cost_usd=min(0.40, remaining),
                ),
                skills=case.get("skills") or [],
            )

        run_res = agent.run(case["question"], run_id=f"eval-{mode}-{case['id']}")
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        grade = evaluate_case_result(
            case=case,
            memo=run_res.memo,
            verification=run_res.verification,
            mode=mode,
            anthropic_client=live_judge_client,
            judge_model=judge_model,
        )
        judge_cost = float(grade["judge"].get("judge_cost_usd", 0.0))
        agent_cost = 0.0 if mode == 'replay' else run_res.estimated_cost_usd
        case_cost = round(agent_cost + judge_cost, 6)
        cumulative_cost = round(cumulative_cost + case_cost, 6)

        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "ticker": case.get("ticker", ""),
                "passed": grade["passed"],
                "failure_reasons": grade["failure_reasons"],
                "latency_ms": latency_ms,
                "steps": run_res.steps,
                "stopped_reason": run_res.stopped_reason,
                "agent_cost_usd": agent_cost,
                "judge_cost_usd": judge_cost,
                "total_cost_usd": case_cost,
                "usage": run_res.usage,
                "grade": grade,
                "run_id": run_res.run_id,
                "memo_excerpt": run_res.memo[:400],
            }
        )

    by_cat: dict[str, dict[str, Any]] = {}
    cat_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        cat_groups[r["category"]].append(r)

    for cat, items in cat_groups.items():
        passed_n = sum(1 for x in items if x["passed"])
        judge_scores = [x["grade"]["judge"]["mean_score"] for x in items]
        by_cat[cat] = {
            "passed": passed_n,
            "total": len(items),
            "pass_rate": round(passed_n / len(items), 4) if items else 0.0,
            "mean_judge_score": round(statistics.mean(judge_scores), 2) if judge_scores else 0.0,
            "mean_latency_ms": round(statistics.mean(x["latency_ms"] for x in items), 1) if items else 0.0,
            "total_cost_usd": round(sum(x["total_cost_usd"] for x in items), 4),
        }

    total_n = len(results)
    passed_total = sum(1 for r in results if r["passed"])
    latencies = [r["latency_ms"] for r in results]
    all_judge = [r["grade"]["judge"]["mean_score"] for r in results]
    failure_counts: dict[str, int] = defaultdict(int)
    for r in results:
        for reason in r["failure_reasons"]:
            failure_counts[reason] += 1

    return {
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": mode,
        "model": settings.anthropic_model,
        "judge_model": judge_model if mode == "live" else "replay-fixture",
        "total_cases_available": len(load_cases()),
        "cases_run": total_n,
        "passed": passed_total,
        "pass_rate": round(passed_total / total_n, 4) if total_n else 0.0,
        "mean_judge_score": round(statistics.mean(all_judge), 2) if all_judge else 0.0,
        "mean_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "p50_latency_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
        "total_cost_usd": round(cumulative_cost, 4),
        "avg_cost_per_case_usd": round(cumulative_cost / total_n, 4) if total_n else 0.0,
        "stopped_due_to_budget": stopped_due_to_budget,
        "by_category": by_cat,
        "failure_breakdown": dict(failure_counts),
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the 36-case EDGAR Research Agent eval harness.")
    parser.add_argument("--mode", choices=["replay", "live"], default="replay")
    parser.add_argument("--limit", type=int, default=None, help="Run first N cases.")
    parser.add_argument("--stratified-limit", type=int, default=None, help="Run N cases balanced across categories.")
    parser.add_argument("--categories", nargs="+", default=None, help="Filter by category names.")
    parser.add_argument("--case-ids", nargs="+", default=None, help="Run specific case IDs.")
    parser.add_argument("--max-cost-usd", type=float, default=2.50, help="Hard USD budget cap for live runs.")
    parser.add_argument("--model", type=str, default=None, help="Override agent model ID.")
    parser.add_argument("--judge-model", type=str, default="claude-haiku-5-5", help="LLM-as-judge model ID.")
    parser.add_argument("--output", type=str, default=None, help="Path to write JSON results.")
    args = parser.parse_args(argv)

    all_cases = load_cases()
    if args.categories:
        cat_set = set(args.categories)
        all_cases = [c for c in all_cases if c["category"] in cat_set]
    if args.case_ids:
        id_set = set(args.case_ids)
        all_cases = [c for c in all_cases if c["id"] in id_set]
    if args.stratified_limit:
        all_cases = select_stratified(all_cases, args.stratified_limit)
    elif args.limit:
        all_cases = all_cases[: args.limit]

    summary = run_eval_suite(
        mode=args.mode,
        cases=all_cases,
        max_cost_usd=args.max_cost_usd,
        model=args.model,
        judge_model=args.judge_model,
    )

    out_path = Path(args.output) if args.output else (default_project_root() / "evals" / f"results_{args.mode}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"=== EVAL SUMMARY ({summary['mode'].upper()}) ===")
    print(
        f"Cases: {summary['passed']}/{summary['cases_run']} ({summary['pass_rate']*100:.1f}%) | "
        f"Judge: {summary['mean_judge_score']}/5.0 | "
        f"Latency: mean={summary['mean_latency_ms']}ms p50={summary['p50_latency_ms']}ms | "
        f"Cost: USD {summary['total_cost_usd']:.4f}"
    )
    for cat, stats in summary["by_category"].items():
        print(
            f"  - {cat:<20} {stats['passed']}/{stats['total']} ({stats['pass_rate']*100:.1f}%) | "
            f"judge={stats['mean_judge_score']}/5 | mean={stats['mean_latency_ms']}ms | cost=USD {stats['total_cost_usd']:.4f}"
        )
    if summary["failure_breakdown"]:
        print("Failure breakdown:", summary["failure_breakdown"])
    print(f"Saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
