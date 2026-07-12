// FireFlex live-compare state + orchestration. Runs Firecrawl against a
// competitor/native lane in parallel and computes the deltas.
import { looksLikeUrl, estimateTokens } from "./util.js";
import { runFirecrawlScrape, runFirecrawlSearch } from "./firecrawl-live.js";
import { runDirectFetch, runNativeSearch, nativeProvider } from "./competitors.js";

// Curated demo inputs, selectable with number keys. Ordered strongest-first:
// the default is a chrome-heavy marketing page where a raw fetch drags in nav,
// cookie and footer noise that Firecrawl's onlyMainContent strips out.
export const EXAMPLES = [
  { key: "1", label: "Marketing page", hint: "nav · cookie · footer chrome", input: "https://stripe.com" },
  { key: "2", label: "Docs page", hint: "already fairly clean", input: "https://docs.firecrawl.dev" },
  { key: "3", label: "Search query", hint: "Firecrawl vs native web", input: "best open source web scraping tools 2025" },
];

export const DEFAULT_INPUT = EXAMPLES[0].input;
export const EXPORT_PATH = "fireflex-compare-report.md";

export function createModel() {
  return {
    input: DEFAULT_INPUT,
    // API key held only in memory; never persisted.
    apiKey: process.env.FIRECRAWL_API_KEY || "",
    keyFromEnv: Boolean(process.env.FIRECRAWL_API_KEY),
    status: "idle", // idle | running | done
    inputKind: "url", // url | query (last run)
    lanes: [], // normalized lane objects from the last comparison
    verdict: null, // structured verdict object from computeVerdict()
    ranAt: "", // human label of when the last run happened
  };
}

export function inputKindOf(model) {
  return looksLikeUrl(model.input.trim()) ? "url" : "query";
}

export function hasKey(model) {
  return Boolean(model.apiKey);
}

export function maskedKey(model) {
  if (!model.apiKey) return "none";
  const k = model.apiKey;
  if (k.length <= 8) return "•".repeat(k.length);
  return `${k.slice(0, 5)}…${k.slice(-4)}`;
}

export function nativeStatusLabel() {
  const p = nativeProvider();
  if (p === "openai") return "OpenAI";
  if (p === "anthropic") return "Anthropic";
  return null;
}

// Run both lanes live, in parallel, and store the normalized results.
export async function runComparison(model) {
  const input = model.input.trim();
  const kind = looksLikeUrl(input) ? "url" : "query";
  model.inputKind = kind;

  const specs =
    kind === "url"
      ? [
          { id: "firecrawl", label: "Firecrawl", run: () => runFirecrawlScrape(input, model.apiKey) },
          { id: "direct", label: "Direct fetch baseline", run: () => runDirectFetch(input) },
        ]
      : [
          { id: "firecrawl", label: "Firecrawl", run: () => runFirecrawlSearch(input, model.apiKey) },
          { id: "native", label: "Native model web search", run: () => runNativeSearch(input) },
        ];

  const settled = await Promise.allSettled(specs.map((s) => s.run()));
  model.lanes = settled.map((res, i) => {
    if (res.status === "fulfilled") return res.value;
    const spec = specs[i];
    return {
      id: spec.id,
      label: spec.label,
      sub: "error",
      status: "error",
      elapsedMs: 0,
      count: 0,
      chars: 0,
      tokens: 0,
      note: res.reason?.message || String(res.reason),
      preview: "",
      topUrls: [],
    };
  });
  model.verdict = computeVerdict(model.lanes, kind);
  model.status = "done";
  return model;
}

// Honest speed comparison as a tradeoff line (never the headline).
function speedLine(fc, other) {
  if (!(fc.elapsedMs > 0 && other.elapsedMs > 0)) return null;
  if (other.elapsedMs >= fc.elapsedMs * 1.1) {
    return { good: true, text: `${(other.elapsedMs / fc.elapsedMs).toFixed(1)}× faster than ${other.label.toLowerCase()}` };
  }
  if (fc.elapsedMs >= other.elapsedMs * 1.1) {
    return { good: false, text: `${other.label.toLowerCase()} was ${(fc.elapsedMs / other.elapsedMs).toFixed(1)}× faster — but returns raw, unstructured text` };
  }
  return null;
}

