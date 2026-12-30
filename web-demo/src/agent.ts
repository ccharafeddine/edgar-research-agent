/**
 * Thin TypeScript multi-step research agent loop using @anthropic-ai/sdk.
 * Author: Chafic Charafeddine (ccharafeddine@protonmail.com)
 */

import Anthropic from "@anthropic-ai/sdk";
import { EdgarTsClient } from "./edgar.js";

export const DEFAULT_MODEL = process.env.ANTHROPIC_MODEL?.trim() || "claude-sonnet-5-6";

const ALLOWED_TOOLS = new Set(["search_filings", "get_xbrl_facts", "verify_financial_claim"]);

const MODEL_PRICING: Record<string, [number, number, number, number]> = {
  "claude-sonnet-5-6": [3.0, 15.0, 0.3, 3.75],
  "claude-sonnet-5-5": [3.0, 15.0, 0.3, 3.75],
  "claude-sonnet-4-6": [3.0, 15.0, 0.3, 3.75],
  "claude-haiku-5-5": [1.0, 5.0, 0.1, 1.25],
};

function estimateCostUsd(
  model: string,
  usage: {
    input_tokens?: number;
    output_tokens?: number;
    cache_read_input_tokens?: number;
    cache_creation_input_tokens?: number;
  }
): number {
  const [inP, outP, crP, cwP] = MODEL_PRICING[model] || [3.0, 15.0, 0.3, 3.75];
  const cost =
    ((usage.input_tokens || 0) * inP +
      (usage.output_tokens || 0) * outP +
      (usage.cache_read_input_tokens || 0) * crP +
      (usage.cache_creation_input_tokens || 0) * cwP) /
    1_000_000;
  return Number(cost.toFixed(6));
}

const SYSTEM_PROMPT = [
  "You are a concise, rigorous SEC EDGAR public-filings financial research analyst.",
  "1. Never invent or recall numbers from memory. Every figure must come from live tool outputs in this run.",
  "2. Cite exact SEC form types, fiscal periods, and accession numbers.",
  "3. Call verify_financial_claim on your key numeric claims before emitting your final Markdown memo.",
  "4. If a requested fiscal year, company, or metric is unfiled or unavailable on SEC EDGAR, state that clearly and refuse to fabricate numbers.",
].join("\n");

const TOOLS: Anthropic.Tool[] = [
  {
    name: "search_filings",
    description: "Search SEC EDGAR filings by ticker, CIK, or company name across 10-K, 10-Q, S-1, S-1/A, and 8-K forms.",
    input_schema: {
      type: "object",
      properties: {
        query: { type: "string" },
        form_types: { type: "array", items: { type: "string" } },
        limit: { type: "integer", minimum: 1, maximum: 20 },
      },
      required: ["query"],
    },
  },
  {
    name: "get_xbrl_facts",
    description: "Fetch standardized SEC EDGAR XBRL Company Facts (revenue, operating_income, net_income, gross_profit, cash, operating_cash_flow, capex, total_assets) with accession numbers.",
    input_schema: {
      type: "object",
      properties: {
        ticker_or_cik: { type: "string" },
        metrics: { type: "array", items: { type: "string" } },
        form_types: { type: "array", items: { type: "string" } },
        periods: { type: "integer", minimum: 1, maximum: 10 },
      },
      required: ["ticker_or_cik", "metrics"],
    },
  },
  {
    name: "verify_financial_claim",
    description: "Verify a claimed numeric financial figure against live SEC EDGAR XBRL data before reporting it.",
    input_schema: {
      type: "object",
      properties: {
        ticker_or_cik: { type: "string" },
        metric: { type: "string" },
        claimed_value: { type: "number" },
        unit: { type: "string" },
        period_end: { type: "string" },
        form_types: { type: "array", items: { type: "string" } },
      },
      required: ["ticker_or_cik", "metric", "claimed_value"],
    },
    cache_control: { type: "ephemeral" },
  } as Anthropic.Tool,
];

export interface AgentRunOutput {
  mode: "live" | "demo";
  model: string;
  question: string;
  memo: string;
  steps: number;
  stopped_reason: string;
  latency_ms: number;
  estimated_cost_usd: number;
  usage: {
    input_tokens: number;
    output_tokens: number;
    cache_read_input_tokens: number;
    cache_creation_input_tokens: number;
  };
  tool_trace: Array<{
    step: number;
    tool: string;
    input: Record<string, unknown>;
    status: "ok" | "error" | "blocked";
    latency_ms: number;
    summary?: Record<string, unknown>;
  }>;
  verifications: Array<Record<string, unknown>>;
}

