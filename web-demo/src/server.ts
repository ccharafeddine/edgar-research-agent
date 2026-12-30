/**
 * Local Node HTTP server for the EDGAR Research Agent TypeScript Web Demo.
 * Loads ../.env locally (never exposing ANTHROPIC_API_KEY), supports Demo/Replay and Live modes,
 * and enforces per-IP rate limiting + per-run cost caps.
 */

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";
import { DEFAULT_MODEL, runLiveTypeScriptAgent } from "./agent.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(__dirname, "..", "..");
const webRoot = path.resolve(__dirname, "..");

// Load root .env if present (never print or return key)
const rootEnv = path.join(projectRoot, ".env");
if (fs.existsSync(rootEnv)) {
  dotenv.config({ path: rootEnv, override: false });
} else {
  dotenv.config({ override: false });
}

export function createRateLimiter(maxRequests: number, windowMs: number) {
  const hits = new Map<string, number[]>();
  return function allow(ip: string): { allowed: boolean; remaining: number } {
    const now = Date.now();
    const recent = (hits.get(ip) || []).filter((ts) => now - ts < windowMs);
    if (recent.length >= maxRequests) {
      hits.set(ip, recent);
      return { allowed: false, remaining: 0 };
    }
    recent.push(now);
    hits.set(ip, recent);
    return { allowed: true, remaining: Math.max(0, maxRequests - recent.length) };
  };
}

export const DEMO_ONLY_NOTICE =
  "Demo / Replay mode serves the 4 verified sample runs. Pick one of the sample queries above to view its cited memo and tool trace.";

/** Resolve a replay run by id, then by exact/prefix question match; otherwise fall back to the first run and flag it. */
export function resolveDemoRun(
  demoRuns: any[],
  demoId: string,
  question: string
): { run: any; fallback: boolean } {
  const byId = demoId ? demoRuns.find((r) => r.id === demoId) : undefined;
  if (byId) return { run: byId, fallback: false };
  const q = question.trim().toLowerCase();
  if (q) {
    const byQuestion =
      demoRuns.find((r) => String(r.question).trim().toLowerCase() === q) ||
      demoRuns.find((r) => String(r.question).toLowerCase().includes(q.slice(0, 24)));
    if (byQuestion) return { run: byQuestion, fallback: false };
    return { run: demoRuns[0], fallback: true };
  }
  return { run: demoRuns[0], fallback: Boolean(demoId) };
}

function loadDemoRuns(): any[] {
  const p = path.join(webRoot, "src", "demo_runs.json");
  return JSON.parse(fs.readFileSync(p, "utf-8"));
}

function readBody(req: http.IncomingMessage, maxBytes = 32768): Promise<string> {
  return new Promise((resolve, reject) => {
    let data = "";
    req.on("data", (chunk) => {
      data += chunk;
      if (data.length > maxBytes) {
        req.destroy();
        reject(new Error("Request body too large"));
      }
    });
    req.on("end", () => resolve(data));
    req.on("error", reject);
  });
}

function sendJson(res: http.ServerResponse, status: number, payload: unknown): void {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(body);
}

const MIME: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
};

export function createAppServer(opts?: {
  rateLimitMax?: number;
  rateLimitWindowMs?: number;
  maxCostUsd?: number;
}) {
  const demoRuns = loadDemoRuns();
  const checkRate = createRateLimiter(opts?.rateLimitMax ?? 10, opts?.rateLimitWindowMs ?? 60_000);
  const maxCostUsd = opts?.maxCostUsd ?? 0.25;

  const hasLiveKey = () => {
    const k = (process.env.ANTHROPIC_API_KEY || "").trim();
    return Boolean(k && k !== "your-anthropic-api-key-here");
  };

  return http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url || "/", "http://127.0.0.1");
      const ip = String(req.headers["x-forwarded-for"] || req.socket.remoteAddress || "127.0.0.1").split(",")[0].trim();

      if (req.method === "GET" && url.pathname === "/api/health") {
        return sendJson(res, 200, {
          status: "ok",
          model: process.env.ANTHROPIC_MODEL?.trim() || DEFAULT_MODEL,
          modes: { demo: true, live: hasLiveKey() },
          demo_run_count: demoRuns.length,
        });
      }

      if (req.method === "GET" && url.pathname === "/api/demo-runs") {
        return sendJson(res, 200, { runs: demoRuns });
      }

      if (req.method === "POST" && url.pathname === "/api/ask") {
        const rate = checkRate(ip);
        if (!rate.allowed) {
          return sendJson(res, 429, { error: "Rate limit exceeded. Please wait a minute and retry." });
        }

        const raw = await readBody(req);
        let body: any = {};
        if (raw) {
          try {
            body = JSON.parse(raw);
          } catch {
            return sendJson(res, 400, { error: "Request body must be valid JSON." });
          }
        }
        const requestedMode = body.mode === "live" ? "live" : "demo";
        const question = String(body.question || "").trim();
        const demoId = body.demo_id ? String(body.demo_id) : "";

        if (requestedMode === "demo" || !hasLiveKey()) {
          const { run, fallback } = resolveDemoRun(demoRuns, demoId, question);
          const notice =
            requestedMode === "live" && !hasLiveKey()
              ? "Live Mode is not enabled on this server (no API key configured), so a verified Demo / Replay run is shown instead."
              : fallback
                ? DEMO_ONLY_NOTICE
                : undefined;
          return sendJson(res, 200, { ...run, mode: "demo", ...(notice ? { demo_notice: notice } : {}) });
        }

        if (!question) {
          return sendJson(res, 400, { error: "Please provide a research question." });
        }

        const cap = Math.min(Number(body.max_cost_usd || maxCostUsd), maxCostUsd);
        const out = await runLiveTypeScriptAgent({
          question,
          apiKey: process.env.ANTHROPIC_API_KEY!.trim(),
          maxCostUsd: cap,
        });
        return sendJson(res, 200, out);
      }

      // Static files from public/
      if (req.method === "GET") {
        const rel = url.pathname === "/" ? "index.html" : url.pathname.replace(/^[/]+/, "");
        const safePath = path.resolve(webRoot, "public", rel);
        if (!safePath.startsWith(path.resolve(webRoot, "public")) || !fs.existsSync(safePath)) {
          res.writeHead(404);
          res.end("Not Found");
          return;
        }
        const ext = path.extname(safePath).toLowerCase();
        res.writeHead(200, { "Content-Type": MIME[ext] || "application/octet-stream" });
        fs.createReadStream(safePath).pipe(res);
        return;
      }

      res.writeHead(405);
      res.end("Method Not Allowed");
    } catch (err) {
      sendJson(res, 500, { error: err instanceof Error ? err.message : "Internal server error" });
    }
  });
}

// Start directly when executed as main module
const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const port = Number(process.env.PORT || 3000);
  const server = createAppServer();
  server.listen(port, "127.0.0.1", () => {
    console.log(`EDGAR Research Web Demo running at http://127.0.0.1:${port}`);
  });
}