// Pick the single strongest HONEST claim from the actual measurements and
// return a structured verdict the renderer/report can display verbatim.
//
//   kind: token-win | quality-win | neutral | fc-solo | fc-error | none
//   good: whether this is a Firecrawl win (drives colour/icon)
//   headline / metric: plain strings (renderer adds colour + icons)
//   support: [{ good, text }] honest secondary lines
//
// Hard rule: never say/imply "fewer tokens" unless fc.tokens < other.tokens.
export function computeVerdict(lanes, inputKind = "url") {
  const fc = lanes.find((l) => l.id === "firecrawl");
  const other = lanes.find((l) => l.id !== "firecrawl");
  const n = (x) => Number(x || 0);
  const fmt = (x) => n(x).toLocaleString();

  if (!fc) return { kind: "none", good: false, headline: "No result.", support: [] };

  if (fc.status !== "success") {
    return {
      kind: "fc-error",
      good: false,
      headline: "Firecrawl lane failed",
      metric: "",
      support: [{ good: false, text: fc.note || "unknown error" }],
    };
  }

  // Baseline missing (e.g. native web search not configured): stand on
  // Firecrawl's own real result, honestly noting the baseline is absent.
  if (!other || other.status !== "success") {
    const what = inputKind === "url" ? "clean markdown" : `${fc.count} live result${fc.count === 1 ? "" : "s"}`;
    const support = [];
    if (other && other.status === "skipped") {
      support.push({ good: false, text: `Baseline lane not configured — ${other.note || "unavailable"}` });
    } else if (other && other.status === "error") {
      support.push({ good: false, text: `Baseline lane failed — ${other.note || "error"}` });
    }
    return {
      kind: "fc-solo",
      good: true,
      headline: `Firecrawl returned ${fmt(fc.tokens)} tokens of ${what}`,
      metric: `${fc.elapsedMs}ms`,
      support,
    };
  }

  // Both lanes succeeded — compute the real deltas.
  const fcTok = n(fc.tokens);
  const otTok = n(other.tokens);
  const fewerPct = otTok > 0 ? Math.round((1 - fcTok / otTok) * 100) : 0; // + => fc fewer
  const morePct = fcTok > 0 ? Math.round((1 - otTok / fcTok) * 100) : 0; // + => fc more

  const fcQ = fc.quality || {};
  const otQ = other.quality || {};
  const noiseCut = n(otQ.noise) - n(fcQ.noise); // + => fc stripped more boilerplate
  const structFc = n(fcQ.structure);
  const structOt = n(otQ.structure);

  const speed = speedLine(fc, other);

  // Quality detail lines shared by the win branches (only when meaningful).
  const qualitySupport = () => {
    const out = [];
    if (noiseCut >= 3) {
      out.push({ good: true, text: `stripped ${noiseCut} boilerplate/nav markers the raw fetch left in` });
    }
    if (structFc >= 4 && structFc >= structOt + 4) {
      out.push({ good: true, text: `kept ${n(fcQ.headings)} headings + ${n(fcQ.links)} links as structured markdown` });
    }
    return out;
  };

  // 1) Clear token win.
  if (fcTok < otTok && fewerPct >= 10) {
    return {
      kind: "token-win",
      good: true,
      headline: `${fewerPct}% fewer tokens — cleaner context for the model`,
      metric: `${fmt(fcTok)} vs ${fmt(otTok)} tokens`,
      support: [...qualitySupport(), ...(speed ? [speed] : [])],
    };
  }

  // 2) Cleaner-context win on quality, even if tokens are similar/higher.
  const qualityStrong =
    (structFc >= 6 && structFc >= structOt + 5) || (noiseCut >= 6 && n(otQ.noise) >= n(fcQ.noise) * 2 + 2);
  if (qualityStrong) {
    const support = [];
    // Be explicit and honest about the token direction.
    if (fcTok < otTok && fewerPct >= 1) {
      support.push({ good: true, text: `${fewerPct}% fewer tokens too (${fmt(fcTok)} vs ${fmt(otTok)})` });
    } else if (fcTok > otTok && morePct >= 1) {
      support.push({ good: false, text: `uses ${morePct}% more tokens here (${fmt(fcTok)} vs ${fmt(otTok)}) — it keeps real link URLs + headings` });
    }
    if (speed) support.push(speed);
    const metric =
      noiseCut >= 4
        ? `${n(fcQ.noise)} vs ${n(otQ.noise)} boilerplate markers`
        : `${structFc} vs ${structOt} structural elements`;
    return {
      kind: "quality-win",
      good: true,
      headline: "Cleaner context — structured markdown, not raw HTML noise",
      metric,
      support,
    };
  }

  // 3) Marginal token win (smaller than 10% but real).
  if (fcTok < otTok && fewerPct >= 1) {
    return {
      kind: "token-win",
      good: true,
      headline: `${fewerPct}% fewer tokens than the raw fetch`,
      metric: `${fmt(fcTok)} vs ${fmt(otTok)} tokens`,
      support: [...qualitySupport(), ...(speed ? [speed] : [])],
    };
  }

  // 4) No honest win on this page — say so plainly, point at messier examples.
  const support = [];
  if (fcTok > otTok && morePct >= 1) {
    support.push({ good: false, text: `Firecrawl used ${morePct}% more tokens here (${fmt(fcTok)} vs ${fmt(otTok)})` });
  }
  if (noiseCut >= 1) {
    support.push({ good: true, text: `it did strip ${noiseCut} boilerplate marker${noiseCut === 1 ? "" : "s"} the raw fetch kept` });
  }
  if (speed) support.push(speed);
  return {
    kind: "neutral",
    good: false,
    headline: "Comparable on this page — try a messier one (press 1–3 for examples)",
    metric: `${fmt(fcTok)} vs ${fmt(otTok)} tokens`,
    support,
  };
}