export async function runLiveTypeScriptAgent(opts: {
  question: string;
  apiKey: string;
  model?: string;
  maxSteps?: number;
  maxCostUsd?: number;
  edgarClient?: EdgarTsClient;
}): Promise<AgentRunOutput> {
  const model = opts.model || DEFAULT_MODEL;
  const maxSteps = opts.maxSteps ?? 6;
  const maxCostUsd = opts.maxCostUsd ?? 0.25;
  const edgar = opts.edgarClient || new EdgarTsClient();
  const client = new Anthropic({ apiKey: opts.apiKey });

  const startedAt = Date.now();
  const messages: Anthropic.MessageParam[] = [{ role: "user", content: opts.question }];
  const toolTrace: AgentRunOutput["tool_trace"] = [];
  const verifications: Array<Record<string, unknown>> = [];

  const totals = {
    input_tokens: 0,
    output_tokens: 0,
    cache_read_input_tokens: 0,
    cache_creation_input_tokens: 0,
  };
  let costUsd = 0;
  let steps = 0;
  let stoppedReason = "end_turn";
  let finalMemo = "";

  while (true) {
    if (steps >= maxSteps) {
      stoppedReason = "max_steps";
      break;
    }
    if (costUsd >= maxCostUsd) {
      stoppedReason = "cost_budget_exceeded";
      break;
    }

    steps += 1;
    const resp = await client.messages.create({
      model,
      max_tokens: 2048,
      system: [{ type: "text", text: SYSTEM_PROMPT, cache_control: { type: "ephemeral" } }],
      tools: TOOLS,
      messages,
    });

    const u: any = resp.usage || {};
    totals.input_tokens += u.input_tokens || 0;
    totals.output_tokens += u.output_tokens || 0;
    totals.cache_read_input_tokens += u.cache_read_input_tokens || 0;
    totals.cache_creation_input_tokens += u.cache_creation_input_tokens || 0;
    costUsd = Number((costUsd + estimateCostUsd(model, u)).toFixed(6));

    const textParts = resp.content
      .filter((b): b is Anthropic.TextBlock => b.type === "text")
      .map((b) => b.text.trim())
      .filter(Boolean);
    if (textParts.length) finalMemo = textParts.join("\n\n");

    const toolUses = resp.content.filter((b): b is Anthropic.ToolUseBlock => b.type === "tool_use");
    if (!toolUses.length || resp.stop_reason !== "tool_use") {
      stoppedReason = resp.stop_reason || "end_turn";
      break;
    }

    messages.push({ role: "assistant", content: resp.content });
    const toolResults: Anthropic.ToolResultBlockParam[] = [];

    for (const tu of toolUses) {
      const inputObj = (tu.input && typeof tu.input === "object" ? tu.input : {}) as Record<string, any>;
      if (!ALLOWED_TOOLS.has(tu.name)) {
        toolTrace.push({ step: steps, tool: tu.name, input: inputObj, status: "blocked", latency_ms: 0 });
        toolResults.push({
          type: "tool_result",
          tool_use_id: tu.id,
          is_error: true,
          content: JSON.stringify({ error: `Tool '${tu.name}' is not allowed.` }),
        });
        continue;
      }

      const t0 = Date.now();
      try {
        let out: any;
        if (tu.name === "search_filings") {
          out = await edgar.searchFilings(String(inputObj.query || ""), inputObj.form_types, inputObj.limit ?? 5);
        } else if (tu.name === "get_xbrl_facts") {
          out = await edgar.getXbrlFacts(
            String(inputObj.ticker_or_cik || ""),
            Array.isArray(inputObj.metrics) ? inputObj.metrics : [],
            inputObj.form_types,
            inputObj.periods ?? 4
          );
        } else if (tu.name === "verify_financial_claim") {
          out = await edgar.verifyFinancialClaim({
            tickerOrCik: String(inputObj.ticker_or_cik || ""),
            metric: String(inputObj.metric || ""),
            claimedValue: Number(inputObj.claimed_value),
            unit: inputObj.unit ? String(inputObj.unit) : "USD",
            periodEnd: inputObj.period_end ? String(inputObj.period_end) : undefined,
            formTypes: inputObj.form_types,
          });
          verifications.push(out);
        }
        const ms = Date.now() - t0;
        toolTrace.push({
          step: steps,
          tool: tu.name,
          input: inputObj,
          status: "ok",
          latency_ms: ms,
          summary:
            tu.name === "verify_financial_claim"
              ? { status: out.status, accession_number: out.accession_number }
              : tu.name === "search_filings"
                ? { count: out.count }
                : { cik: out.cik },
        });
        toolResults.push({ type: "tool_result", tool_use_id: tu.id, content: JSON.stringify(out) });
      } catch (err) {
        const ms = Date.now() - t0;
        toolTrace.push({ step: steps, tool: tu.name, input: inputObj, status: "error", latency_ms: ms });
        toolResults.push({
          type: "tool_result",
          tool_use_id: tu.id,
          is_error: true,
          content: JSON.stringify({ error: err instanceof Error ? err.message : String(err) }),
        });
      }
    }

    messages.push({ role: "user", content: toolResults });
  }

  return {
    mode: "live",
    model,
    question: opts.question,
    memo: finalMemo || `[Run stopped: ${stoppedReason}]`,
    steps,
    stopped_reason: stoppedReason,
    latency_ms: Date.now() - startedAt,
    estimated_cost_usd: costUsd,
    usage: totals,
    tool_trace: toolTrace,
    verifications,
  };
}
