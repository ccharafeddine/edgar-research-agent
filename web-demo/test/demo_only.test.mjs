
import test from "node:test";
import assert from "node:assert/strict";
import { createAppServer } from "../dist/server.js";
import worker from "../dist/worker.js";

async function start(opts = {}) {
  const server = createAppServer(opts);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    baseUrl: `http://127.0.0.1:${server.address().port}`,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

test("local server: Demo/Replay-only behavior when ANTHROPIC_API_KEY is absent", async () => {
  const saved = process.env.ANTHROPIC_API_KEY;
  process.env.ANTHROPIC_API_KEY = "";
  const srv = await start({ rateLimitMax: 50 });
  try {
    const health = await (await fetch(`${srv.baseUrl}/api/health`)).json();
    assert.equal(health.modes.demo, true);
    assert.equal(health.modes.live, false);

    const runs = (await (await fetch(`${srv.baseUrl}/api/demo-runs`)).json()).runs;
    assert.equal(runs.length, 4);
    for (const r of runs) {
      assert.ok(!/\|\s*$/.test(r.memo.trim()), `${r.id} memo should not end mid-table-row`);
    }

    const liveReq = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "live", question: "What was Microsoft's FY2026 revenue?" }),
    });
    assert.equal(liveReq.status, 200);
    const liveJson = await liveReq.json();
    assert.equal(liveJson.mode, "demo");
    assert.ok(liveJson.demo_notice.includes("Live Mode is not enabled"));

    const custom = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "demo", question: "Tell me about Tesla deliveries" }),
    });
    assert.equal(custom.status, 200);
    assert.ok((await custom.json()).demo_notice.includes("sample runs"));

    const bad = await fetch(`${srv.baseUrl}/api/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{not json",
    });
    assert.equal(bad.status, 400);
  } finally {
    await srv.close();
    if (saved === undefined) delete process.env.ANTHROPIC_API_KEY;
    else process.env.ANTHROPIC_API_KEY = saved;
  }
});

test("Cloudflare Worker: zero-cost Demo/Replay mode without ANTHROPIC_API_KEY secret", async () => {
  const assets = { fetch: async () => new Response("<html>static ui</html>", { status: 200, headers: { "Content-Type": "text/html" } }) };
  const env = { ASSETS: assets };
  const call = (path, init) => worker.fetch(new Request(`https://edgar.chafic.me${path}`, init), env);

  const root = await call("/");
  assert.equal(root.status, 200);
  assert.ok((await root.text()).includes("static ui"));

  const health = await call("/api/health");
  assert.equal(health.status, 200);
  const h = await health.json();
  assert.deepEqual(h.modes, { demo: true, live: false });
  assert.equal(h.demo_run_count, 4);
  assert.ok(!JSON.stringify(h).includes("sk-ant-"));

  const runs = await (await call("/api/demo-runs")).json();
  assert.equal(runs.runs.length, 4);

  for (const id of ["calc-01", "xbrl-04", "calc-06", "guard-01"]) {
    const res = await call("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: "demo", demo_id: id }) });
    assert.equal(res.status, 200);
    const out = await res.json();
    assert.equal(out.id, id);
    assert.equal(out.mode, "demo");
    assert.ok(out.memo.length > 0);
  }

  const liveReq = await call("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: "live", question: "Apple revenue?" }) });
  assert.equal(liveReq.status, 200);
  const liveOut = await liveReq.json();
  assert.equal(liveOut.mode, "demo");
  assert.ok(liveOut.demo_notice.includes("Live Mode is not enabled"));

  const badJson = await call("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{oops" });
  assert.equal(badJson.status, 400);

  const getAsk = await call("/api/ask");
  assert.equal(getAsk.status, 405);

  const missing = await call("/api/nope");
  assert.equal(missing.status, 404);
});