// Flatten a structured verdict into plain bullet lines for the export report.
export function verdictReportLines(verdict) {
  if (!verdict || verdict.kind === "none") return [];
  const lines = [];
  const tag = verdict.good ? "✓" : "•";
  lines.push(`${tag} ${verdict.headline}${verdict.metric ? ` (${verdict.metric})` : ""}`);
  for (const s of verdict.support || []) lines.push(`  - ${s.text}`);
  return lines;
}

// Build a Markdown comparison report from the last run.
export function buildReport(model) {
  if (!model.lanes.length) return "# FireFlex — no comparison yet\n\nRun a comparison first.\n";
  const lines = [];
  lines.push(`# FireFlex live comparison — ${model.inputKind} mode`);
  lines.push("");
  lines.push(`- **Input:** ${model.input}`);
  lines.push(`- **Mode:** ${model.inputKind === "url" ? "URL → scrape vs direct fetch" : "Query → search vs native model web search"}`);
  lines.push("");

  if (model.verdict) {
    lines.push("## Verdict");
    lines.push("");
    for (const line of verdictReportLines(model.verdict)) lines.push(line);
    lines.push("");
  }

  lines.push("## Lanes");
  lines.push("");
  lines.push("| Lane | Status | Time (ms) | ~Tokens | Structure | Boilerplate |");
  lines.push("| --- | --- | --- | --- | --- | --- |");
  for (const l of model.lanes) {
    const ok = l.status === "success";
    const t = ok ? l.elapsedMs : "—";
    const toks = ok ? l.tokens.toLocaleString() : "—";
    const struct = ok && l.quality ? l.quality.structure : "—";
    const noise = ok && l.quality ? l.quality.noise : "—";
    lines.push(`| ${l.label} | ${l.status} | ${t} | ${toks} | ${struct} | ${noise} |`);
  }
  lines.push("");

  for (const l of model.lanes) {
    lines.push(`## ${l.label}`);
    lines.push("");
    if (l.sub) lines.push(`_${l.sub}_`);
    if (l.note) lines.push(`> ${l.note}`);
    if (l.topUrls?.length) {
      lines.push("");
      lines.push("Top URLs:");
      for (const u of l.topUrls.slice(0, 8)) lines.push(`- ${u}`);
    }
    if (l.preview) {
      lines.push("");
      lines.push("```");
      lines.push(l.preview.slice(0, 4000));
      lines.push("```");
    }
    lines.push("");
  }

  return lines.join("\n");
}

export { estimateTokens };
