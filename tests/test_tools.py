"""Unit tests for run_calc safety/math and verify_citations EvidenceStore checks."""

from __future__ import annotations

import pytest

from edgar_agent.evidence import EvidenceStore
from edgar_agent.tools import ToolExecutor, safe_eval_calc


class _DummyEdgar:
    pass


def test_run_calc_financial_helpers_and_arithmetic() -> None:
    assert safe_eval_calc("pct_change(new, old)", {"new": 120, "old": 100}) == pytest.approx(20.0)
    assert safe_eval_calc("margin(op_inc, rev)", {"op_inc": 123216, "rev": 391035}) == pytest.approx(31.51022287, rel=1e-4)
    assert safe_eval_calc("cagr(200, 100, 3)") == pytest.approx(25.99210498, rel=1e-4)
    assert safe_eval_calc("rule_of_40(25.5, 18.2)") == pytest.approx(43.7)
    assert safe_eval_calc("ev_to_rev(5000, 1000)") == pytest.approx(5.0)
    assert safe_eval_calc("round((a + b) / c, 2)", {"a": 10, "b": 5, "c": 4}) == pytest.approx(3.75)


@pytest.mark.parametrize(
    "bad_expr",
    [
        "__import__('os').system('echo pwned')",
        "open('pyproject.toml').read()",
        "(1).__class__.__mro__",
        "[x for x in range(5)]",
        "(lambda x: x + 1)(2)",
        "2 ** 1000",
        "10 / 0",
        "unknown_var + 1",
        "eval('1+1')",
    ],
)
def test_run_calc_rejects_unsafe_expressions(bad_expr: str) -> None:
    with pytest.raises(ValueError):
        safe_eval_calc(bad_expr)


def test_verify_citations_matches_tolerance_and_catches_fabrication() -> None:
    store = EvidenceStore()
    store.record_xbrl_facts(
        {
            "cik": "0000320193",
            "facts": {
                "revenue": [
                    {
                        "value": 391035000000,
                        "unit": "USD",
                        "period_end": "2024-09-28",
                        "form": "10-K",
                        "accession_number": "0000320193-24-000123",
                        "xbrl_tag": "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                    }
                ],
                "operating_income": [
                    {
                        "value": 123216000000,
                        "unit": "USD",
                        "period_end": "2024-09-28",
                        "form": "10-K",
                        "accession_number": "0000320193-24-000123",
                        "xbrl_tag": "us-gaap:OperatingIncomeLoss",
                    }
                ],
            },
        }
    )
    executor = ToolExecutor(_DummyEdgar(), store)  # type: ignore[arg-type]

    calc_out = executor.execute("run_calc", {"expression": "margin(123216000000, 391035000000)"})
    assert calc_out["result"] == pytest.approx(31.51022, rel=1e-4)

    ver = executor.execute(
        "verify_citations",
        {
            "claims": [
                {
                    "label": "FY2024 Revenue (exact USD)",
                    "value": 391035000000,
                    "unit": "USD",
                    "accession_number": "0000320193-24-000123",
                    "source_field": "revenue",
                },
                {
                    "label": "FY2024 Revenue (USD billions)",
                    "value": 391.04,
                    "unit": "USD_B",
                    "accession_number": "0000320193-24-000123",
                    "source_field": "revenue",
                },
                {
                    "label": "FY2024 Operating Margin",
                    "value": 31.51,
                    "unit": "%",
                    "accession_number": "",
                    "source_field": "calc",
                },
                {
                    "label": "Wrong Operating Income",
                    "value": 999000000000,
                    "unit": "USD",
                    "accession_number": "0000320193-24-000123",
                    "source_field": "operating_income",
                },
                {
                    "label": "Fabricated Filing Claim",
                    "value": 42000000,
                    "unit": "USD",
                    "accession_number": "0000999999-24-000001",
                    "source_field": "gross_profit",
                },
            ]
        },
    )

    assert ver["total_claims"] == 5
    assert ver["counts"] == {"verified": 3, "mismatch": 1, "unverified": 1}
    assert ver["all_verified"] is False
    statuses = [r["status"] for r in ver["results"]]
    assert statuses == ["verified", "verified", "verified", "mismatch", "unverified"]
