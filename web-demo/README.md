# EDGAR Research Web Demo (TypeScript)

**Author:** Chafic Charafeddine (`ccharafeddine`)

**Live demo:** [https://edgar.chafic.me](https://edgar.chafic.me) (zero-cost Demo/Replay mode, no Anthropic API key configured)

Thin TypeScript web app built with `@anthropic-ai/sdk`. It runs a multi-step SEC EDGAR tool-use loop (`search_filings`, `get_xbrl_facts`, `verify_financial_claim`) with a tool allowlist, step and USD cost caps, and per-IP rate limiting on the local server.

## Modes

- **Demo / Replay Mode (default):** serves 4 verified runs recorded during the Phase 2 live benchmark (Apple FY2026 growth and margin, Microsoft FY2026 operating income, NVIDIA FY2026 growth and margin, and an Apple FY2028 guardrail refusal), including cited memo excerpts, verification badges, tool traces, latency, and cost. No API key and no API spend.
- **Live Claude API Mode:** available only when a server-side `ANTHROPIC_API_KEY` is configured (root `..\.env` locally, or a Cloudflare Worker secret). The key is never sent to the browser. If Live Mode is requested while no key is configured, the server returns a verified replay run with a short notice instead of an error.

## Run locally

```powershell
cd web-demo
npm install
npm run build
npm start
# Open http://127.0.0.1:3000
```

`npm run build` compiles the local Node server (`tsc`) and type-checks the Cloudflare Worker (`tsc -p tsconfig.worker.json`).

## Tests

```powershell
npm test
```

The live smoke test is skipped automatically when `SKIP_LIVE_DEMO_TEST=1` is set (as in CI) or when no API key is configured.

## Zero-cost Demo/Replay deploy to `edgar.chafic.me` (Cloudflare Workers)

`wrangler.toml` serves `public/` as Workers static assets and routes `/api/*` to `src/worker.ts`.

1. Log in once: `npx wrangler login`
2. From `web-demo/`, preview the bundle without deploying:
   ```powershell
   npx wrangler deploy --dry-run
   ```
3. Deploy **without** an `ANTHROPIC_API_KEY` secret (zero Anthropic API spend):
   ```powershell
   npx wrangler deploy
   ```
4. The custom domain is attached automatically: `wrangler.toml` has a top-level `routes = [{ pattern = "edgar.chafic.me", custom_domain = true }]` entry (it must stay above `[assets]`), pinned to the Cloudflare account that hosts `chafic.me`.
5. Verify: open `https://edgar.chafic.me/api/health` and confirm `modes` is `{ "demo": true, "live": false }`, then click each of the 4 sample queries.

Optional Live Mode later: `npx wrangler secret put ANTHROPIC_API_KEY`. Without that secret, the deployed demo never calls the Anthropic API.
