/**
 * Standalone rate-limited SEC EDGAR + XBRL Company Facts client in TypeScript.
 * Author: Chafic Charafeddine (ccharafeddine@protonmail.com)
 */

export const DEFAULT_USER_AGENT =
  process.env.EDGAR_USER_AGENT?.trim() ||
  "Chafic Charafeddine Research ccharafeddine@protonmail.com";

export const DEFAULT_FORMS = ["10-K", "10-Q", "S-1", "S-1/A", "8-K"];

const FLOW_METRICS = new Set([
  "revenue",
  "net_income",
  "operating_income",
  "gross_profit",
  "eps_diluted",
  "operating_cash_flow",
  "capex",
]);

export const METRIC_TAGS: Record<string, string[]> = {
  revenue: [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "Revenue",
  ],
  net_income: [
    "NetIncomeLoss",
    "ProfitLoss",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
  ],
  operating_income: [
    "OperatingIncomeLoss",
    "ProfitLossFromOperatingActivities",
  ],
  gross_profit: ["GrossProfit"],
  cash: [
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    "CashAndCashEquivalents",
  ],
  total_debt: [
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermDebtNoncurrent",
    "LongTermDebt",
    "ShortTermBorrowings",
    "DebtCurrent",
  ],
  shares_outstanding: [
    "CommonStockSharesOutstanding",
    "EntityCommonStockSharesOutstanding",
    "WeightedAverageNumberOfDilutedSharesOutstanding",
  ],
  eps_diluted: ["EarningsPerShareDiluted"],
  operating_cash_flow: [
    "NetCashProvidedByUsedInOperatingActivities",
    "CashFlowsFromUsedInOperatingActivities",
  ],
  capex: [
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
  ],
  total_assets: ["Assets"],
  stockholders_equity: [
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "Equity",
  ],
};

export interface CompanyEntry {
  cik: string;
  ticker: string;
  title: string;
}

export interface FilingRow {
  cik: string;
  company_name: string;
  ticker: string;
  form: string;
  filing_date: string;
  report_date: string;
  accession_number: string;
  primary_document: string;
  filing_url: string;
}

export interface XbrlFactRow {
  metric: string;
  value: number;
  unit: string;
  period_start: string | null;
  period_end: string;
  period_type: string;
  fiscal_year: number | null;
  fiscal_period: string | null;
  form: string;
  filed_date: string;
  accession_number: string;
  xbrl_tag: string;
}

