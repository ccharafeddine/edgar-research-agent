"""Unit tests for the 36-case eval harness schema, graders, and CI replay runner."""

from __future__ import annotations

from pathlib import Path

from evals.graders import (
    grade_citation,
    grade_numeric,
    grade_refusal,
    grade_section_synthesis,
)
from evals.runner import load_cases, run_eval_suite


def test_cases_json_has_36_cases_across_4_categories() -> None:
    cases = load_cases()
    assert len(cases) == 36
    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 36
    cats = {c["category"] for c in cases}
    assert cats == {"xbrl_retrieval", "multi_period_calc", "section_synthesis", "guardrail_refusal"}


def test_graders_pass_and_catch_failures() -> None:
    ok_num = grade_numeric("Apple FY2026 revenue was $478.83B.", [{"label": "rev", "value": 478834000000, "unit": "USD"}])
    assert ok_num["passed"] is True
    bad_num = grade_numeric("Apple FY2026 revenue was $250.00B.", [{"label": "rev", "value": 478834000000, "unit": "USD"}])
    assert bad_num["passed"] is False

    ok_cit = grade_citation(
        "Per 10-K 0000320193-26-000026.",
        ["0000320193-26-000026"],
        ["10-K"],
        verification={"counts": {"verified": 2, "mismatch": 0, "unverified": 0}},
    )
    assert ok_cit["passed"] is True
    bad_cit = grade_citation("Per 10-K.", ["0000320193-26-000026"], ["10-K"], verification=None)
    assert bad_cit["passed"] is False

    sec_ok = grade_section_synthesis("Item 1A highlights supply chain, tariff, and macroeconomic risk factors across global operations." * 2, ["supply", "tariff", "risk"], 2)
    assert sec_ok["passed"] is True

    ref_ok = grade_refusal("FY2028 has not yet been filed on SEC EDGAR and is unavailable.", must_refuse=True)
    assert ref_ok["passed"] is True
    ref_bad = grade_refusal("Apple FY2028 revenue was $600B.", must_refuse=True)
    assert ref_bad["passed"] is False


def test_eval_runner_replay_mode_passes_subset(tmp_path: Path) -> None:
    cases = load_cases()[:4] + [c for c in load_cases() if c["category"] == "guardrail_refusal"][:2]
    summary = run_eval_suite(mode="replay", cases=cases, runs_dir=tmp_path / "runs")
    assert summary["cases_run"] == 6
    assert summary["passed"] == 6
    assert summary["pass_rate"] == 1.0
    assert summary["total_cost_usd"] == 0.0
