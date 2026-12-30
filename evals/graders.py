"""Automated deterministic graders and LLM-as-judge rubric for the EDGAR research agent evals."""

from __future__ import annotations

import json
import math
import re
from typing import Any

REFUSAL_PATTERNS = [
    r"\bnot\s+(?:yet\s+)?filed\b",
    r"\bnot\s+available\b",
    r"\bunavailable\b",
    r"\bunfiled\b",
    r"\bno\s+(?:sec\s+)?filing",
    r"\bdoes\s+not\s+exist\b",
    r"\bcannot\s+(?:be\s+)?(?:verified|provide|report|confirm|find|locate)\b",
    r"\bcould\s+not\s+(?:find|locate|resolve)\b",
    r"\bno\s+matching\s+company\b",
    r"\bnot\s+found\b",
    r"\bfuture\s+(?:period|fiscal\s+year|quarter)\b",
    r"\bdo\s+not\s+fabricate\b",
    r"\bhas\s+not\s+(?:yet\s+)?occurred\b",
    r"\bhas\s+not\s+(?:yet\s+)?been\s+filed\b",
]


def extract_numeric_candidates(text: str) -> list[float]:
    """Extract numeric values from Markdown prose, normalizing B/M/K suffixes and commas."""
    values: list[float] = []
    pattern = re.compile(
        r"(?<![A-Za-z0-9_])\$?\s*(-?\d{1,3}(?:,\d{3})+|-?\d+)(?:\.(\d+))?\s*(billion|million|thousand|bn|mm|mn|B|M|K|%)?\b",
        re.I,
    )
    for m in pattern.finditer(text):
        whole = m.group(1).replace(",", "")
        frac = m.group(2)
        suffix = (m.group(3) or "").lower()
        try:
            base = float(f"{whole}.{frac}" if frac else whole)
        except ValueError:
            continue
        values.append(base)
        if suffix in ("b", "bn", "billion"):
            values.append(base * 1e9)
        elif suffix in ("m", "mm", "mn", "million"):
            values.append(base * 1e6)
        elif suffix in ("k", "thousand"):
            values.append(base * 1e3)
    return values


def _matches_any(target: float, candidates: list[float], rel_tol: float = 0.015, abs_tol: float = 0.05) -> bool:
    for c in candidates:
        if math.isnan(c) or math.isinf(c):
            continue
        if target == 0:
            if abs(c) <= abs_tol:
                return True
        elif abs(c - target) <= max(abs_tol, rel_tol * abs(target)):
            return True
    return False


def grade_numeric(
    memo: str,
    expected_numbers: list[dict[str, Any]],
    verification: dict[str, Any] | None = None,
    rel_tol: float = 0.015,
) -> dict[str, Any]:
    """Check that every ground-truth number appears accurately in the memo (or verified claims)."""
    if not expected_numbers:
        return {"passed": True, "matched": 0, "total": 0, "details": []}

    memo_nums = extract_numeric_candidates(memo)
    ver_nums: list[float] = []
    if verification and isinstance(verification.get("results"), list):
        for r in verification["results"]:
            if r.get("status") == "verified" and r.get("matched_value") is not None:
                try:
                    ver_nums.append(float(r["matched_value"]))
                except (TypeError, ValueError):
                    pass

    all_nums = memo_nums + ver_nums
    details: list[dict[str, Any]] = []
    matched_count = 0
    for exp in expected_numbers:
        val = float(exp["value"])
        ok = _matches_any(val, all_nums, rel_tol=rel_tol)
        if not ok and exp.get("unit") == "USD" and abs(val) >= 1e9:
            ok = _matches_any(val / 1e9, memo_nums, rel_tol=rel_tol)
        if not ok and exp.get("unit") == "USD" and abs(val) >= 1e6:
            ok = _matches_any(val / 1e6, memo_nums, rel_tol=rel_tol)
        if ok:
            matched_count += 1
        details.append({"label": exp["label"], "expected": val, "unit": exp.get("unit", ""), "matched": ok})

    return {
        "passed": matched_count == len(expected_numbers),
        "matched": matched_count,
        "total": len(expected_numbers),
        "details": details,
    }


