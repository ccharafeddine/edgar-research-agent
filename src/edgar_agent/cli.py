"""Command-line interface for edgar-research-agent."""

from __future__ import annotations

from pathlib import Path

import argparse
import json
import sys
from typing import Sequence

from edgar_agent.agent import EdgarResearchAgent
from edgar_agent.config import Settings
from edgar_agent.edgar_client import EdgarClient
from edgar_agent.key_setup import run_setup_cli, run_setup_web
from edgar_agent.skills import default_skills_dir, list_skills



def _display_path(path_str: str) -> str:
    """Show run-log paths relative to the current folder when possible (portable, no machine-specific prefix)."""
    try:
        return str(Path(path_str).resolve().relative_to(Path.cwd().resolve()))
    except (ValueError, OSError):
        return str(path_str)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="edgar_agent",
        description="SEC EDGAR public-filings research agent and deterministic EDGAR/XBRL CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ask = sub.add_parser("ask", help="Run the full Claude research agent on a public-filings question.")
    p_ask.add_argument("question", type=str, help="Research question to investigate.")
    p_ask.add_argument("--skill", action="append", default=[], help="Activate a Claude Skill (repeatable, e.g. --skill filing-memo).")
    p_ask.add_argument("--model", type=str, default=None, help="Override Claude model ID for this run.")
    p_ask.add_argument("--json", action="store_true", help="Print full structured JSON result instead of Markdown memo.")

    sub.add_parser("skills", help="List available Claude Skills discovered in skills/*/SKILL.md.")

    p_search = sub.add_parser("search", help="Search SEC EDGAR filings without needing an Anthropic API key.")
    p_search.add_argument("query", type=str, help="Ticker, CIK, company name, or search term.")
    p_search.add_argument("--forms", nargs="+", default=None, help="Form types (e.g. 10-K 10-Q S-1).")
    p_search.add_argument("--limit", type=int, default=10, help="Max filings to return.")
    p_search.add_argument("--json", action="store_true", help="Print raw JSON output.")

    p_xbrl = sub.add_parser("xbrl", help="Fetch XBRL Company Facts metrics directly from SEC EDGAR.")
    p_xbrl.add_argument("ticker_or_cik", type=str, help="Ticker symbol, company name, or CIK.")
    p_xbrl.add_argument("metrics", nargs="+", help="Metric aliases (e.g. revenue operating_income net_income).")
    p_xbrl.add_argument("--forms", nargs="+", default=None, help="Form types (e.g. 10-K 10-Q).")
    p_xbrl.add_argument("--periods", type=int, default=4, help="Number of recent periods per metric.")
    p_xbrl.add_argument("--json", action="store_true", help="Print raw JSON output.")

    p_sec = sub.add_parser("section", help="Fetch and extract a named section from a specific SEC filing.")
    p_sec.add_argument("cik", type=str, help="Company CIK.")
    p_sec.add_argument("accession", type=str, help="SEC accession number.")
    p_sec.add_argument("section", nargs="?", default="summary", help="Section name (default: summary).")
    p_sec.add_argument("--max-chars", type=int, default=4000, help="Max characters to print.")
    p_sec.add_argument("--json", action="store_true", help="Print raw JSON output.")

    p_web = sub.add_parser("setup-web", help="Open a localhost-only masked web page to save ANTHROPIC_API_KEY into .env.")
    p_web.add_argument("--port", type=int, default=8765, help="Preferred localhost port (default: 8765).")
    p_web.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser.")

    sub.add_parser("setup", help="Interactive masked terminal prompt to save ANTHROPIC_API_KEY into .env.")

    return parser


