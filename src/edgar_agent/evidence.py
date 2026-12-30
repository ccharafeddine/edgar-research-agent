"""Run-scoped EvidenceStore for grounding and verifying numeric claims."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

SECTION_FIELD_NAMES = {
    "section",
    "filing_text",
    "text",
    "summary",
    "prospectus_summary",
    "item_1",
    "business",
    "item_1a",
    "risk_factors",
    "item_7",
    "mda",
    "item_8",
    "financial_statements",
    "use_of_proceeds",
    "offering_terms",
}

CALC_FIELD_NAMES = {"calc", "run_calc", "computed", "derived"}


def normalize_accession(acc: str | None) -> str:
    if not acc:
        return ""
    return re.sub(r"[^0-9]", "", acc.strip())


def normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    u = unit.strip().lower()
    aliases = {
        "usd": "usd",
        "$": "usd",
        "dollars": "usd",
        "us$": "usd",
        "usd/shares": "usd/shares",
        "usd/share": "usd/shares",
        "$/share": "usd/shares",
        "shares": "shares",
        "share": "shares",
        "percent": "%",
        "pct": "%",
        "%": "%",
        "ratio": "ratio",
        "x": "ratio",
        "multiple": "ratio",
        "pure": "ratio",
    }
    return aliases.get(u, u)


def _scale_candidates(value: float, unit: str) -> list[tuple[float, str]]:
    """Return candidate scaled values when a claim is stated in millions/billions/etc. or percent."""
    candidates: list[tuple[float, str]] = [(value, "exact")]
    u = (unit or "").strip().lower()
    if any(tok in u for tok in ("billion", "bn", "usd_b", "$b")):
        candidates.append((value * 1e9, "billions->units"))
    elif any(tok in u for tok in ("million", "mm", "mn", "usd_m", "$m")):
        candidates.append((value * 1e6, "millions->units"))
    elif any(tok in u for tok in ("thousand", "k", "usd_k", "$k")):
        candidates.append((value * 1e3, "thousands->units"))
    elif u in ("%", "percent", "pct"):
        candidates.append((value / 100.0, "percent->decimal"))
        candidates.append((value * 100.0, "decimal->percent"))
    return candidates


@dataclass(slots=True)
class EvidenceRecord:
    """One verifiable fact captured from a deterministic tool output."""

    source_tool: str
    field: str
    value: float | None = None
    unit: str = ""
    accession_number: str = ""
    cik: str = ""
    label: str = ""
    period_end: str = ""
    form: str = ""
    raw_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class EvidenceStore:
    """Collects all facts returned by tools during a single agent run."""

    def __init__(self) -> None:
        self.records: list[EvidenceRecord] = []
        self.section_texts: list[dict[str, Any]] = []

    def record_xbrl_facts(self, payload: dict[str, Any]) -> int:
        """Ingest output from get_xbrl_facts."""
        added = 0
        cik = str(payload.get("cik", ""))
        facts_by_metric = payload.get("facts", {})
        if not isinstance(facts_by_metric, dict):
            return 0
        for metric, items in facts_by_metric.items():
            if not isinstance(items, list):
                continue
            for item in items:
                val = item.get("value")
                if val is None:
                    continue
                try:
                    fval = float(val)
                except (TypeError, ValueError):
                    continue
                self.records.append(
                    EvidenceRecord(
                        source_tool="get_xbrl_facts",
                        field=metric,
                        value=fval,
                        unit=str(item.get("unit", "")),
                        accession_number=str(item.get("accession_number", "")),
                        cik=cik,
                        label=str(item.get("xbrl_tag", metric)),
                        period_end=str(item.get("period_end", "")),
                        form=str(item.get("form", "")),
                        metadata=dict(item),
                    )
                )
                added += 1
        return added

    def record_calc(self, expression: str, variables: dict[str, float] | None, result: float) -> None:
        """Ingest output from run_calc."""
        self.records.append(
            EvidenceRecord(
                source_tool="run_calc",
                field="calc",
                value=float(result),
                unit="ratio",
                accession_number="",
                label=expression,
                metadata={"expression": expression, "variables": dict(variables or {})},
            )
        )

    def record_section(self, payload: dict[str, Any]) -> None:
        """Ingest output from fetch_filing_section (for text/number cross-checking)."""
        text = str(payload.get("raw_text") or payload.get("text") or "")
        self.section_texts.append(
            {
                "cik": str(payload.get("cik", "")),
                "accession_number": str(payload.get("accession_number", "")),
                "section": str(payload.get("section", "")),
                "text": text,
            }
        )

    def _values_match(self, claimed: float, actual: float, rel_tol: float, abs_tol: float) -> bool:
        if math.isnan(claimed) or math.isnan(actual):
            return False
        if actual == 0.0:
            return abs(claimed) <= abs_tol
        return abs(claimed - actual) <= max(abs_tol, rel_tol * abs(actual))

    def _match_in_section_text(self, value: float, accession_number: str) -> dict[str, Any] | None:
        """Check whether a claimed number appears verbatim (or in standard scaled formats) in a fetched section."""
        norm_acc = normalize_accession(accession_number)
        variants = {
            f"{value:g}",
            f"{value:,.2f}",
            f"{value:,.1f}",
            f"{value:,.0f}",
        }
        if abs(value) >= 1e6:
            variants.add(f"{value / 1e6:,.0f}")
            variants.add(f"{value / 1e6:,.1f}")
        if abs(value) >= 1e9:
            variants.add(f"{value / 1e9:,.1f}")
            variants.add(f"{value / 1e9:,.2f}")

        for sec in self.section_texts:
            if norm_acc and normalize_accession(sec["accession_number"]) != norm_acc:
                continue
            txt = sec["text"]
            for pat in variants:
                if pat and re.search(rf"(?<![0-9.]){re.escape(pat)}(?![0-9.])", txt):
                    return {
                        "source_tool": "fetch_filing_section",
                        "accession_number": sec["accession_number"],
                        "section": sec["section"],
                        "matched_text": pat,
                    }
        return None

    def verify_claim(
        self,
        *,
        label: str,
        value: float,
        unit: str = "",
        accession_number: str = "",
        source_field: str = "",
        rel_tol: float = 0.005,
        abs_tol: float = 1e-4,
    ) -> dict[str, Any]:
        """Verify a single numeric claim against recorded evidence.

        Returns a structured dict with status in {"verified", "mismatch", "unverified"}.
        """
        norm_acc = normalize_accession(accession_number)
        norm_field = (source_field or "").strip().lower()
        norm_unit = normalize_unit(unit)
        candidates = _scale_candidates(float(value), unit)

        is_explicit_calc = norm_field in CALC_FIELD_NAMES
        is_section_field = norm_field in SECTION_FIELD_NAMES

        # 0. If claim explicitly targets a filing section, check section text first
        if is_section_field:
            sec_hit = self._match_in_section_text(float(value), accession_number)
            if sec_hit:
                return {
                    "label": label,
                    "status": "verified",
                    "claimed_value": value,
                    "claimed_unit": unit,
                    "matched_value": value,
                    "matched_unit": unit,
                    "matched_field": sec_hit["section"],
                    "accession_number": sec_hit["accession_number"],
                    "source_tool": "fetch_filing_section",
                    "relative_diff": 0.0,
                    "reason": f"Found verbatim number '{sec_hit['matched_text']}' in fetched filing section '{sec_hit['section']}'.",
                }

        xbrl_field_matches: list[EvidenceRecord] = []
        calc_matches: list[EvidenceRecord] = []
        acc_matches: list[EvidenceRecord] = []

        for rec in self.records:
            if rec.value is None:
                continue
            if rec.source_tool == "run_calc":
                if is_explicit_calc or not norm_field:
                    calc_matches.append(rec)
                continue

            acc_ok = (not norm_acc) or (normalize_accession(rec.accession_number) == norm_acc)
            if acc_ok:
                acc_matches.append(rec)
                if not norm_field or rec.field.lower() == norm_field or rec.label.lower() == norm_field:
                    xbrl_field_matches.append(rec)

        # 1. Exact/tolerant match within XBRL field matches, then calc matches
        search_order = (calc_matches + xbrl_field_matches) if is_explicit_calc else (xbrl_field_matches + calc_matches)
        for rec in search_order:
            assert rec.value is not None
            for cand_val, scale_note in candidates:
                if self._values_match(cand_val, rec.value, rel_tol=rel_tol, abs_tol=abs_tol):
                    rel_diff = 0.0 if rec.value == 0 else abs(cand_val - rec.value) / abs(rec.value)
                    return {
                        "label": label,
                        "status": "verified",
                        "claimed_value": value,
                        "claimed_unit": unit,
                        "matched_value": rec.value,
                        "matched_unit": rec.unit,
                        "matched_field": rec.field,
                        "matched_tag": rec.label,
                        "accession_number": rec.accession_number or accession_number,
                        "source_tool": rec.source_tool,
                        "scale_note": scale_note,
                        "relative_diff": round(rel_diff, 6),
                        "reason": "Matched recorded tool evidence within tolerance.",
                    }

        # 2. Check fetched filing section text before declaring a mismatch on non-XBRL claims
        sec_hit = self._match_in_section_text(float(value), accession_number)
        if sec_hit:
            return {
                "label": label,
                "status": "verified",
                "claimed_value": value,
                "claimed_unit": unit,
                "matched_value": value,
                "matched_unit": unit,
                "matched_field": sec_hit["section"],
                "accession_number": sec_hit["accession_number"],
                "source_tool": "fetch_filing_section",
                "relative_diff": 0.0,
                "reason": f"Found verbatim number '{sec_hit['matched_text']}' in fetched filing section '{sec_hit['section']}'.",
            }

        # 3. If explicit XBRL field+accession records (or explicit calc records) exist, report mismatch
        mismatch_pool = calc_matches if is_explicit_calc else (xbrl_field_matches if norm_field else [])
        if mismatch_pool:
            closest = min(
                mismatch_pool,
                key=lambda r: min(abs(cv - (r.value or 0.0)) for cv, _ in candidates),
            )
            assert closest.value is not None
            best_cv = min(candidates, key=lambda pair: abs(pair[0] - closest.value))[0]
            rel_diff = abs(best_cv - closest.value) / abs(closest.value) if closest.value != 0 else abs(best_cv)
            return {
                "label": label,
                "status": "mismatch",
                "claimed_value": value,
                "claimed_unit": unit,
                "matched_value": closest.value,
                "matched_unit": closest.unit,
                "matched_field": closest.field,
                "matched_tag": closest.label,
                "accession_number": closest.accession_number or accession_number,
                "source_tool": closest.source_tool,
                "relative_diff": round(rel_diff, 6),
                "reason": (
                    f"Claimed {value} ({unit or 'unitless'}) does not match recorded "
                    f"{closest.field}={closest.value} ({closest.unit}) for accession "
                    f"{closest.accession_number or 'N/A'} (rel_diff={rel_diff:.4%})."
                ),
            }

        # 4. Fallback: check all XBRL records for that accession (in case source_field alias differed)
        for rec in acc_matches:
            assert rec.value is not None
            if norm_unit and rec.unit and normalize_unit(rec.unit) != norm_unit:
                continue
            for cand_val, scale_note in candidates:
                if self._values_match(cand_val, rec.value, rel_tol=rel_tol, abs_tol=abs_tol):
                    rel_diff = 0.0 if rec.value == 0 else abs(cand_val - rec.value) / abs(rec.value)
                    return {
                        "label": label,
                        "status": "verified",
                        "claimed_value": value,
                        "claimed_unit": unit,
                        "matched_value": rec.value,
                        "matched_unit": rec.unit,
                        "matched_field": rec.field,
                        "matched_tag": rec.label,
                        "accession_number": rec.accession_number or accession_number,
                        "source_tool": rec.source_tool,
                        "scale_note": scale_note,
                        "relative_diff": round(rel_diff, 6),
                        "reason": "Matched recorded tool evidence by accession and value within tolerance.",
                    }

        return {
            "label": label,
            "status": "unverified",
            "claimed_value": value,
            "claimed_unit": unit,
            "matched_value": None,
            "matched_unit": "",
            "matched_field": source_field,
            "accession_number": accession_number,
            "source_tool": None,
            "relative_diff": None,
            "reason": "No matching tool evidence found in this run's EvidenceStore.",
        }