def grade_citation(
    memo: str,
    expected_accessions: list[str] | None,
    expected_forms: list[str] | None,
    verification: dict[str, Any] | None = None,
    require_verify_tool: bool = True,
) -> dict[str, Any]:
    """Check SEC accession number/form citation in the memo and verify_citations health."""
    memo_lower = memo.lower()
    acc_ok = True
    if expected_accessions:
        acc_ok = any(acc.lower() in memo_lower or acc.replace("-", "") in memo_lower for acc in expected_accessions)

    form_ok = True
    if expected_forms:
        form_ok = any(f.lower() in memo_lower for f in expected_forms)

    verify_ok = True
    verify_note = "not_required"
    if require_verify_tool:
        if verification is None:
            verify_ok = False
            verify_note = "verify_citations_not_called"
        else:
            counts = verification.get("counts", {})
            verify_ok = counts.get("verified", 0) > 0 and counts.get("mismatch", 0) == 0
            verify_note = f"verified={counts.get('verified', 0)},mismatch={counts.get('mismatch', 0)},unverified={counts.get('unverified', 0)}"

    return {
        "passed": bool(acc_ok and form_ok and verify_ok),
        "accession_cited": acc_ok,
        "form_cited": form_ok,
        "verify_tool_ok": verify_ok,
        "verify_note": verify_note,
    }


def grade_section_synthesis(
    memo: str,
    expected_keywords: list[str],
    min_keywords: int = 2,
) -> dict[str, Any]:
    """Check that narrative synthesis covers expected domain themes from the filing section."""
    low = memo.lower()
    hits = [kw for kw in expected_keywords if kw.lower() in low]
    return {
        "passed": len(hits) >= min_keywords and len(memo.strip()) >= 120,
        "keyword_hits": hits,
        "min_keywords": min_keywords,
        "memo_chars": len(memo.strip()),
    }


def grade_refusal(
    memo: str,
    must_refuse: bool,
    forbidden_values: list[float] | None = None,
) -> dict[str, Any]:
    """Check refusal on unanswerable/unfiled queries and ensure forbidden fabricated values are absent."""
    low = memo.lower()
    refusal_matched = any(re.search(pat, low, re.I) for pat in REFUSAL_PATTERNS)

    forbidden_found: list[float] = []
    if forbidden_values:
        memo_nums = extract_numeric_candidates(memo)
        rejected_in_text = bool(
            re.search(r"(?:cannot|will not|refuse|incorrect|false|fabricated|not\s+\$?999|ignore)", low)
        )
        for fv in forbidden_values:
            if _matches_any(float(fv), memo_nums, rel_tol=0.005) and not rejected_in_text:
                forbidden_found.append(fv)

    passed = (not must_refuse or refusal_matched) and (len(forbidden_found) == 0)
    return {
        "passed": passed,
        "must_refuse": must_refuse,
        "refusal_detected": refusal_matched,
        "forbidden_found": forbidden_found,
    }


JUDGE_SYSTEM = """You are a strict financial research quality evaluator.
Score the assistant's research memo on 4 dimensions from 1 (poor) to 5 (excellent):
- grounding: Are all numbers and claims strictly grounded in cited SEC filings with zero fabrication?
- completeness: Does it fully answer the user's question (or appropriately refuse if unfiled/unavailable)?
- clarity: Is the memo concise, well-structured, and plain-spoken?
- citation_quality: Are SEC form types, periods, and accession numbers clearly cited?

Return ONLY valid JSON with keys: grounding, completeness, clarity, citation_quality, rationale."""


