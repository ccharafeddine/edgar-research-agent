/**
 * Cloudflare Workers entrypoint for deploying the EDGAR Research Web Demo
 * on a chafic.me subdomain (e.g. edgar.chafic.me), configured via wrangler.toml.
 *
 * Zero-cost Demo/Replay deploy: deploy WITHOUT an ANTHROPIC_API_KEY secret.
 * The Worker then serves the static UI, reports modes.live = false, and answers
 * every POST /api/ask from the 4 verified replay runs (no Anthropic API spend).
 * Live Mode is enabled only when the ANTHROPIC_API_KEY Worker secret is set.
 */

import demoRuns from "./demo_runs.json" with { type: "json" };
import { DEFAULT_MODEL, runLiveTypeScriptAgent } from "./agent.js";

export interface Env {
  ANTHROPIC_API_KEY?: string;
  ANTHROPIC_MODEL?: string;
  ASSETS?: { fetch(request: Request): Promise<Response> };
}

type DemoRun = { id: string; question: string; [key: string]: unknown };
const RUNS = demoRuns as DemoRun[];

const DEMO_ONLY_NOTICE =
  "Demo / Replay mode serves the 4 verified sample runs. Pick one of the sample queries above to view its cited memo and tool trace.";

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function isLiveReady(env: Env): boolean {
  const key = (env.ANTHROPIC_API_KEY || "").trim();
  return Boolean(key && key !== "your-anthropic-api-key-here");
}

/** Resolve a replay run by id, then by question prefix; otherwise fall back to the first run and flag it. */
function resolveDemoRun(demoId: string, question: string): { run: DemoRun; fallback: boolean } {
  const byId = demoId ? RUNS.find((r) => r.id === demoId) : undefined;
  if (byId) return { run: byId, fallback: false };
  const q = question.trim().toLowerCase();
  if (q) {
    const byQuestion = RUNS.find((r) => r.question.trim().toLowerCase() === q) ||
      RUNS.find((r) => r.question.toLowerCase().includes(q.slice(0, 24)));
    if (byQuestion) return { run: byQuestion, fallback: false };
    return { run: RUNS[0], fallback: true };
  }
  return { run: RUNS[0], fallback: Boolean(demoId) };
}

async function handleRequest(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const liveReady = isLiveReady(env);

  if (url.pathname.startsWith("/api/")) {
    if (request.method === "GET" && url.pathname === "/api/health") {
      return json({
        status: "ok",
        model: env.ANTHROPIC_MODEL || DEFAULT_MODEL,
        modes: { demo: true, live: liveReady },
        demo_run_count: RUNS.length,
      });
    }

    if (request.method === "GET" && url.pathname === "/api/demo-runs") {
      return json({ runs: RUNS });
    }

    if (url.pathname === "/api/ask") {
      if (request.method !== "POST") return json({ error: "Use POST /api/ask." }, 405);
      let body: Record<string, unknown> = {};
      try {
        const parsed = await request.json();
        if (parsed && typeof parsed === "object") body = parsed as Record<string, unknown>;
      } catch {
        return json({ error: "Request body must be valid JSON." }, 400);
      }
      const wantsLive = body.mode === "live";
      const question = String(body.question || "").trim();
      const demoId = body.demo_id ? String(body.demo_id) : "";

      if (!wantsLive || !liveReady) {
        const { run, fallback } = resolveDemoRun(demoId, question);
        const notice = wantsLive && !liveReady
          ? "Live Mode is not enabled on this deployment, so a verified Demo / Replay run is shown instead."
          : fallback
            ? DEMO_ONLY_NOTICE
            : undefined;
        return json({ ...run, mode: "demo", ...(notice ? { demo_notice: notice } : {}) });
      }

      if (!question) return json({ error: "Please provide a research question." }, 400);
      if (question.length > 2000) return json({ error: "Question is too long (max 2000 characters)." }, 400);
      try {
        const out = await runLiveTypeScriptAgent({
          question,
          apiKey: env.ANTHROPIC_API_KEY!.trim(),
          model: env.ANTHROPIC_MODEL || DEFAULT_MODEL,
          maxCostUsd: 0.25,
        });
        return json(out);
      } catch {
        // Never echo upstream error details (they could include request metadata).
        return json({ error: "Live run failed. Please retry, or use Demo / Replay mode." }, 502);
      }
    }

    return json({ error: "Not Found" }, 404);
  }

  if (env.ASSETS) {
    return env.ASSETS.fetch(request);
  }
  return new Response("Not Found", { status: 404 });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      return await handleRequest(request, env);
    } catch {
      return json({ error: "Internal server error" }, 500);
    }
  },
};
