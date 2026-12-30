import test from "node:test";
import assert from "node:assert/strict";
import { createAppServer } from "../dist/server.js";

async function startTestServer(opts = {}) {
  const server = createAppServer(opts);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const addr = server.address();
  const baseUrl = `http://127.0.0.1:${addr.port}`;
  return {
    baseUrl,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

test("web-demo health, demo-runs, demo ask, and per-IP rate limiting", async () => {
  const srv = await startTestServer({ rateLimitMax: 3, rateLimitWindowMs: 60_000 });
  try {
    // 1. /api/health
    const hRes = await fetch(`${srv.baseUrl}/api/health`);
    assert.equal(hRes.status, 200);
    const hJson = await hRes.json();
    assert.equal(hJson.status, "ok");
    assert.equal(hJson.modes.demo, true);
    assert.equal(typeof hJson.modes.live, "boolean");
    assert.ok(!JSON.stringify(hJson).includes("sk-ant-"), "API key must never appear in health response");

    // 2. /api/demo-runs
    const dRes = await fetch(`${srv.baseUrl}/api/demo-runs`);
    assert.equal(dRes.status, 200);
    const dJson = await dRes.json();
    assert.equal(dJson.runs.length, 4);

    // 3. /api/ask in demo mode
    const aRes = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "demo", demo_id: "calc-01", question: "Apple FY2026 margins" }),
    });
    assert.equal(aRes.status, 200);
    const aJson = await aRes.json();
    assert.equal(aJson.mode, "demo");
    assert.ok(aJson.memo.includes("478.83") || aJson.memo.includes("15.06"));
    assert.ok(Array.isArray(aJson.tool_trace));

    // 4. Rate limiter triggers 429 on 4th request within window (limit=3)
    await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "demo", demo_id: "xbrl-04" }),
    });
    await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "demo", demo_id: "calc-06" }),
    });
    const limitedRes = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "demo", demo_id: "guard-01" }),
    });
    assert.equal(limitedRes.status, 429);
  } finally {
    await srv.close();
  }
});

test("web-demo live TypeScript @anthropic-ai/sdk smoke test (skipped in CI without key)", async (t) => {
  if (process.env.SKIP_LIVE_DEMO_TEST === "1") {
    t.skip("Skipped via SKIP_LIVE_DEMO_TEST=1");
    return;
  }
  const srv = await startTestServer({ rateLimitMax: 10, rateLimitWindowMs: 60_000, maxCostUsd: 0.15 });
  try {
    const h = await (await fetch(`${srv.baseUrl}/api/health`)).json();
    if (!h.modes.live) {
      t.skip("ANTHROPIC_API_KEY not configured");
      return;
    }

    const res = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "live",
        max_cost_usd: 0.10,
        question: "What was Apple's (AAPL) FY2026 revenue from its latest 10-K? Cite the accession number and verify the figure.",
      }),
    });
    assert.equal(res.status, 200);
    const out = await res.json();
    assert.equal(out.mode, "live");
    assert.ok(out.memo.includes("0000320193-26-000026"), "Expected AAPL FY2026 10-K accession number in memo");
    assert.ok(out.memo.includes("478.83") || out.memo.includes("478,834"), "Expected AAPL FY2026 revenue in memo");
    assert.ok(out.estimated_cost_usd < 0.10, `Expected cost < $0.10, got $${out.estimated_cost_usd}`);
    assert.ok(out.tool_trace.length >= 2, "Expected multi-step tool trace");
    console.log(
      `[LIVE TS DEMO SMOKE] model=${out.model} steps=${out.steps} latency=${out.latency_ms}ms cost=$${out.estimated_cost_usd} verifications=${out.verifications.length}`
    );
  } finally {
    await srv.close();
  }
});
