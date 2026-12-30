"""Deterministic end-to-end tests for EdgarResearchAgent loop, guardrails, and JSONL logs."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from edgar_agent.agent import EdgarResearchAgent
from edgar_agent.config import Settings
from edgar_agent.guardrails import GuardrailConfig


class _StubEdgarClient:
    def search_filings(self, query: str, form_types: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
        return {
            "query": query,
            "source": "submissions",
            "company": {"cik": "0000320193", "ticker": "AAPL", "name": "Apple Inc."},
            "form_types": form_types or ["10-K"],
            "count": 1,
            "filings": [
                {
                    "cik": "0000320193",
                    "company_name": "Apple Inc.",
                    "ticker": "AAPL",
                    "form": "10-K",
                    "filing_date": "2024-11-01",
                    "report_date": "2024-09-28",
                    "accession_number": "0000320193-24-000123",
                    "primary_document": "aapl-20240928.htm",
                    "filing_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
                }
            ],
        }

    def get_xbrl_facts(
        self,
        ticker_or_cik: str,
        metrics: list[str],
        form_types: list[str] | None = None,
        periods: int = 4,
    ) -> dict[str, Any]:
        return {
            "cik": "0000320193",
            "ticker": "AAPL",
            "company_name": "Apple Inc.",
            "form_types": form_types or ["10-K"],
            "periods_requested": periods,
            "unknown_metrics": [],
            "available_metrics": ["revenue", "operating_income"],
            "facts": {
                "revenue": [
                    {
                        "metric": "revenue",
                        "value": 391035000000,
                        "unit": "USD",
                        "period_start": "2023-10-01",
                        "period_end": "2024-09-28",
                        "period_type": "FY",
                        "fiscal_year": 2024,
                        "fiscal_period": "FY",
                        "form": "10-K",
                        "filed_date": "2024-11-01",
                        "accession_number": "0000320193-24-000123",
                        "xbrl_tag": "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                    }
                ],
                "operating_income": [
                    {
                        "metric": "operating_income",
                        "value": 123216000000,
                        "unit": "USD",
                        "period_start": "2023-10-01",
                        "period_end": "2024-09-28",
                        "period_type": "FY",
                        "fiscal_year": 2024,
                        "fiscal_period": "FY",
                        "form": "10-K",
                        "filed_date": "2024-11-01",
                        "accession_number": "0000320193-24-000123",
                        "xbrl_tag": "us-gaap:OperatingIncomeLoss",
                    }
                ],
            },
        }

    def fetch_filing_section(
        self,
        cik: str,
        accession_number: str,
        section: str = "summary",
        max_chars: int = 12000,
    ) -> dict[str, Any]:
        return {
            "cik": "0000320193",
            "accession_number": accession_number,
            "section": section,
            "matched_heading": True,
            "doc_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
            "total_filing_chars": 500000,
            "returned_chars": 120,
            "truncated": False,
            "raw_text": "Item 1A. Risk Factors. Global supply chain concentration and macroeconomic conditions may affect results.",
        }


def _mock_response(content: list[dict[str, Any]], stop_reason: str, in_tok: int = 500, out_tok: int = 200) -> Any:
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=in_tok,
            output_tokens=out_tok,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )


class _ScriptedAnthropicClient:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._responses.pop(0)


def test_full_agent_loop_with_verification_and_jsonl_logs(tmp_path: Path) -> None:
    scripted = _ScriptedAnthropicClient(
        [
            _mock_response(
                [
                    {"type": "tool_use", "id": "tu_1", "name": "search_filings", "input": {"query": "AAPL", "form_types": ["10-K"]}},
                    {"type": "tool_use", "id": "tu_2", "name": "get_xbrl_facts", "input": {"ticker_or_cik": "AAPL", "metrics": ["revenue", "operating_income"]}},
                ],
                stop_reason="tool_use",
            ),
            _mock_response(
                [
                    {"type": "tool_use", "id": "tu_3", "name": "run_calc", "input": {"expression": "margin(123216000000, 391035000000)"}},
                    {"type": "tool_use", "id": "tu_4", "name": "fetch_filing_section", "input": {"cik": "0000320193", "accession_number": "0000320193-24-000123", "section": "item_1a"}},
                ],
                stop_reason="tool_use",
            ),
            _mock_response(
                [
                    {
                        "type": "tool_use",
                        "id": "tu_5",
                        "name": "verify_citations",
                        "input": {
                            "claims": [
                                {"label": "FY24 Revenue", "value": 391035000000, "unit": "USD", "accession_number": "0000320193-24-000123", "source_field": "revenue"},
                                {"label": "FY24 Operating Income", "value": 123216000000, "unit": "USD", "accession_number": "0000320193-24-000123", "source_field": "operating_income"},
                                {"label": "FY24 Operating Margin", "value": 31.51, "unit": "%", "accession_number": "", "source_field": "calc"},
                            ]
                        },
                    }
                ],
                stop_reason="tool_use",
            ),
            _mock_response(
                [{"type": "text", "text": "# Apple FY2024 Research Memo\n\nRevenue was $391.04B with 31.51% operating margin (10-K 0000320193-24-000123)."}],
                stop_reason="end_turn",
            ),
        ]
    )

    settings = Settings(project_root=tmp_path, cache_db_path=tmp_path / "cache.db", runs_dir=tmp_path / "runs")
    agent = EdgarResearchAgent(
        settings=settings,
        edgar_client=_StubEdgarClient(),  # type: ignore[arg-type]
        anthropic_client=scripted,
    )
    res = agent.run("Analyze AAPL FY24 revenue and operating margin.", run_id="test-run-001")

    assert res.stopped_reason == "end_turn"
    assert res.steps == 4
    assert res.verification is not None
    assert res.verification["all_verified"] is True
    assert res.verification["counts"]["verified"] == 3
    assert "391.04B" in res.memo
    assert len(res.tool_trace) == 5

    # Verify untrusted filing text fence was passed back to the model
    turn3_messages = scripted.calls[2]["messages"]
    tool_results_turn2 = turn3_messages[4]["content"]
    sec_payload = json.loads(tool_results_turn2[1]["content"])
    assert "<untrusted_filing_text " in sec_payload["text"]
    assert "</untrusted_filing_text>" in sec_payload["text"]

    # Verify structured JSONL and summary JSON files
    jsonl_path = Path(res.log_path)
    summary_path = Path(res.summary_path)
    assert jsonl_path.exists()
    assert summary_path.exists()
    events = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines()]
    event_types = [e["event"] for e in events]
    assert event_types[0] == "run_start"
    assert event_types[-1] == "run_end"
    assert event_types.count("tool_call") == 5
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["run_id"] == "test-run-001"
    assert summary["verification"]["all_verified"] is True


def test_guardrail_blocks_unknown_tool(tmp_path: Path) -> None:
    scripted = _ScriptedAnthropicClient(
        [
            _mock_response(
                [{"type": "tool_use", "id": "tu_bad", "name": "shell_exec", "input": {"cmd": "whoami"}}],
                stop_reason="tool_use",
            ),
            _mock_response(
                [{"type": "text", "text": "Understood, I will only use approved EDGAR tools."}],
                stop_reason="end_turn",
            ),
        ]
    )
    settings = Settings(project_root=tmp_path, cache_db_path=tmp_path / "cache.db", runs_dir=tmp_path / "runs")
    agent = EdgarResearchAgent(
        settings=settings,
        edgar_client=_StubEdgarClient(),  # type: ignore[arg-type]
        anthropic_client=scripted,
    )
    res = agent.run("Test tool allowlist.", run_id="test-run-allowlist")
    assert len(res.guardrail_events) == 1
    assert res.guardrail_events[0]["type"] == "tool_blocked"
    assert res.tool_trace[0]["status"] == "blocked"


def test_guardrail_enforces_max_steps_and_cost_budget(tmp_path: Path) -> None:
    # 1. Max steps cap
    looping = _ScriptedAnthropicClient(
        [
            _mock_response(
                [{"type": "tool_use", "id": f"tu_{i}", "name": "run_calc", "input": {"expression": "1 + 1"}}],
                stop_reason="tool_use",
            )
            for i in range(5)
        ]
    )
    settings = Settings(project_root=tmp_path, cache_db_path=tmp_path / "cache.db", runs_dir=tmp_path / "runs")
    agent = EdgarResearchAgent(
        settings=settings,
        edgar_client=_StubEdgarClient(),  # type: ignore[arg-type]
        anthropic_client=looping,
        guardrail_config=GuardrailConfig(max_steps=2, max_tool_calls=10, max_cost_usd=1.00),
    )
    res = agent.run("Loop forever.", run_id="test-run-maxsteps")
    assert res.steps == 2
    assert res.stopped_reason == "max_steps"

    # 2. Cost budget cap
    expensive = _ScriptedAnthropicClient(
        [
            _mock_response(
                [{"type": "tool_use", "id": "tu_exp", "name": "run_calc", "input": {"expression": "2 + 2"}}],
                stop_reason="tool_use",
                in_tok=10_000,
                out_tok=5_000,
            ),
            _mock_response(
                [{"type": "text", "text": "Should never be reached due to budget cap."}],
                stop_reason="end_turn",
            ),
        ]
    )
    agent_budget = EdgarResearchAgent(
        settings=settings,
        edgar_client=_StubEdgarClient(),  # type: ignore[arg-type]
        anthropic_client=expensive,
        guardrail_config=GuardrailConfig(max_steps=10, max_tool_calls=10, max_cost_usd=0.01),
    )
    res_budget = agent_budget.run("Expensive query.", run_id="test-run-costcap")
    assert res_budget.steps == 1
    assert res_budget.stopped_reason == "cost_budget_exceeded"
    assert res_budget.estimated_cost_usd >= 0.01
