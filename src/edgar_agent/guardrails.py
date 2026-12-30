"""Guardrails, cost tracking, tool allowlist, and untrusted filing text fencing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Approximate USD per 1M tokens for Anthropic Claude models (input, output, cache_read, cache_write)
MODEL_PRICING_PER_M: dict[str, tuple[float, float, float, float]] = {
    "claude-sonnet-5-6": (3.00, 15.00, 0.30, 3.75),
    "claude-sonnet-5-5": (3.00, 15.00, 0.30, 3.75),
    "claude-sonnet-5": (3.00, 15.00, 0.30, 3.75),
    "claude-sonnet-4-6": (3.00, 15.00, 0.30, 3.75),
    "claude-haiku-5-5": (1.00, 5.00, 0.10, 1.25),
    "claude-haiku-4-5-20251001": (1.00, 5.00, 0.10, 1.25),
    "claude-opus-5-6": (15.00, 75.00, 1.50, 18.75),
    "claude-sonnet-4-5": (3.00, 15.00, 0.30, 3.75),
    "claude-sonnet-4-5-20250929": (3.00, 15.00, 0.30, 3.75),
    "claude-sonnet-4-20250514": (3.00, 15.00, 0.30, 3.75),
    "claude-3-7-sonnet-20250219": (3.00, 15.00, 0.30, 3.75),
    "claude-3-5-sonnet-20241022": (3.00, 15.00, 0.30, 3.75),
    "claude-3-5-haiku-20241022": (0.80, 4.00, 0.08, 1.00),
    "claude-haiku-4-5": (1.00, 5.00, 0.10, 1.25),
    "claude-opus-4-1": (15.00, 75.00, 1.50, 18.75),
    "claude-opus-4-5": (15.00, 75.00, 1.50, 18.75),
}
DEFAULT_PRICING_PER_M = (3.00, 15.00, 0.30, 3.75)

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "search_filings",
        "get_xbrl_facts",
        "fetch_filing_section",
        "run_calc",
        "verify_citations",
    }
)


def fence_untrusted_filing_text(text: str, *, accession_number: str, section: str) -> str:
    """Wrap raw SEC filing prose in explicit untrusted-data fences."""
    safe_text = text.replace("</untrusted_filing_text>", "[/untrusted_filing_text]")
    return (
        f'<untrusted_filing_text accession="{accession_number}" section="{section}">\n'
        f"{safe_text}\n"
        f"</untrusted_filing_text>"
    )


def estimate_cost_usd(
    model: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
) -> float:
    """Estimate USD cost for a single Anthropic API response."""
    in_p, out_p, cr_p, cw_p = MODEL_PRICING_PER_M.get(model, DEFAULT_PRICING_PER_M)
    cost = (
        (input_tokens * in_p)
        + (output_tokens * out_p)
        + (cache_read_input_tokens * cr_p)
        + (cache_creation_input_tokens * cw_p)
    ) / 1_000_000.0
    return round(cost, 6)


@dataclass(slots=True)
class GuardrailConfig:
    """Budget and safety limits for a single agent run."""

    allowed_tools: frozenset[str] = ALLOWED_TOOLS
    max_steps: int = 12
    max_tool_calls: int = 24
    max_cost_usd: float = 0.50


@dataclass(slots=True)
class RunBudgetTracker:
    """Tracks steps, tool calls, tokens, USD cost, and guardrail triggers during a run."""

    config: GuardrailConfig
    model: str
    steps: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    estimated_cost_usd: float = 0.0
    guardrail_events: list[dict[str, Any]] = field(default_factory=list)

    def check_tool_allowed(self, tool_name: str) -> tuple[bool, str | None]:
        if tool_name not in self.config.allowed_tools:
            reason = f"Tool '{tool_name}' is not in the allowed tool list."
            self.guardrail_events.append({"type": "tool_blocked", "tool": tool_name, "reason": reason})
            return False, reason
        if self.tool_calls >= self.config.max_tool_calls:
            reason = f"Max tool calls limit reached ({self.config.max_tool_calls})."
            self.guardrail_events.append({"type": "max_tool_calls", "tool": tool_name, "reason": reason})
            return False, reason
        return True, None

    def record_tool_call(self) -> None:
        self.tool_calls += 1

    def record_usage(self, usage: Any) -> float:
        """Accumulate token usage from an Anthropic response and return incremental USD cost."""
        if usage is None:
            return 0.0
        inp = int(getattr(usage, "input_tokens", 0) or 0)
        out = int(getattr(usage, "output_tokens", 0) or 0)
        cr = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        cw = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)

        self.input_tokens += inp
        self.output_tokens += out
        self.cache_read_input_tokens += cr
        self.cache_creation_input_tokens += cw

        delta = estimate_cost_usd(
            self.model,
            input_tokens=inp,
            output_tokens=out,
            cache_read_input_tokens=cr,
            cache_creation_input_tokens=cw,
        )
        self.estimated_cost_usd = round(self.estimated_cost_usd + delta, 6)
        return delta

    def can_continue_step(self) -> tuple[bool, str | None]:
        if self.steps >= self.config.max_steps:
            reason = f"Max steps limit reached ({self.config.max_steps})."
            self.guardrail_events.append({"type": "max_steps", "reason": reason})
            return False, reason
        if self.estimated_cost_usd >= self.config.max_cost_usd:
            reason = (
                "Cost budget cap reached ("
                + f"USD {self.estimated_cost_usd:.4f} >= USD {self.config.max_cost_usd:.4f}"
                + ")."
            )
            self.guardrail_events.append({"type": "cost_budget_exceeded", "reason": reason})
            return False, reason
        return True, None

    def usage_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
        }