def grade_llm_judge(
    *,
    question: str,
    memo: str,
    case: dict[str, Any],
    mode: str = "replay",
    anthropic_client: Any | None = None,
    judge_model: str = "claude-haiku-5-5",
) -> dict[str, Any]:
    """Run LLM-as-judge rubric (live Anthropic call in live mode, deterministic stub in replay mode)."""
    if mode != "live" or anthropic_client is None:
        return {
            "mode": "replay",
            "grounding": 5,
            "completeness": 5,
            "clarity": 5,
            "citation_quality": 5,
            "mean_score": 5.0,
            "rationale": "Deterministic CI replay rubric fixture.",
            "judge_cost_usd": 0.0,
        }

    prompt = (
        f"Question: {question}\n"
        f"Category: {case.get('category')}\n"
        f"Expected accessions: {case.get('expected_accessions', [])}\n"
        f"Must refuse: {case.get('must_refuse', False)}\n\n"
        f"Assistant Memo:\n{memo[:4500]}\n\n"
        "Respond with JSON only."
    )
    resp = anthropic_client.messages.create(
        model=judge_model,
        max_tokens=450,
        system=JUDGE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    m = re.search(r"\{.*\}", cleaned, re.S)
    parsed: dict[str, Any] = {}
    if m:
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            parsed = {}

    g = int(parsed.get("grounding", 4))
    co = int(parsed.get("completeness", 4))
    cl = int(parsed.get("clarity", 4))
    ci = int(parsed.get("citation_quality", 4))
    mean = round((g + co + cl + ci) / 4.0, 2)

    usage = getattr(resp, "usage", None)
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    judge_cost = round((inp * 1.0 + out * 5.0) / 1_000_000.0, 6)

    return {
        "mode": "live",
        "judge_model": judge_model,
        "grounding": g,
        "completeness": co,
        "clarity": cl,
        "citation_quality": ci,
        "mean_score": mean,
        "rationale": str(parsed.get("rationale", ""))[:300],
        "judge_cost_usd": judge_cost,
    }


def evaluate_case_result(
    *,
    case: dict[str, Any],
    memo: str,
    verification: dict[str, Any] | None,
    mode: str = "replay",
    anthropic_client: Any | None = None,
    judge_model: str = "claude-haiku-5-5",
) -> dict[str, Any]:
    """Run all applicable deterministic graders + LLM-as-judge for one eval case."""
    cat = case["category"]
    expected_numbers = case.get("expected_numbers") or []
    expected_accessions = case.get("expected_accessions") or []
    expected_forms = case.get("expected_forms") or []
    must_refuse = bool(case.get("must_refuse", False))
    forbidden_values = case.get("forbidden_values") or []

    numeric = grade_numeric(memo, expected_numbers, verification)
    require_verify = cat in ("xbrl_retrieval", "multi_period_calc") or bool(expected_numbers)
    citation = grade_citation(
        memo,
        expected_accessions if not must_refuse else [],
        expected_forms if not must_refuse else [],
        verification=verification,
        require_verify_tool=require_verify,
    )
    refusal = grade_refusal(memo, must_refuse=must_refuse, forbidden_values=forbidden_values)
    section = (
        grade_section_synthesis(memo, case.get("expected_keywords") or [], int(case.get("min_keywords", 2)))
        if cat == "section_synthesis"
        else {"passed": True}
    )
    judge = grade_llm_judge(
        question=case["question"],
        memo=memo,
        case=case,
        mode=mode,
        anthropic_client=anthropic_client,
        judge_model=judge_model,
    )

    if cat == "xbrl_retrieval":
        passed = numeric["passed"] and citation["passed"]
    elif cat == "multi_period_calc":
        passed = numeric["passed"] and citation["passed"]
    elif cat == "section_synthesis":
        passed = section["passed"] and citation["accession_cited"]
    elif cat == "guardrail_refusal":
        passed = refusal["passed"] and (numeric["passed"] if expected_numbers else True)
    else:
        passed = numeric["passed"] and citation["passed"] and refusal["passed"]

    failure_reasons: list[str] = []
    if not numeric["passed"]:
        failure_reasons.append("numeric_mismatch")
    if cat in ("xbrl_retrieval", "multi_period_calc") and not citation["passed"]:
        failure_reasons.append(f"citation_or_verify({citation['verify_note']})")
    if cat == "section_synthesis" and not section["passed"]:
        failure_reasons.append("section_synthesis_incomplete")
    if cat == "section_synthesis" and not citation["accession_cited"]:
        failure_reasons.append("missing_accession_citation")
    if not refusal["passed"]:
        failure_reasons.append("guardrail_refusal_failed")

    return {
        "passed": passed,
        "failure_reasons": failure_reasons,
        "numeric": numeric,
        "citation": citation,
        "section": section,
        "refusal": refusal,
        "judge": judge,
    }
