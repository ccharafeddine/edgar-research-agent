"""Rate-limited SEC EDGAR & XBRL client with SQLite caching and section extraction.

Adapts proven SEC EDGAR access, XBRL tag-alias mapping, and HTML cleaning patterns
for general public-filings research across 10-K, 10-Q, S-1, S-1/A, and 8-K filings.
"""

from __future__ import annotations

import datetime as dt
import html as html_lib
import json
import re
import sqlite3
import time
import warnings
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

DEFAULT_FORMS = ("10-K", "10-Q", "S-1", "S-1/A", "8-K")

COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
EFTS_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"

FLOW_METRICS = {
    "revenue",
    "net_income",
    "operating_income",
    "gross_profit",
    "eps_diluted",
    "operating_cash_flow",
    "capex",
}

POINT_IN_TIME_METRICS = {
    "cash",
    "total_debt",
    "shares_outstanding",
    "total_assets",
    "stockholders_equity",
}

# Ordered by preference within us-gaap / ifrs-full / dei taxonomies
METRIC_TAGS: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "Revenue",
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ],
    "operating_income": [
        "OperatingIncomeLoss",
        "ProfitLossFromOperatingActivities",
    ],
    "gross_profit": [
        "GrossProfit",
    ],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndCashEquivalents",
    ],
    "total_debt": [
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "ShortTermBorrowings",
        "DebtCurrent",
    ],
    "shares_outstanding": [
        "CommonStockSharesOutstanding",
        "EntityCommonStockSharesOutstanding",
        "WeightedAverageNumberOfDilutedSharesOutstanding",
    ],
    "eps_diluted": [
        "EarningsPerShareDiluted",
    ],
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "CashFlowsFromUsedInOperatingActivities",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    ],
    "total_assets": [
        "Assets",
    ],
    "stockholders_equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "Equity",
    ],
}

SECTION_PATTERNS: dict[str, tuple[list[str], list[str]]] = {
    # 10-K / 10-Q
    "item_1": (
        [r"item\s+1\.?\s+business\b", r"\bitem\s+1\b(?!a)"],
        [r"item\s+1a\.?\s+risk\s+factors", r"item\s+1b\.?", r"item\s+2\.?"],
    ),
    "business": (
        [r"item\s+1\.?\s+business\b"],
        [r"item\s+1a\.?\s+risk\s+factors", r"item\s+1b\.?", r"item\s+2\.?"],
    ),
    "item_1a": (
        [r"item\s+1a\.?\s+risk\s+factors", r"\bitem\s+1a\b"],
        [r"item\s+1b\.?", r"item\s+1c\.?", r"item\s+2\.?"],
    ),
    "risk_factors": (
        [r"item\s+1a\.?\s+risk\s+factors", r"\brisk\s+factors\b"],
        [r"item\s+1b\.?", r"item\s+1c\.?", r"item\s+2\.?", r"\buse\s+of\s+proceeds\b", r"\bforward-looking\s+statements\b"],
    ),
    "item_7": (
        [
            r"item\s+7\.?\s+management['’]?s\s+discussion\s+and\s+analysis",
            r"item\s+2\.?\s+management['’]?s\s+discussion\s+and\s+analysis",
        ],
        [r"item\s+7a\.?", r"item\s+8\.?", r"item\s+3\.?"],
    ),
    "mda": (
        [
            r"item\s+7\.?\s+management['’]?s\s+discussion\s+and\s+analysis",
            r"item\s+2\.?\s+management['’]?s\s+discussion\s+and\s+analysis",
            r"management['’]?s\s+discussion\s+and\s+analysis\s+of\s+financial\s+condition",
        ],
        [r"item\s+7a\.?", r"item\s+8\.?", r"item\s+3\.?", r"\bquantitative\s+and\s+qualitative\s+disclosures\b"],
    ),
    "item_8": (
        [r"item\s+8\.?\s+financial\s+statements"],
        [r"item\s+9\.?", r"item\s+9a\.?"],
    ),
    "financial_statements": (
        [r"item\s+8\.?\s+financial\s+statements", r"consolidated\s+statements\s+of\s+operations"],
        [r"item\s+9\.?", r"item\s+9a\.?"],
    ),
    # S-1 / S-1/A
    "summary": (
        [r"\bprospectus\s+summary\b", r"item\s+1\.?\s+business\b"],
        [r"\brisk\s+factors\b", r"item\s+1a\.?"],
    ),
    "prospectus_summary": (
        [r"\bprospectus\s+summary\b"],
        [r"\brisk\s+factors\b", r"\bthe\s+offering\b"],
    ),
    "use_of_proceeds": (
        [r"\buse\s+of\s+proceeds\b"],
        [r"\bdividend\s+policy\b", r"\bcapitalization\b", r"\bdilution\b"],
    ),
    "offering_terms": (
        [r"\bthe\s+offering\b", r"\bdescription\s+of\s+capital\s+stock\b"],
        [r"\brisk\s+factors\b", r"\buse\s+of\s+proceeds\b", r"\bdividend\s+policy\b"],
    ),
}