export function formatCik(cik: string | number): string {
  const digits = String(cik).replace(/\D/g, "");
  if (!digits) throw new Error(`Invalid CIK: ${cik}`);
  return digits.padStart(10, "0");
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function scaleCandidates(value: number, unit: string): Array<{ val: number; note: string }> {
  const out: Array<{ val: number; note: string }> = [{ val: value, note: "exact" }];
  const u = (unit || "").trim().toLowerCase();
  if (/(billion|\bbn\b|usd_b|\$b)/i.test(u)) {
    out.push({ val: value * 1e9, note: "billions->units" });
  } else if (/(million|\bmm\b|\bmn\b|usd_m|\$m)/i.test(u)) {
    out.push({ val: value * 1e6, note: "millions->units" });
  } else if (/(thousand|usd_k|\$k)/i.test(u)) {
    out.push({ val: value * 1e3, note: "thousands->units" });
  } else if (u === "%" || u === "percent" || u === "pct") {
    out.push({ val: value / 100, note: "percent->decimal" });
    out.push({ val: value * 100, note: "decimal->percent" });
  }
  return out;
}

export class EdgarTsClient {
  private readonly userAgent: string;
  private readonly minIntervalMs: number;
  private lastRequestTs = 0;
  private tickersCache: CompanyEntry[] | null = null;
  private readonly submissionsCache = new Map<string, any>();
  private readonly factsCache = new Map<string, any>();

  constructor(opts?: { userAgent?: string; minIntervalMs?: number }) {
    this.userAgent = opts?.userAgent || DEFAULT_USER_AGENT;
    this.minIntervalMs = opts?.minIntervalMs ?? 150;
  }

  private async secFetchJson(url: string): Promise<any | null> {
    let lastErr: unknown = null;
    for (let attempt = 0; attempt < 4; attempt++) {
      const elapsed = Date.now() - this.lastRequestTs;
      if (elapsed < this.minIntervalMs) {
        await sleep(this.minIntervalMs - elapsed);
      }
      this.lastRequestTs = Date.now();
      try {
        const res = await fetch(url, {
          headers: {
            "User-Agent": this.userAgent,
            Accept: "application/json",
          },
        });
        if (res.status === 200) return await res.json();
        if (res.status === 404) return null;
        if (res.status === 429 || res.status >= 500) {
          await sleep(1000 * 2 ** attempt);
          continue;
        }
        throw new Error(`SEC EDGAR HTTP ${res.status} for ${url}`);
      } catch (err) {
        lastErr = err;
        await sleep(1000 * 2 ** attempt);
      }
    }
    throw lastErr instanceof Error ? lastErr : new Error(`SEC EDGAR request failed: ${url}`);
  }

  async getCompanyTickers(): Promise<CompanyEntry[]> {
    if (this.tickersCache) return this.tickersCache;
    const raw = await this.secFetchJson("https://www.sec.gov/files/company_tickers.json");
    if (!raw) throw new Error("Failed to fetch SEC company_tickers.json");
    this.tickersCache = Object.values(raw).map((item: any) => ({
      cik: formatCik(item.cik_str),
      ticker: String(item.ticker || "").toUpperCase(),
      title: String(item.title || ""),
    }));
    return this.tickersCache;
  }

  async resolveCompany(query: string): Promise<CompanyEntry | null> {
    const q = query.trim();
    if (!q) return null;
    const tickers = await this.getCompanyTickers();

    if (/^\d{1,10}$/.test(q)) {
      const cik10 = formatCik(q);
      return tickers.find((r) => r.cik === cik10) || { cik: cik10, ticker: "", title: "" };
    }
    const qUpper = q.toUpperCase();
    const byTicker = tickers.find((r) => r.ticker === qUpper);
    if (byTicker) return byTicker;

    const qLower = q.toLowerCase();
    const exact = tickers.find((r) => r.title.toLowerCase() === qLower);
    if (exact) return exact;
    const prefix = tickers.find((r) => r.title.toLowerCase().startsWith(qLower));
    if (prefix) return prefix;
    return tickers.find((r) => r.title.toLowerCase().includes(qLower)) || null;
  }

  async getSubmissions(cik: string | number): Promise<any> {
    const cik10 = formatCik(cik);
    const cached = this.submissionsCache.get(cik10);
    if (cached) return cached;
    const data = await this.secFetchJson(`https://data.sec.gov/submissions/CIK${cik10}.json`);
    if (!data) throw new Error(`No SEC submissions found for CIK ${cik10}`);
    this.submissionsCache.set(cik10, data);
    return data;
  }

  async getCompanyFacts(cik: string | number): Promise<any> {
    const cik10 = formatCik(cik);
    const cached = this.factsCache.get(cik10);
    if (cached) return cached;
    const data = await this.secFetchJson(`https://data.sec.gov/api/xbrl/companyfacts/CIK${cik10}.json`);
    if (!data) throw new Error(`No SEC XBRL companyfacts found for CIK ${cik10}`);
    this.factsCache.set(cik10, data);
    return data;
  }

  async searchFilings(query: string, formTypes?: string[], limit = 10) {
    const allowed = (formTypes && formTypes.length ? formTypes : DEFAULT_FORMS).map((f) =>
      f.trim().toUpperCase()
    );
    const allowedSet = new Set(allowed);
    const lim = Math.max(1, Math.min(limit, 50));

    const company = await this.resolveCompany(query);
    if (company) {
      const sub = await this.getSubmissions(company.cik);
      const recent = sub?.filings?.recent || {};
      const forms: string[] = recent.form || [];
      const dates: string[] = recent.filingDate || [];
      const reportDates: string[] = recent.reportDate || [];
      const accs: string[] = recent.accessionNumber || [];
      const docs: string[] = recent.primaryDocument || [];
      const cikInt = Number.parseInt(company.cik, 10);
      const companyName = sub?.name || company.title || "";
      const ticker = (sub?.tickers && sub.tickers[0]) || company.ticker || "";

      const filings: FilingRow[] = [];
      for (let i = 0; i < forms.length; i++) {
        const form = forms[i];
        if (!allowedSet.has(form.toUpperCase())) continue;
        const acc = accs[i];
        const doc = docs[i];
        filings.push({
          cik: company.cik,
          company_name: companyName,
          ticker,
          form,
          filing_date: dates[i] || "",
          report_date: reportDates[i] || "",
          accession_number: acc,
          primary_document: doc,
          filing_url: `https://www.sec.gov/Archives/edgar/data/${cikInt}/${acc.replace(/-/g, "")}/${doc}`,
        });
        if (filings.length >= lim) break;
      }
      return {
        query,
        source: "submissions",
        company: { cik: company.cik, ticker, name: companyName },
        form_types: allowed,
        count: filings.length,
        filings,
      };
    }

    // Fallback: SEC EFTS full-text search
    const params = new URLSearchParams({
      q: `"${query}"`,
      forms: allowed.join(","),
      from: "0",
      size: String(lim),
    });
    const efts = await this.secFetchJson(`https://efts.sec.gov/LATEST/search-index?${params.toString()}`);
    const hits: any[] = efts?.hits?.hits || [];
    const filings: FilingRow[] = [];
    for (const h of hits) {
      const src = h._source || {};
      const form = String(src.form || "");
      if (allowedSet.size && !allowedSet.has(form.toUpperCase())) continue;
      const ciks: string[] = src.ciks || [];
      const cik10 = ciks.length ? formatCik(ciks[0]) : "";
      const acc = String(src.adsh || "");
      filings.push({
        cik: cik10,
        company_name: String((src.display_names && src.display_names[0]) || ""),
        ticker: "",
        form,
        filing_date: String(src.file_date || ""),
        report_date: String(src.period_ending || ""),
        accession_number: acc,
        primary_document: "",
        filing_url:
          cik10 && acc
            ? `https://www.sec.gov/Archives/edgar/data/${Number.parseInt(cik10, 10)}/${acc.replace(/-/g, "")}/${acc}-index.htm`
            : "",
      });
      if (filings.length >= lim) break;
    }
    return {
      query,
      source: "efts",
      company: null,
      form_types: allowed,
      count: filings.length,
      filings,
    };
  }

  async getXbrlFacts(
    tickerOrCik: string,
    metrics: string[],
    formTypes?: string[],
    periods = 4
  ) {
    const company = await this.resolveCompany(tickerOrCik);
    if (!company) throw new Error(`Could not resolve ticker or CIK: ${tickerOrCik}`);

    const raw = await this.getCompanyFacts(company.cik);
    const factsRoot = raw?.facts || {};
    const entityName = raw?.entityName || company.title || "";
    const allowedSet = new Set(
      (formTypes && formTypes.length ? formTypes : ["10-K", "10-Q", "S-1", "S-1/A"]).map((f) =>
        f.trim().toUpperCase()
      )
    );
    const maxPeriods = Math.max(1, Math.min(periods, 20));

    const facts: Record<string, XbrlFactRow[]> = {};
    const unknownMetrics: string[] = [];

    for (const rawMetric of metrics) {
      const metric = rawMetric.trim().toLowerCase();
      const tags = METRIC_TAGS[metric];
      if (!tags) {
        unknownMetrics.push(rawMetric);
        facts[metric] = [];
        continue;
      }

      const isFlow = FLOW_METRICS.has(metric);
      const dedupe = new Map<string, { rank: number; filed: string; row: XbrlFactRow }>();

      for (let rank = 0; rank < tags.length; rank++) {
        const tag = tags[rank];
        for (const taxonomy of ["us-gaap", "ifrs-full", "dei"]) {
          const unitsMap = factsRoot?.[taxonomy]?.[tag]?.units;
          if (!unitsMap) continue;
          for (const [unitName, entries] of Object.entries<any>(unitsMap)) {
            if (!Array.isArray(entries)) continue;
            for (const entry of entries) {
              const form = String(entry.form || "").toUpperCase();
              if (allowedSet.size && !allowedSet.has(form)) continue;
              if (entry.val === undefined || entry.val === null || !entry.end) continue;

              const endStr = String(entry.end);
              const startStr = entry.start ? String(entry.start) : null;
              let periodType = "INSTANT";

              if (isFlow) {
                if (!startStr) continue;
                const dDays = Math.round(
                  (Date.parse(endStr) - Date.parse(startStr)) / (1000 * 60 * 60 * 24)
                );
                if (dDays >= 330 && dDays <= 385) periodType = "FY";
                else if (dDays >= 75 && dDays <= 105) periodType = "3M";
                else if (dDays >= 165 && dDays <= 195) periodType = "6M";
                else if (dDays >= 255 && dDays <= 290) periodType = "9M";
                else continue;
                if (form === "10-K" && periodType !== "FY") continue;
              }

              const key = `${endStr}|${periodType}`;
              const filed = String(entry.filed || "");
              const row: XbrlFactRow = {
                metric,
                value: Number(entry.val),
                unit: unitName,
                period_start: startStr,
                period_end: endStr,
                period_type: periodType,
                fiscal_year: entry.fy ?? null,
                fiscal_period: entry.fp ?? null,
                form,
                filed_date: filed,
                accession_number: String(entry.accn || ""),
                xbrl_tag: `${taxonomy}:${tag}`,
              };

              const existing = dedupe.get(key);
              if (
                !existing ||
                rank < existing.rank ||
                (rank === existing.rank && filed > existing.filed)
              ) {
                dedupe.set(key, { rank, filed, row });
              }
            }
          }
        }
      }

      facts[metric] = Array.from(dedupe.values())
        .map((x) => x.row)
        .sort((a, b) =>
          b.period_end !== a.period_end
            ? b.period_end.localeCompare(a.period_end)
            : b.filed_date.localeCompare(a.filed_date)
        )
        .slice(0, maxPeriods);
    }

    return {
      cik: company.cik,
      ticker: company.ticker,
      company_name: entityName,
      form_types: Array.from(allowedSet).sort(),
      periods_requested: maxPeriods,
      unknown_metrics: unknownMetrics,
      available_metrics: Object.keys(METRIC_TAGS).sort(),
      facts,
    };
  }

  async verifyFinancialClaim(input: {
    tickerOrCik: string;
    metric: string;
    claimedValue: number;
    unit?: string;
    periodEnd?: string;
    formTypes?: string[];
    relTol?: number;
  }) {
    const relTol = input.relTol ?? 0.005;
    const unit = input.unit || "USD";
    const res = await this.getXbrlFacts(
      input.tickerOrCik,
      [input.metric],
      input.formTypes || ["10-K", "10-Q"],
      10
    );
    const metricKey = input.metric.trim().toLowerCase();
    const rows = res.facts[metricKey] || [];
    const filtered = input.periodEnd
      ? rows.filter((r) => r.period_end.startsWith(input.periodEnd!))
      : rows;

    if (!filtered.length) {
      return {
        status: "unverified" as const,
        ticker: res.ticker,
        cik: res.cik,
        metric: metricKey,
        claimed_value: input.claimedValue,
        claimed_unit: unit,
        matched_value: null,
        accession_number: null,
        period_end: null,
        relative_diff: null,
        reason: `No XBRL records found for ${input.tickerOrCik} metric '${metricKey}'${input.periodEnd ? ` matching period '${input.periodEnd}'` : ""}.`,
      };
    }

    const candidates = scaleCandidates(input.claimedValue, unit);

    for (const row of filtered) {
      for (const c of candidates) {
        const diff = Math.abs(c.val - row.value);
        const tol = Math.max(1e-4, relTol * Math.abs(row.value));
        if (diff <= tol) {
          const relDiff = row.value === 0 ? 0 : diff / Math.abs(row.value);
          return {
            status: "verified" as const,
            ticker: res.ticker,
            cik: res.cik,
            metric: metricKey,
            claimed_value: input.claimedValue,
            claimed_unit: unit,
            matched_value: row.value,
            matched_unit: row.unit,
            period_end: row.period_end,
            form: row.form,
            accession_number: row.accession_number,
            xbrl_tag: row.xbrl_tag,
            scale_note: c.note,
            relative_diff: Number(relDiff.toFixed(6)),
            reason: "Matched live SEC EDGAR XBRL fact within tolerance.",
          };
        }
      }
    }

    const closest = filtered[0];
    const bestCand = candidates.reduce((best, cur) =>
      Math.abs(cur.val - closest.value) < Math.abs(best.val - closest.value) ? cur : best
    );
    const relDiff =
      closest.value === 0
        ? Math.abs(bestCand.val)
        : Math.abs(bestCand.val - closest.value) / Math.abs(closest.value);

    return {
      status: "mismatch" as const,
      ticker: res.ticker,
      cik: res.cik,
      metric: metricKey,
      claimed_value: input.claimedValue,
      claimed_unit: unit,
      matched_value: closest.value,
      matched_unit: closest.unit,
      period_end: closest.period_end,
      form: closest.form,
      accession_number: closest.accession_number,
      xbrl_tag: closest.xbrl_tag,
      relative_diff: Number(relDiff.toFixed(6)),
      reason: `Claimed ${input.claimedValue} (${unit}) does not match live SEC EDGAR ${metricKey}=${closest.value} (${closest.unit}) for period ${closest.period_end} (accession ${closest.accession_number}, rel_diff=${(relDiff * 100).toFixed(2)}%).`,
    };
  }
}
