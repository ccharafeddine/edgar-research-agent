import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const serverEntry = path.resolve(__dirname, "..", "dist", "index.js");

function parseToolJson(res) {
  assert.ok(!res.isError, `Tool returned error: ${JSON.stringify(res.content)}`);
  const text = res.content?.[0]?.text;
  assert.ok(text, "Expected JSON text content");
  return JSON.parse(text);
}

test("TypeScript MCP server lists 3 tools and runs live SEC EDGAR search, XBRL, and claim verification", async () => {
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [serverEntry],
  });
  const client = new Client(
    { name: "edgar-mcp-test-client", version: "0.1.0" },
    { capabilities: {} }
  );

  await client.connect(transport);
  try {
    // 1. listTools()
    const listed = await client.listTools();
    const names = listed.tools.map((t) => t.name).sort();
    assert.deepEqual(names, ["get_xbrl_facts", "search_filings", "verify_financial_claim"]);

    // 2. search_filings (AAPL 10-K)
    const searchOut = parseToolJson(
      await client.callTool({
        name: "search_filings",
        arguments: { query: "AAPL", form_types: ["10-K"], limit: 2 },
      })
    );
    assert.equal(searchOut.company.cik, "0000320193");
    assert.ok(searchOut.count >= 1);
    assert.equal(searchOut.filings[0].form, "10-K");

    // 3. get_xbrl_facts (AAPL revenue & operating_income)
    const xbrlOut = parseToolJson(
      await client.callTool({
        name: "get_xbrl_facts",
        arguments: {
          ticker_or_cik: "AAPL",
          metrics: ["revenue", "operating_income"],
          form_types: ["10-K"],
          periods: 2,
        },
      })
    );
    const latestRev = xbrlOut.facts.revenue[0];
    assert.ok(latestRev.value > 100_000_000_000);
    assert.equal(latestRev.unit, "USD");
    assert.ok(latestRev.accession_number);

    // 4. verify_financial_claim — exact matching claim
    const okClaim = parseToolJson(
      await client.callTool({
        name: "verify_financial_claim",
        arguments: {
          ticker_or_cik: "AAPL",
          metric: "revenue",
          claimed_value: Number((latestRev.value / 1e9).toFixed(2)),
          unit: "USD_B",
          period_end: latestRev.period_end,
          form_types: ["10-K"],
        },
      })
    );
    assert.equal(okClaim.status, "verified");
    assert.equal(okClaim.accession_number, latestRev.accession_number);

    // 5. verify_financial_claim — deliberately wrong claim catches mismatch
    const badClaim = parseToolJson(
      await client.callTool({
        name: "verify_financial_claim",
        arguments: {
          ticker_or_cik: "AAPL",
          metric: "revenue",
          claimed_value: 999.0,
          unit: "USD_B",
          period_end: latestRev.period_end,
          form_types: ["10-K"],
        },
      })
    );
    assert.equal(badClaim.status, "mismatch");
    assert.equal(badClaim.matched_value, latestRev.value);
  } finally {
    await client.close();
  }
});
