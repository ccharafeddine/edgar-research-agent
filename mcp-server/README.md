# EDGAR Research MCP Server (TypeScript)

**Author:** Chafic Charafeddine (`ccharafeddine`)

Standalone TypeScript Model Context Protocol (MCP) server over `stdio` exposing three deterministic SEC EDGAR tools directly to Claude Desktop or Claude Code — no Python dependency required.

## Tools
1. `search_filings` — Search 10-K, 10-Q, S-1, S-1/A, and 8-K filings by ticker, CIK, or company name.
2. `get_xbrl_facts` — Retrieve standardized XBRL financial metrics (`revenue`, `operating_income`, `net_income`, `gross_profit`, `cash`, `operating_cash_flow`, `capex`, `total_assets`, etc.) with accession numbers and tags.
3. `verify_financial_claim` — Verify a claimed financial number + unit against live SEC EDGAR XBRL data (`verified` / `mismatch` / `unverified`).

## Build & Test
```powershell
cd mcp-server   # from the repository root
npm install
npm run build
npm test
```

## Claude Desktop / Claude Code Config
Add to `claude_desktop_config.json` or `.mcp.json`:
```json
{
  "mcpServers": {
    "edgar-research": {
      "command": "node",
      "args": ["<absolute-path-to>/edgar-research-agent/mcp-server/dist/index.js"],
      "env": {
        "EDGAR_USER_AGENT": "Chafic Charafeddine Research ccharafeddine@protonmail.com"
      }
    }
  }
}
```
