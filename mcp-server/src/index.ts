/**
 * Standalone TypeScript MCP Server (stdio) for SEC EDGAR filings, XBRL facts, and claim verification.
 * Author: Chafic Charafeddine (ccharafeddine@protonmail.com)
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import { EdgarTsClient } from "./edgar.js";

const edgar = new EdgarTsClient();

const server = new McpServer({
  name: "edgar-research-mcp",
  version: "0.1.0",
});

server.tool(
  "search_filings",
  "Search live SEC EDGAR filings by ticker, CIK, or company name across 10-K, 10-Q, S-1, S-1/A, and 8-K forms.",
  {
    query: z.string().min(1).describe("Ticker symbol, CIK, or company name."),
    form_types: z
      .array(z.string())
      .optional()
      .describe("Optional SEC form types filter (default: 10-K, 10-Q, S-1, S-1/A, 8-K)."),
    limit: z.number().int().min(1).max(50).optional().default(10),
  },
  async ({ query, form_types, limit }) => {
    try {
      const data = await edgar.searchFilings(query, form_types, limit);
      return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
    } catch (err) {
      return {
        isError: true,
        content: [{ type: "text", text: JSON.stringify({ error: err instanceof Error ? err.message : String(err) }) }],
      };
    }
  }
);

server.tool(
  "get_xbrl_facts",
  "Fetch standardized SEC EDGAR XBRL Company Facts (revenue, operating_income, net_income, gross_profit, cash, operating_cash_flow, capex, total_assets, etc.) with exact accession numbers and XBRL tags.",
  {
    ticker_or_cik: z.string().min(1).describe("Ticker symbol, company name, or CIK."),
    metrics: z.array(z.string().min(1)).min(1).describe("Metric aliases to retrieve."),
    form_types: z.array(z.string()).optional().describe("Optional SEC form filter (default: 10-K, 10-Q, S-1, S-1/A)."),
    periods: z.number().int().min(1).max(20).optional().default(4),
  },
  async ({ ticker_or_cik, metrics, form_types, periods }) => {
    try {
      const data = await edgar.getXbrlFacts(ticker_or_cik, metrics, form_types, periods);
      return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
    } catch (err) {
      return {
        isError: true,
        content: [{ type: "text", text: JSON.stringify({ error: err instanceof Error ? err.message : String(err) }) }],
      };
    }
  }
);

server.tool(
  "verify_financial_claim",
  "Deterministically verify a claimed numeric financial figure against live SEC EDGAR XBRL data, returning verified, mismatch, or unverified with exact source value and accession number.",
  {
    ticker_or_cik: z.string().min(1).describe("Ticker symbol, company name, or CIK."),
    metric: z.string().min(1).describe("Metric alias (e.g. revenue, operating_income, net_income, cash)."),
    claimed_value: z.number().describe("Claimed numeric value to verify."),
    unit: z.string().optional().default("USD").describe("Unit (e.g. USD, USD_B, USD_M, shares)."),
    period_end: z.string().optional().describe("Optional ISO period end prefix (e.g. '2026' or '2026-09-26')."),
    form_types: z.array(z.string()).optional().describe("Optional SEC form filter (default: 10-K, 10-Q)."),
    rel_tol: z.number().positive().max(0.2).optional().default(0.005),
  },
  async ({ ticker_or_cik, metric, claimed_value, unit, period_end, form_types, rel_tol }) => {
    try {
      const data = await edgar.verifyFinancialClaim({
        tickerOrCik: ticker_or_cik,
        metric,
        claimedValue: claimed_value,
        unit,
        periodEnd: period_end,
        formTypes: form_types,
        relTol: rel_tol,
      });
      return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
    } catch (err) {
      return {
        isError: true,
        content: [{ type: "text", text: JSON.stringify({ error: err instanceof Error ? err.message : String(err) }) }],
      };
    }
  }
);

async function main(): Promise<void> {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err) => {
  console.error("MCP server fatal error:", err);
  process.exit(1);
});