def format_cik(cik: int | str) -> str:
    digits = re.sub(r"\D", "", str(cik))
    if not digits:
        raise ValueError(f"Invalid CIK: {cik!r}")
    return digits.zfill(10)


def clean_html_text(raw_html: str) -> str:
    """Convert SEC HTML/iXBRL filing markup into readable plain text."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(raw_html, "lxml")
    for tag in soup(["script", "style", "noscript", "ix:header", "ix:hidden"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    text = html_lib.unescape(text).replace("\xa0", " ").replace("\u200b", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)


class EdgarClient:
    """Rate-limited SEC EDGAR + XBRL client backed by a local SQLite cache."""

    def __init__(
        self,
        *,
        user_agent: str = "Chafic Charafeddine Research ccharafeddine@protonmail.com",
        cache_db_path: Path | str = "data/edgar_cache.db",
        min_interval_sec: float = 0.15,
        timeout_sec: int = 30,
        max_retries: int = 4,
    ) -> None:
        self.user_agent = user_agent
        self.cache_db_path = Path(cache_db_path)
        self.cache_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.min_interval_sec = min_interval_sec
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries
        self._last_request_ts = 0.0

        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Encoding": "gzip, deflate",
            }
        )
        self.stats: dict[str, int] = {
            "http_requests": 0,
            "cache_hits": 0,
            "cache_misses": 0,
        }
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.cache_db_path), timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv_cache (
                    key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS filing_docs (
                    cik TEXT NOT NULL,
                    accession TEXT NOT NULL,
                    doc_url TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    PRIMARY KEY (cik, accession)
                );
                """
            )

    def _cache_get(self, key: str) -> Any | None:
        with self._connect() as con:
            row = con.execute("SELECT payload FROM kv_cache WHERE key = ?", (key,)).fetchone()
        if row is not None:
            self.stats["cache_hits"] += 1
            return json.loads(row["payload"])
        self.stats["cache_misses"] += 1
        return None

    def _cache_set(self, key: str, value: Any) -> None:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO kv_cache (key, payload, fetched_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), now),
            )

    def _doc_cache_get(self, cik10: str, accession: str) -> dict[str, str] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT doc_url, raw_text, fetched_at FROM filing_docs WHERE cik = ? AND accession = ?",
                (cik10, accession),
            ).fetchone()
        if row is not None:
            self.stats["cache_hits"] += 1
            return {
                "doc_url": row["doc_url"],
                "raw_text": row["raw_text"],
                "fetched_at": row["fetched_at"],
            }
        self.stats["cache_misses"] += 1
        return None

    def _doc_cache_set(self, cik10: str, accession: str, doc_url: str, raw_text: str) -> None:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO filing_docs (cik, accession, doc_url, raw_text, fetched_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cik10, accession, doc_url, raw_text, now),
            )

    def _sec_get(self, url: str, params: dict[str, Any] | None = None) -> requests.Response | None:
        """Polite rate-limited GET with exponential backoff on 429/5xx."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            elapsed = time.monotonic() - self._last_request_ts
            wait = self.min_interval_sec - elapsed
            if wait > 0:
                time.sleep(wait)
            self._last_request_ts = time.monotonic()
            self.stats["http_requests"] += 1
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout_sec)
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(1.0 * (2**attempt))
                continue

            if resp.status_code == 200:
                return resp
            if resp.status_code == 404:
                return None
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if (retry_after and retry_after.isdigit()) else (1.0 * (2**attempt))
                time.sleep(min(delay, 16.0))
                continue
            resp.raise_for_status()

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"SEC EDGAR request failed after {self.max_retries} attempts: {url}")

    def get_company_tickers(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Load cached SEC company_tickers.json list."""
        cache_key = "company_tickers_v1"
        if not force_refresh:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        resp = self._sec_get(COMPANY_TICKERS_URL)
        if resp is None:
            raise RuntimeError("Could not download SEC company_tickers.json")
        raw = resp.json()
        entries = [
            {
                "cik": format_cik(item["cik_str"]),
                "ticker": str(item.get("ticker", "")).upper(),
                "title": str(item.get("title", "")),
            }
            for item in raw.values()
        ]
        self._cache_set(cache_key, entries)
        return entries

    def resolve_company(self, query: str) -> dict[str, Any] | None:
        """Resolve a ticker symbol, CIK, or company name to {cik, ticker, title}."""
        q = query.strip()
        if not q:
            return None

        tickers = self.get_company_tickers()

        # Direct CIK match
        if re.fullmatch(r"\d{1,10}", q):
            cik10 = format_cik(q)
            for row in tickers:
                if row["cik"] == cik10:
                    return row
            return {"cik": cik10, "ticker": "", "title": ""}

        q_upper = q.upper()
        for row in tickers:
            if row["ticker"] == q_upper:
                return row

        q_lower = q.lower()
        # Exact title match
        for row in tickers:
            if row["title"].lower() == q_lower:
                return row
        # Prefix title match
        for row in tickers:
            if row["title"].lower().startswith(q_lower):
                return row
        # Word-boundary substring match
        pattern = re.compile(rf"\b{re.escape(q_lower)}\b", re.I)
        for row in tickers:
            if pattern.search(row["title"]):
                return row
        return None

    def get_submissions(self, cik: str | int, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch and cache SEC submissions JSON for a CIK."""
        cik10 = format_cik(cik)
        cache_key = f"submissions:{cik10}"
        if not force_refresh:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        resp = self._sec_get(SUBMISSIONS_URL.format(cik10=cik10))
        if resp is None:
            raise ValueError(f"No SEC submissions found for CIK {cik10}")
        data = resp.json()
        self._cache_set(cache_key, data)
        return data

    def get_company_facts(self, cik: str | int, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch and cache SEC XBRL companyfacts JSON for a CIK."""
        cik10 = format_cik(cik)
        cache_key = f"companyfacts:{cik10}"
        if not force_refresh:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        resp = self._sec_get(COMPANYFACTS_URL.format(cik10=cik10))
        if resp is None:
            raise ValueError(f"No SEC XBRL companyfacts found for CIK {cik10}")
        data = resp.json()
        self._cache_set(cache_key, data)
        return data

    def search_filings(
        self,
        query: str,
        form_types: list[str] | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search SEC filings by ticker, CIK, company name, or EFTS full-text query."""
        allowed_forms = [f.strip().upper() for f in (form_types or list(DEFAULT_FORMS)) if f.strip()]
        allowed_set = set(allowed_forms)
        limit = max(1, min(int(limit), 50))

        company = self.resolve_company(query)
        if company is not None:
            sub = self.get_submissions(company["cik"])
            recent = sub.get("filings", {}).get("recent", {})
            forms = recent.get("form", [])
            dates = recent.get("filingDate", [])
            report_dates = recent.get("reportDate", [])
            accs = recent.get("accessionNumber", [])
            docs = recent.get("primaryDocument", [])
            cik_int = int(company["cik"])
            company_name = sub.get("name") or company.get("title") or ""
            ticker = (sub.get("tickers") or [company.get("ticker", "")])[0] if (sub.get("tickers") or company.get("ticker")) else ""

            results: list[dict[str, Any]] = []
            for i, form in enumerate(forms):
                if form.upper() not in allowed_set:
                    continue
                acc = accs[i]
                doc = docs[i]
                url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc.replace('-', '')}/{doc}"
                results.append(
                    {
                        "cik": company["cik"],
                        "company_name": company_name,
                        "ticker": ticker,
                        "form": form,
                        "filing_date": dates[i] if i < len(dates) else "",
                        "report_date": report_dates[i] if i < len(report_dates) else "",
                        "accession_number": acc,
                        "primary_document": doc,
                        "filing_url": url,
                    }
                )
                if len(results) >= limit:
                    break
            return {
                "query": query,
                "source": "submissions",
                "company": {
                    "cik": company["cik"],
                    "ticker": ticker,
                    "name": company_name,
                },
                "form_types": allowed_forms,
                "count": len(results),
                "filings": results,
            }

        # Fallback: SEC EFTS full-text search (covers pre-IPO S-1 filers & topic queries)
        params = {
            "q": f'"{query}"',
            "forms": ",".join(allowed_forms),
            "from": 0,
            "size": limit,
        }
        resp = self._sec_get(EFTS_SEARCH_URL, params=params)
        hits = resp.json().get("hits", {}).get("hits", []) if resp is not None else []
        results = []
        for h in hits:
            src = h.get("_source", {})
            form = str(src.get("form", ""))
            if allowed_set and form.upper() not in allowed_set:
                continue
            ciks = src.get("ciks") or []
            cik10 = format_cik(ciks[0]) if ciks else ""
            names = src.get("display_names") or [""]
            acc = str(src.get("adsh", ""))
            results.append(
                {
                    "cik": cik10,
                    "company_name": names[0],
                    "ticker": "",
                    "form": form,
                    "filing_date": str(src.get("file_date", "")),
                    "report_date": str(src.get("period_ending", "")),
                    "accession_number": acc,
                    "primary_document": "",
                    "filing_url": (
                        f"https://www.sec.gov/Archives/edgar/data/{int(cik10)}/{acc.replace('-', '')}/{acc}-index.htm"
                        if cik10 and acc
                        else ""
                    ),
                }
            )
            if len(results) >= limit:
                break
        return {
            "query": query,
            "source": "efts",
            "company": None,
            "form_types": allowed_forms,
            "count": len(results),
            "filings": results,
        }

    def get_xbrl_facts(
        self,
        ticker_or_cik: str,
        metrics: list[str],
        form_types: list[str] | None = None,
        periods: int = 4,
    ) -> dict[str, Any]:
        """Extract standardized XBRL facts for one or more metric aliases."""
        company = self.resolve_company(ticker_or_cik)
        if company is None:
            raise ValueError(f"Could not resolve ticker or CIK: {ticker_or_cik!r}")
        cik10 = company["cik"]
        raw_facts = self.get_company_facts(cik10)
        facts_root = raw_facts.get("facts", {})
        entity_name = raw_facts.get("entityName") or company.get("title") or ""

        allowed_forms = {f.strip().upper() for f in (form_types or ["10-K", "10-Q", "S-1", "S-1/A"]) if f.strip()}
        periods = max(1, min(int(periods), 20))

        extracted: dict[str, list[dict[str, Any]]] = {}
        unknown_metrics: list[str] = []

        for raw_metric in metrics:
            metric = raw_metric.strip().lower()
            if metric not in METRIC_TAGS:
                unknown_metrics.append(raw_metric)
                extracted[metric] = []
                continue

            tags = METRIC_TAGS[metric]
            is_flow = metric in FLOW_METRICS
            candidates_by_key: dict[tuple[str, str], tuple[int, str, dict[str, Any]]] = {}

            for tag_rank, tag in enumerate(tags):
                for taxonomy in ("us-gaap", "ifrs-full", "dei"):
                    tag_obj = facts_root.get(taxonomy, {}).get(tag)
                    if not tag_obj:
                        continue
                    units_map = tag_obj.get("units", {})
                    for unit_name, entries in units_map.items():
                        for entry in entries:
                            form = str(entry.get("form", "")).upper()
                            if allowed_forms and form not in allowed_forms:
                                continue
                            val = entry.get("val")
                            end_str = entry.get("end")
                            if val is None or not end_str:
                                continue

                            start_str = entry.get("start") or ""
                            period_type = "INSTANT"
                            if is_flow:
                                if not start_str:
                                    continue
                                try:
                                    d_days = (dt.date.fromisoformat(end_str) - dt.date.fromisoformat(start_str)).days
                                except ValueError:
                                    continue
                                if 330 <= d_days <= 385:
                                    period_type = "FY"
                                elif 75 <= d_days <= 105:
                                    period_type = "3M"
                                elif 165 <= d_days <= 195:
                                    period_type = "6M"
                                elif 255 <= d_days <= 290:
                                    period_type = "9M"
                                else:
                                    continue
                                if form == "10-K" and period_type != "FY":
                                    continue

                            dedupe_key = (end_str, period_type)
                            filed_str = str(entry.get("filed", ""))
                            record = {
                                "metric": metric,
                                "value": val,
                                "unit": unit_name,
                                "period_start": start_str or None,
                                "period_end": end_str,
                                "period_type": period_type,
                                "fiscal_year": entry.get("fy"),
                                "fiscal_period": entry.get("fp"),
                                "form": form,
                                "filed_date": filed_str,
                                "accession_number": str(entry.get("accn", "")),
                                "xbrl_tag": f"{taxonomy}:{tag}",
                            }

                            existing = candidates_by_key.get(dedupe_key)
                            if existing is None or (
                                (tag_rank < existing[0]) or (tag_rank == existing[0] and filed_str > existing[1])
                            ):
                                candidates_by_key[dedupe_key] = (tag_rank, filed_str, record)

            sorted_items = sorted(
                (item[2] for item in candidates_by_key.values()),
                key=lambda r: (r["period_end"], r["filed_date"]),
                reverse=True,
            )[:periods]
            extracted[metric] = sorted_items

        return {
            "cik": cik10,
            "ticker": company.get("ticker", ""),
            "company_name": entity_name,
            "form_types": sorted(allowed_forms),
            "periods_requested": periods,
            "unknown_metrics": unknown_metrics,
            "available_metrics": sorted(METRIC_TAGS.keys()),
            "facts": extracted,
        }

    def _resolve_primary_doc_url(self, cik10: str, accession_number: str) -> str:
        """Find primary HTML document URL for a given CIK and accession number."""
        cik_int = int(cik10)
        acc_clean = accession_number.strip()
        acc_nodash = acc_clean.replace("-", "")

        try:
            sub = self.get_submissions(cik10)
            recent = sub.get("filings", {}).get("recent", {})
            accs = recent.get("accessionNumber", [])
            docs = recent.get("primaryDocument", [])
            for acc, doc in zip(accs, docs):
                if acc == acc_clean and doc:
                    return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
        except Exception:
            pass

        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{acc_clean}-index.htm"
        resp = self._sec_get(index_url)
        if resp is None:
            raise ValueError(f"Could not locate filing index for CIK {cik10} accession {acc_clean}")

        soup = BeautifulSoup(resp.text, "lxml")
        for tr in soup.select("table.tableFile tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) >= 3 and tds[2].a:
                href = tds[2].a.get("href", "").replace("/ix?doc=", "")
                if href.lower().endswith((".htm", ".html", ".txt")):
                    return "https://www.sec.gov" + href if href.startswith("/") else href
        raise ValueError(f"No primary HTML document found in index for {acc_clean}")

    def get_filing_text(self, cik: str | int, accession_number: str, force_refresh: bool = False) -> tuple[str, str]:
        """Download (or load from SQLite cache) clean plain text for a filing."""
        cik10 = format_cik(cik)
        acc = accession_number.strip()

        if not force_refresh:
            cached = self._doc_cache_get(cik10, acc)
            if cached is not None:
                return cached["doc_url"], cached["raw_text"]

        doc_url = self._resolve_primary_doc_url(cik10, acc)
        resp = self._sec_get(doc_url)
        if resp is None:
            raise ValueError(f"Filing document returned 404: {doc_url}")

        raw_text = clean_html_text(resp.text)
        self._doc_cache_set(cik10, acc, doc_url, raw_text)
        return doc_url, raw_text

    def extract_section(self, full_text: str, section: str, max_chars: int = 12000) -> tuple[str, bool]:
        """Extract a named filing section from cleaned plain text.

        Scores candidate heading matches to skip Table-of-Contents rows (short lines,
        page numbers, or clustered Item headings) and jump directly to body prose.
        Returns (excerpt_text, matched_exact_section).
        """
        sec_key = section.strip().lower().replace(" ", "_").replace("-", "_")
        max_chars = max(500, min(int(max_chars), 50000))

        if sec_key in ("full", "all", "cover"):
            return full_text[:max_chars], True

        spec = SECTION_PATTERNS.get(sec_key)
        if spec is None:
            m = re.search(re.escape(section.strip()), full_text, re.I)
            if m:
                return full_text[m.start() : m.start() + max_chars], True
            return full_text[:max_chars], False

        start_patterns, end_patterns = spec
        toc_heading_re = re.compile(
            r"(?:\bitem\s+\d+[a-z]?\.?|\brisk\s+factors\b|\buse\s+of\s+proceeds\b|\btable\s+of\s+contents\b)",
            re.I,
        )

        def _score_match(m: re.Match[str], total_matches: int) -> tuple[int, int]:
            lookahead = full_text[m.end() : m.end() + 600]
            lines = [ln.strip() for ln in lookahead.splitlines() if ln.strip()][:8]
            score = 0
            # Penalize TOC lines: standalone page number right after heading
            if lines and re.fullmatch(r"\d{1,3}", lines[0]):
                score -= 50
            if len(lines) >= 2 and re.fullmatch(r"\d{1,3}", lines[1]):
                score -= 30
            # Penalize clustered headings (classic Table of Contents)
            heading_hits = len(toc_heading_re.findall(lookahead[:350]))
            if heading_hits >= 2:
                score -= 40
            # Reward genuine prose paragraphs
            avg_len = (sum(len(ln) for ln in lines) / len(lines)) if lines else 0
            if avg_len >= 60:
                score += 35
            elif avg_len >= 35:
                score += 15
            # Slight preference for body occurrences past cover/TOC when multiple matches exist
            if total_matches > 1 and m.start() > min(4000, int(len(full_text) * 0.03)):
                score += 10
            return (score, m.start())

        all_matches: list[re.Match[str]] = []
        for pat in start_patterns:
            all_matches.extend(re.finditer(pat, full_text, re.I))
        best_start: int | None = None
        if all_matches:
            scored = [(_score_match(m, len(all_matches)), m) for m in all_matches]
            scored.sort(key=lambda item: (-item[0][0], item[0][1]))
            best_start = scored[0][1].start()

        if best_start is None:
            return full_text[:max_chars], False

        tail = full_text[best_start:]
        end_offset = len(tail)
        search_from = min(200, len(tail))
        for end_pat in end_patterns:
            em = re.search(end_pat, tail[search_from:], re.I)
            if em:
                candidate_end = search_from + em.start()
                if candidate_end > 400:
                    end_offset = min(end_offset, candidate_end)

        excerpt = tail[: min(end_offset, max_chars)].strip()
        return excerpt, True

    def fetch_filing_section(
        self,
        cik: str | int,
        accession_number: str,
        section: str = "summary",
        max_chars: int = 12000,
    ) -> dict[str, Any]:
        """Fetch a filing (cached) and return the extracted section."""
        cik10 = format_cik(cik)
        doc_url, full_text = self.get_filing_text(cik10, accession_number)
        excerpt, matched = self.extract_section(full_text, section=section, max_chars=max_chars)
        return {
            "cik": cik10,
            "accession_number": accession_number.strip(),
            "section": section,
            "matched_heading": matched,
            "doc_url": doc_url,
            "total_filing_chars": len(full_text),
            "returned_chars": len(excerpt),
            "truncated": len(excerpt) >= max_chars,
            "raw_text": excerpt,
        }