def _fmt_number(val: object, unit: str) -> str:
    if isinstance(val, (int, float)):
        if unit == "USD" and abs(val) >= 1e9:
            return "$" + f"{val / 1e9:,.2f}B ({val:,.0f})"
        if unit == "USD" and abs(val) >= 1e6:
            return "$" + f"{val / 1e6:,.2f}M ({val:,.0f})"
        if abs(val) >= 1000:
            return f"{val:,.2f}"
        return f"{val:g}"
    return str(val)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()

    if args.command == "skills":
        specs = list_skills(default_skills_dir(settings.project_root))
        if not specs:
            print("No skills found.")
            return 0
        for s in specs:
            print(f"- {s.name}: {s.description} ({_display_path(str(s.path))})")
        return 0

    if args.command == "setup-web":
        run_setup_web(settings.project_root / ".env", port=args.port, open_browser=not args.no_browser)
        return 0

    if args.command == "setup":
        run_setup_cli(settings.project_root / ".env")
        return 0

    if args.command == "ask":
        if args.model:
            settings.anthropic_model = args.model
        agent = EdgarResearchAgent(settings=settings, skills=args.skill)
        try:
            res = agent.run(args.question)
        except (RuntimeError, KeyError) as exc:
            print(str(exc), file=sys.stderr)
            return 2

        if args.json:
            print(
                json.dumps(
                    {
                        "run_id": res.run_id,
                        "model": res.model,
                        "skills_used": res.skills_used,
                        "stopped_reason": res.stopped_reason,
                        "steps": res.steps,
                        "usage": res.usage,
                        "estimated_cost_usd": res.estimated_cost_usd,
                        "verification": res.verification,
                        "log_path": res.log_path,
                        "summary_path": res.summary_path,
                        "memo": res.memo,
                    },
                    indent=2,
                )
            )
        else:
            print(res.memo)
            print("\n---")
            print(
                f"Run ID: {res.run_id} | Model: {res.model} | Steps: {res.steps} | "
                f"Cost: USD {res.estimated_cost_usd:.4f} | Log: {_display_path(res.log_path)}"
            )
        return 0

    client = EdgarClient(
        user_agent=settings.edgar_user_agent,
        cache_db_path=settings.cache_db_path,
        min_interval_sec=settings.edgar_min_interval_sec,
    )

    if args.command == "search":
        data = client.search_filings(args.query, form_types=args.forms, limit=args.limit)
        if args.json:
            print(json.dumps(data, indent=2))
            return 0
        comp = data.get("company")
        if comp:
            print(f"Company: {comp['name']} (Ticker: {comp['ticker'] or 'N/A'}, CIK: {comp['cik']})")
        print(f"Found {data['count']} filings (source: {data['source']}):")
        for f in data["filings"]:
            print(
                f"  {f['filing_date']} | {f['form']:<6} | {f['accession_number']} | "
                f"report={f['report_date'] or 'N/A'} | {f['filing_url']}"
            )
        return 0

    if args.command == "xbrl":
        data = client.get_xbrl_facts(
            args.ticker_or_cik,
            metrics=args.metrics,
            form_types=args.forms,
            periods=args.periods,
        )
        if args.json:
            print(json.dumps(data, indent=2))
            return 0
        print(f"{data['company_name']} (Ticker: {data['ticker'] or 'N/A'}, CIK: {data['cik']})")
        if data["unknown_metrics"]:
            print(f"Unknown metrics: {', '.join(data['unknown_metrics'])}")
            print(f"Available: {', '.join(data['available_metrics'])}")
        for metric, rows in data["facts"].items():
            print(f"\n[{metric}]")
            if not rows:
                print("  (no records found)")
                continue
            for r in rows:
                val_str = _fmt_number(r["value"], r["unit"])
                print(
                    f"  {r['period_end']} ({r['period_type']}, {r['form']}) | "
                    f"{val_str} {r['unit']} | acc={r['accession_number']} | tag={r['xbrl_tag']}"
                )
        return 0

    if args.command == "section":
        data = client.fetch_filing_section(
            args.cik,
            args.accession,
            section=args.section,
            max_chars=args.max_chars,
        )
        if args.json:
            print(json.dumps(data, indent=2))
            return 0
        print(
            f"CIK {data['cik']} | Accession {data['accession_number']} | "
            f"Section '{data['section']}' (matched={data['matched_heading']}, "
            f"chars={data['returned_chars']}/{data['total_filing_chars']})"
        )
        print(f"URL: {data['doc_url']}\n")
        print(data["raw_text"])
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
