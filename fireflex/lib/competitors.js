// Competitor / native lanes — the things FireFlex compares Firecrawl against.
// Honesty rule: never fabricate a model result. If a provider key is missing,
// the lane is returned as "skipped" with a clear note about what to set.
import { estimateTokens, normalizeUrl, htmlToText, truncate, errMsg, analyzeContent } from "./util.js";

// ---- URL mode: direct fetch baseline ------------------------------------
// Native fetch() + crude HTML→text. No API key required. This is the
// "what you get without Firecrawl" baseline — raw, noisy, but real.
export async function runDirectFetch(url) {
  const target = normalizeUrl(url);
  const started = Date.now();
  let res;
  try {
    res = await fetch(target, {
      redirect: "follow",
      headers: {
        "user-agent":
          "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 FireFlex/2.0",
        accept: "text/html,application/xhtml+xml,*/*",
      },
      signal: AbortSignal.timeout(60000),
    });
  } catch (e) {
    return {
      id: "direct",
      label: "Direct fetch baseline",
      sub: "native fetch",
      status: "error",
      elapsedMs: Date.now() - started,
      count: 0,
      chars: 0,
      tokens: 0,
      note: errMsg(e),
      preview: "",
      topUrls: [],
    };
  }
  const html = await res.text();
  const elapsedMs = Date.now() - started;
  const text = htmlToText(html);
  return {
    id: "direct",
    label: "Direct fetch baseline",
    sub: "native fetch + HTML strip",
    status: "success",
    elapsedMs,
    count: 1,
    chars: text.length,
    tokens: estimateTokens(text),
    quality: analyzeContent(text),
    hasMetadata: false, // raw text — no structured title/description
    statusCode: res.status,
    title: `raw ${html.length.toLocaleString()} chars HTML`,
    preview: text || "(no extractable text)",
    topUrls: [res.url || target],
  };
}

// ---- Query mode: model-native web search --------------------------------
export function nativeProvider() {
  if (process.env.OPENAI_API_KEY) return "openai";
  if (process.env.ANTHROPIC_API_KEY) return "anthropic";
  return null;
}

export async function runNativeSearch(query) {
  const provider = nativeProvider();
  if (!provider) {
    return {
      id: "native",
      label: "Native model web search",
      sub: "unavailable",
      status: "skipped",
      elapsedMs: 0,
      count: 0,
      chars: 0,
      tokens: 0,
      note: "Set OPENAI_API_KEY (or ANTHROPIC_API_KEY) to enable a live model-native web-search lane.",
      preview: "",
      topUrls: [],
    };
  }
  try {
    return provider === "openai"
      ? await runOpenAISearch(query)
      : await runAnthropicSearch(query);
  } catch (e) {
    return {
      id: "native",
      label: `Native web (${provider})`,
      sub: "error",
      status: "error",
      elapsedMs: 0,
      count: 0,
      chars: 0,
      tokens: 0,
      note: errMsg(e),
      preview: "",
      topUrls: [],
    };
  }
}

// OpenAI Responses API with the built-in web_search tool.
async function runOpenAISearch(query) {
  const model = process.env.OPENAI_MODEL || "gpt-4o";
  const started = Date.now();
  const res = await fetch("https://api.openai.com/v1/responses", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${process.env.OPENAI_API_KEY}`,
    },
    body: JSON.stringify({
      model,
      tools: [{ type: "web_search_preview" }],
      input: query,
    }),
    signal: AbortSignal.timeout(60000),
  });
  const elapsedMs = Date.now() - started;
  const json = await res.json();
  if (!res.ok) {
    throw new Error(json?.error?.message || `OpenAI HTTP ${res.status}`);
  }
  const text = openAiText(json);
  const urls = openAiCitations(json);
  return {
    id: "native",
    label: `Native web (OpenAI ${model})`,
    sub: "responses + web_search",
    status: "success",
    elapsedMs,
    count: urls.length || (text ? 1 : 0),
    chars: text.length,
    tokens: estimateTokens(text),
    quality: analyzeContent(text),
    hasMetadata: urls.length > 0,
    title: "model answer + citations",
    preview: text || "(empty response)",
    topUrls: urls,
  };
}

function openAiText(json) {
  if (typeof json?.output_text === "string" && json.output_text) return json.output_text;
  const out = Array.isArray(json?.output) ? json.output : [];
  const parts = [];
  for (const item of out) {
    for (const c of item?.content || []) {
      if (typeof c?.text === "string") parts.push(c.text);
    }
  }
  return parts.join("\n").trim();
}

function openAiCitations(json) {
  const urls = new Set();
  const out = Array.isArray(json?.output) ? json.output : [];
  for (const item of out) {
    for (const c of item?.content || []) {
      for (const a of c?.annotations || []) {
        if (a?.url) urls.add(a.url);
      }
    }
  }
  return [...urls];
}

// Anthropic Messages API with the server-side web_search tool.
async function runAnthropicSearch(query) {
  const model = process.env.ANTHROPIC_MODEL || "claude-sonnet-4-6";
  const started = Date.now();
  const res = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-api-key": process.env.ANTHROPIC_API_KEY,
      "anthropic-version": "2023-06-01",
    },
    body: JSON.stringify({
      model,
      max_tokens: 1024,
      tools: [{ type: "web_search_20250305", name: "web_search", max_uses: 5 }],
      messages: [{ role: "user", content: query }],
    }),
    signal: AbortSignal.timeout(60000),
  });
  const elapsedMs = Date.now() - started;
  const json = await res.json();
  if (!res.ok) {
    throw new Error(json?.error?.message || `Anthropic HTTP ${res.status}`);
  }
  const blocks = Array.isArray(json?.content) ? json.content : [];
  const text = blocks
    .filter((b) => b?.type === "text" && b.text)
    .map((b) => b.text)
    .join("\n")
    .trim();
  const urls = new Set();
  for (const b of blocks) {
    for (const c of b?.citations || []) {
      if (c?.url) urls.add(c.url);
    }
    if (b?.type === "web_search_tool_result") {
      for (const r of b?.content || []) {
        if (r?.url) urls.add(r.url);
      }
    }
  }
  return {
    id: "native",
    label: `Native web (Anthropic ${model})`,
    sub: "messages + web_search",
    status: "success",
    elapsedMs,
    count: urls.size || (text ? 1 : 0),
    chars: text.length,
    tokens: estimateTokens(text),
    quality: analyzeContent(text),
    hasMetadata: urls.size > 0,
    title: "model answer + citations",
    preview: text || "(empty response)",
    topUrls: [...urls],
  };
}

export { truncate };
