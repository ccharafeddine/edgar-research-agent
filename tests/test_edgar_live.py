"""Live SEC EDGAR & XBRL integration tests + SQLite cache verification."""

from __future__ import annotations

from pathlib import Path

from edgar_agent.edgar_client import EdgarClient


def test_search_filings_aapl_10k(tmp_path: Path) -> None:
    client = EdgarClient(cache_db_path=tmp_path / "cache.db")
    res = client.search_filings("AAPL", form_types=["10-K"], limit=3)

    assert res["source"] == "submissions"
    assert res["company"]["cik"] == "0000320193"
    assert res["count"] >= 1
    first = res["filings"][0]
    assert first["form"] == "10-K"
    assert first["accession_number"]
    assert first["filing_url"].startswith("https://www.sec.gov/Archives/edgar/data/320193/")


def test_xbrl_facts_and_section_and_sqlite_cache_hits(tmp_path: Path) -> None:
    db_path = tmp_path / "cache.db"
    client = EdgarClient(cache_db_path=db_path)

    # 1. XBRL facts lookup (live)
    facts_res = client.get_xbrl_facts(
        "AAPL",
        metrics=["revenue", "operating_income", "net_income"],
        form_types=["10-K"],
        periods=3,
    )
    assert facts_res["cik"] == "0000320193"
    rev_rows = facts_res["facts"]["revenue"]
    op_rows = facts_res["facts"]["operating_income"]
    assert len(rev_rows) >= 2
    assert len(op_rows) >= 2
    assert rev_rows[0]["value"] > 100_000_000_000  # Apple annual revenue > $100B
    assert rev_rows[0]["unit"] == "USD"
    assert rev_rows[0]["accession_number"]
    assert rev_rows[0]["period_end"] >= rev_rows[1]["period_end"]

    # 2. Fetch filing section (live)
    acc = rev_rows[0]["accession_number"]
    sec = client.fetch_filing_section("0000320193", acc, section="item_1a", max_chars=3000)
    assert sec["returned_chars"] > 500
    assert "risk" in sec["raw_text"].lower() or sec["matched_heading"] is True

    # 3. Verify SQLite cache hits on repeat calls (zero additional HTTP requests)
    http_before = client.stats["http_requests"]
    hits_before = client.stats["cache_hits"]

    facts_cached = client.get_xbrl_facts(
        "AAPL",
        metrics=["revenue", "operating_income"],
        form_types=["10-K"],
        periods=2,
    )
    sec_cached = client.fetch_filing_section("0000320193", acc, section="item_1a", max_chars=3000)

    assert facts_cached["facts"]["revenue"][0]["value"] == rev_rows[0]["value"]
    assert sec_cached["raw_text"] == sec["raw_text"]
    assert client.stats["http_requests"] == http_before
    assert client.stats["cache_hits"] > hits_before
