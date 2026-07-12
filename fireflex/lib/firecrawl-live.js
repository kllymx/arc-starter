// Firecrawl lanes for the live comparison.
// Each runner returns a normalized "lane" object the UI can render directly.
import { Firecrawl } from "firecrawl";
import { estimateTokens, normalizeUrl, truncate, analyzeContent } from "./util.js";

function makeClient(apiKey) {
  const key = apiKey || process.env.FIRECRAWL_API_KEY;
  if (!key) {
    const err = new Error("No Firecrawl API key. Press k to set one, or export FIRECRAWL_API_KEY.");
    err.code = "NO_KEY";
    throw err;
  }
  const opts = { apiKey: key };
  if (process.env.FIRECRAWL_API_URL) opts.apiUrl = process.env.FIRECRAWL_API_URL;
  return new Firecrawl(opts);
}

// Live scrape of a single URL → clean main-content markdown.
export async function runFirecrawlScrape(url, apiKey) {
  const client = makeClient(apiKey);
  const started = Date.now();
  const doc = await client.scrape(normalizeUrl(url), {
    formats: ["markdown"],
    onlyMainContent: true,
    timeout: 60000,
  });
  const elapsedMs = Date.now() - started;

  const markdown = doc?.markdown || "";
  const metadata = doc?.metadata || {};
  const title = metadata.title || metadata.ogTitle || "(untitled)";
  const sourceURL = metadata.sourceURL || doc?.url || normalizeUrl(url);

  return {
    id: "firecrawl",
    label: "Firecrawl",
    sub: "scrape · onlyMainContent",
    status: "success",
    elapsedMs,
    count: markdown ? 1 : 0,
    chars: markdown.length,
    tokens: estimateTokens(markdown),
    quality: analyzeContent(markdown),
    hasMetadata: Boolean(metadata.title || metadata.description),
    statusCode: metadata.statusCode,
    title,
    preview: markdown,
    topUrls: [sourceURL],
  };
}

// Live web search → top results with titles, URLs, snippets.
export async function runFirecrawlSearch(query, apiKey) {
  const client = makeClient(apiKey);
  const started = Date.now();
  const res = await client.search(query, {
    sources: ["web"],
    limit: 5,
    timeout: 60000,
  });
  const elapsedMs = Date.now() - started;

  const web = Array.isArray(res?.web) ? res.web : [];
  const results = web.map((r) => ({
    title: r.title || r.metadata?.title || "(untitled)",
    url: r.url || r.metadata?.sourceURL || "",
    snippet: r.description || r.markdown || r.snippet || "",
  }));

  const preview = results
    .map((r, i) => `${i + 1}. ${r.title}\n   ${r.url}\n   ${truncate(r.snippet, 200)}`)
    .join("\n\n");

  return {
    id: "firecrawl",
    label: "Firecrawl",
    sub: "search · web",
    status: "success",
    elapsedMs,
    count: results.length,
    chars: preview.length,
    tokens: estimateTokens(preview),
    quality: analyzeContent(preview),
    hasMetadata: results.length > 0,
    title: `${results.length} result${results.length === 1 ? "" : "s"}`,
    preview,
    topUrls: results.map((r) => r.url).filter(Boolean),
  };
}
