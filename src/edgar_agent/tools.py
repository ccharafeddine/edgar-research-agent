"""Deterministic SEC EDGAR, calculation, and citation-verification tools.

Each tool has:
- A strict Anthropic tool-use JSON schema
- Pydantic v2 input validation
- Automatic EvidenceStore recording
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

from pydantic import BaseModel, Field

from edgar_agent.edgar_client import EdgarClient
from edgar_agent.evidence import EvidenceStore
from edgar_agent.guardrails import fence_untrusted_filing_text

# ---------------- Safe AST Financial Calculator ----------------

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _pct_change(new: float, old: float) -> float:
    if old == 0:
        raise ValueError("pct_change denominator (old) cannot be zero.")
    return (new - old) / abs(old) * 100.0


def _margin(numerator: float, revenue: float) -> float:
    if revenue == 0:
        raise ValueError("margin denominator (revenue) cannot be zero.")
    return (numerator / revenue) * 100.0


def _cagr(end_val: float, start_val: float, years: float) -> float:
    if start_val <= 0 or end_val <= 0:
        raise ValueError("cagr requires positive start_val and end_val.")
    if years <= 0:
        raise ValueError("cagr requires positive years.")
    return ((end_val / start_val) ** (1.0 / years) - 1.0) * 100.0


def _rule_of_40(revenue_growth_pct: float, operating_or_fcf_margin_pct: float) -> float:
    return float(revenue_growth_pct) + float(operating_or_fcf_margin_pct)


def _ev_to_rev(enterprise_value: float, revenue: float) -> float:
    if revenue == 0:
        raise ValueError("ev_to_rev denominator (revenue) cannot be zero.")
    return enterprise_value / revenue


_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": lambda x, n=None: float(round(x)) if n is None else float(round(x, int(n))),
    "min": min,
    "max": max,
    "pct_change": _pct_change,
    "margin": _margin,
    "cagr": _cagr,
    "rule_of_40": _rule_of_40,
    "ev_to_rev": _ev_to_rev,
}


def _eval_ast_node(node: ast.AST, variables: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, variables)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        raise ValueError(f"Unsupported constant type: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id.startswith("_"):
            raise ValueError(f"Access to private/dunder name '{node.id}' is not allowed.")
        if node.id in variables:
            return float(variables[node.id])
        raise ValueError(f"Unknown variable: '{node.id}'")
    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return float(op_fn(_eval_ast_node(node.operand, variables)))
    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported binary operator: {type(node.op).__name__}")
        left = _eval_ast_node(node.left, variables)
        right = _eval_ast_node(node.right, variables)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent magnitude > 100 is not allowed.")
        if isinstance(node.op, ast.Div) and right == 0:
            raise ValueError("Division by zero.")
        val = float(op_fn(left, right))
        if not math.isfinite(val):
            raise ValueError("Calculation produced a non-finite number.")
        return val
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only direct calls to approved helper functions are allowed.")
        fn_name = node.func.id
        if fn_name not in _SAFE_FUNCS:
            raise ValueError(f"Function '{fn_name}' is not allowed.")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in run_calc expressions.")
        args = [_eval_ast_node(arg, variables) for arg in node.args]
        val = float(_SAFE_FUNCS[fn_name](*args))
        if not math.isfinite(val):
            raise ValueError("Calculation produced a non-finite number.")
        return val
    raise ValueError(f"Disallowed expression syntax: {type(node).__name__}")


def safe_eval_calc(expression: str, variables: dict[str, float] | None = None) -> float:
    """Safely evaluate a financial/arithmetic expression via strict AST allowlisting."""
    expr = expression.strip()
    if not expr or len(expr) > 400:
        raise ValueError("Expression must be non-empty and at most 400 characters.")
    clean_vars: dict[str, float] = {}
    for k, v in (variables or {}).items():
        if not k.isidentifier() or k.startswith("_") or k in _SAFE_FUNCS:
            raise ValueError(f"Invalid variable name: {k!r}")
        fval = float(v)
        if not math.isfinite(fval):
            raise ValueError(f"Variable '{k}' must be finite.")
        clean_vars[k] = fval

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid expression syntax: {exc}") from exc
    return _eval_ast_node(tree, clean_vars)


# ---------------- Pydantic Input Models ----------------


class SearchFilingsInput(BaseModel):
    query: str = Field(..., min_length=1, description="Ticker, CIK, company name, or search phrase.")
    form_types: list[str] | None = Field(
        default=None,
        description="Optional SEC form filter (default: 10-K, 10-Q, S-1, S-1/A, 8-K).",
    )
    limit: int = Field(default=10, ge=1, le=50, description="Maximum number of filings to return.")


class GetXbrlFactsInput(BaseModel):
    ticker_or_cik: str = Field(..., min_length=1, description="Company ticker symbol, name, or CIK.")
    metrics: list[str] = Field(
        ...,
        min_length=1,
        description=(
            "Metric aliases to extract (e.g. revenue, net_income, operating_income, gross_profit, "
            "cash, total_debt, shares_outstanding, eps_diluted, operating_cash_flow, capex, "
            "total_assets, stockholders_equity)."
        ),
    )
    form_types: list[str] | None = Field(
        default=None,
        description="Optional SEC form filter (default: 10-K, 10-Q, S-1, S-1/A).",
    )
    periods: int = Field(default=4, ge=1, le=20, description="Max recent periods per metric.")


class FetchFilingSectionInput(BaseModel):
    cik: str = Field(..., min_length=1, description="Company CIK (e.g. '0000320193').")
    accession_number: str = Field(..., min_length=5, description="SEC accession number (e.g. '0000320193-24-000123').")
    section: str = Field(
        default="summary",
        description=(
            "Section name: item_1/business, item_1a/risk_factors, item_7/mda, item_8/financial_statements "
            "for 10-K/10-Q; prospectus_summary/summary, risk_factors, use_of_proceeds, offering_terms, mda for S-1/S-1/A."
        ),
    )
    max_chars: int = Field(default=6000, ge=500, le=50000, description="Maximum characters to return.")


class RunCalcInput(BaseModel):
    expression: str = Field(..., min_length=1, max_length=400, description="Arithmetic or financial helper expression.")
    variables: dict[str, float] | None = Field(
        default=None,
        description="Optional named numeric variables referenced in the expression.",
    )


class ClaimItem(BaseModel):
    label: str = Field(..., min_length=1, description="Human-readable label for the numeric claim.")
    value: float = Field(..., description="Numeric value cited in the draft memo.")
    unit: str = Field(default="", description="Unit (e.g. USD, USD_M, %, shares, ratio).")
    accession_number: str = Field(default="", description="Cited SEC accession number (empty allowed for derived calc).")
    source_field: str = Field(default="", description="Source metric or tool field (e.g. revenue, operating_income, calc).")


class VerifyCitationsInput(BaseModel):
    claims: list[ClaimItem] = Field(..., min_length=1, description="List of numeric claims to verify against tool evidence.")


# ---------------- Anthropic Tool-Use Schemas ----------------

ANTHROPIC_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "search_filings",
        "description": (
            "Search SEC EDGAR filings by ticker, CIK, company name, or search term across 10-K, 10-Q, S-1, S-1/A, and 8-K forms. "
            "Returns CIK, form, filing date, report date, accession number, and filing URL."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Ticker symbol, CIK, company name, or search phrase."},
                "form_types": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of SEC form types, e.g. ['10-K', '10-Q', 'S-1'].",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_xbrl_facts",
        "description": (
            "Fetch structured XBRL financial facts from SEC EDGAR Company Facts API for standardized metrics "
            "(revenue, net_income, operating_income, gross_profit, cash, total_debt, shares_outstanding, eps_diluted, "
            "operating_cash_flow, capex, total_assets, stockholders_equity). Returns exact values, units, periods, "
            "accession numbers, and XBRL tags."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker_or_cik": {"type": "string", "description": "Ticker symbol, company name, or CIK."},
                "metrics": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Metric aliases to retrieve.",
                },
                "form_types": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional SEC form types filter (e.g. ['10-K']).",
                },
                "periods": {"type": "integer", "minimum": 1, "maximum": 20, "default": 4},
            },
            "required": ["ticker_or_cik", "metrics"],
            "additionalProperties": False,
        },
    },
    {
        "name": "fetch_filing_section",
        "description": (
            "Fetch and extract a named section from a cached SEC filing (e.g., item_1/business, item_1a/risk_factors, "
            "item_7/mda, item_8/financial_statements for 10-K/10-Q; prospectus_summary, risk_factors, use_of_proceeds, "
            "offering_terms, mda for S-1/S-1/A). Output prose is wrapped in untrusted-data fences."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cik": {"type": "string", "description": "Company CIK."},
                "accession_number": {"type": "string", "description": "SEC accession number."},
                "section": {"type": "string", "default": "summary", "description": "Target section name."},
                "max_chars": {"type": "integer", "minimum": 500, "maximum": 50000, "default": 6000},
            },
            "required": ["cik", "accession_number"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_calc",
        "description": (
            "Deterministic financial calculator with strict AST validation. Supports +, -, *, /, **, abs, round, min, max, "
            "and helper functions: pct_change(new, old), margin(num, rev), cagr(end, start, years), "
            "rule_of_40(growth_pct, margin_pct), ev_to_rev(ev, rev). Always use this for derived percentages and multiples."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "Arithmetic or helper function expression."},
                "variables": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                    "description": "Optional dictionary of numeric variables.",
                },
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_citations",
        "description": (
            "Verify every numeric claim you plan to include in your final research memo against the run's recorded "
            "EvidenceStore (populated from get_xbrl_facts, run_calc, and fetch_filing_section). Call this before writing "
            "your final response."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "claims": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "value": {"type": "number"},
                            "unit": {"type": "string"},
                            "accession_number": {"type": "string"},
                            "source_field": {"type": "string"},
                        },
                        "required": ["label", "value"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["claims"],
            "additionalProperties": False,
        },
    },
]


class ToolExecutor:
    """Validates and executes the 5 deterministic tools while updating EvidenceStore."""

    def __init__(self, edgar_client: EdgarClient, evidence_store: EvidenceStore) -> None:
        self.edgar_client = edgar_client
        self.evidence_store = evidence_store

    def execute(self, tool_name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
        if tool_name == "search_filings":
            args = SearchFilingsInput.model_validate(tool_input)
            return self.edgar_client.search_filings(
                query=args.query,
                form_types=args.form_types,
                limit=args.limit,
            )

        if tool_name == "get_xbrl_facts":
            args = GetXbrlFactsInput.model_validate(tool_input)
            result = self.edgar_client.get_xbrl_facts(
                ticker_or_cik=args.ticker_or_cik,
                metrics=args.metrics,
                form_types=args.form_types,
                periods=args.periods,
            )
            self.evidence_store.record_xbrl_facts(result)
            return result

        if tool_name == "fetch_filing_section":
            args = FetchFilingSectionInput.model_validate(tool_input)
            result = self.edgar_client.fetch_filing_section(
                cik=args.cik,
                accession_number=args.accession_number,
                section=args.section,
                max_chars=args.max_chars,
            )
            self.evidence_store.record_section(result)
            fenced = fence_untrusted_filing_text(
                result["raw_text"],
                accession_number=result["accession_number"],
                section=result["section"],
            )
            return {
                "cik": result["cik"],
                "accession_number": result["accession_number"],
                "section": result["section"],
                "matched_heading": result["matched_heading"],
                "doc_url": result["doc_url"],
                "total_filing_chars": result["total_filing_chars"],
                "returned_chars": result["returned_chars"],
                "truncated": result["truncated"],
                "text": fenced,
            }

        if tool_name == "run_calc":
            args = RunCalcInput.model_validate(tool_input)
            value = safe_eval_calc(args.expression, args.variables)
            self.evidence_store.record_calc(args.expression, args.variables, value)
            return {
                "expression": args.expression,
                "variables": args.variables or {},
                "result": value,
            }

        if tool_name == "verify_citations":
            args = VerifyCitationsInput.model_validate(tool_input)
            checked = [
                self.evidence_store.verify_claim(
                    label=c.label,
                    value=c.value,
                    unit=c.unit,
                    accession_number=c.accession_number,
                    source_field=c.source_field,
                )
                for c in args.claims
            ]
            counts = {
                "verified": sum(1 for r in checked if r["status"] == "verified"),
                "mismatch": sum(1 for r in checked if r["status"] == "mismatch"),
                "unverified": sum(1 for r in checked if r["status"] == "unverified"),
            }
            return {
                "total_claims": len(checked),
                "counts": counts,
                "all_verified": counts["mismatch"] == 0 and counts["unverified"] == 0,
                "results": checked,
            }

        raise ValueError(f"Unknown tool: {tool_name}")
