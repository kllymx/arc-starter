// Small shared helpers used by every lane and the renderer.
// Pure functions only — no SDK or terminal concerns.

// Rough token estimate: ~4 chars per token is the common heuristic.
export function estimateTokens(text) {
  if (!text) return 0;
  return Math.round(String(text).length / 4);
}

export function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function truncate(text, n) {
  if (!text) return "";
  const clean = String(text).replace(/\s+/g, " ").trim();
  return clean.length > n ? `${clean.slice(0, n)}…` : clean;
}

// Heuristic: does this input look like a URL (vs a natural-language query)?
export function looksLikeUrl(input) {
  if (!input) return false;
  const s = String(input).trim();
  if (/\s/.test(s)) return false; // any whitespace => treat as a query
  if (/^https?:\/\//i.test(s)) return true;
  // bare domain like example.com or sub.example.co.uk/path
  return /^[a-z0-9-]+(\.[a-z0-9-]+)+(\/\S*)?$/i.test(s);
}

export function normalizeUrl(input) {
  const s = String(input).trim();
  return /^https?:\/\//i.test(s) ? s : `https://${s}`;
}

// Crude HTML → text: enough to make a raw fetch "readable", deliberately
// NOT as clean as Firecrawl's main-content extraction. That contrast is the point.
export function htmlToText(html) {
  return String(html)
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<noscript[\s\S]*?<\/noscript>/gi, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<\/(p|div|section|article|h[1-6]|li|br|tr|ul|ol)\s*>/gi, "\n")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&#(\d+);/g, (_, d) => String.fromCharCode(Number(d)))
    .replace(/[ \t]+/g, " ")
    .replace(/\n[ \t]+/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function errMsg(e) {
  return e?.message || String(e);
}

// Boilerplate / UI-chrome phrases that Firecrawl's onlyMainContent strips but
// a raw HTML→text fetch leaves behind. Counting them is a rough but honest
// signal of how much non-content noise a lane returned.
const NOISE_MARKERS = [
  "cookie", "consent", "accept all", "privacy policy", "terms of service",
  "all rights reserved", "skip to content", "skip to main", "subscribe",
  "newsletter", "sign in", "log in", "sign up", "back to top", "follow us",
  "advertisement", "sponsored", "navigation", "main menu",
];

// Measurable, non-faked quality signals for a chunk of extracted text.
// `noise`     — count of boilerplate-marker hits (lower is cleaner)
// `headings`  — markdown headings (structure Firecrawl preserves)
// `links`     — markdown links [text](url) (structure)
// `lists`     — markdown list items (structure)
// `fragRatio` — share of short, punctuation-less lines (nav/menu soup)
export function analyzeContent(text) {
  const str = String(text || "");
  const lower = str.toLowerCase();

  let noise = 0;
  for (const m of NOISE_MARKERS) {
    let i = 0;
    while ((i = lower.indexOf(m, i)) !== -1) {
      noise++;
      i += m.length;
    }
  }

  const headings = (str.match(/^#{1,6}\s+\S/gm) || []).length;
  const links = (str.match(/\[[^\]]+\]\([^)]+\)/g) || []).length;
  const lists = (str.match(/^\s*([-*+]|\d+\.)\s+\S/gm) || []).length;

  const lines = str.split("\n").map((l) => l.trim()).filter(Boolean);
  const frags = lines.filter((l) => l.length < 25 && !/[.!?:]$/.test(l)).length;
  const fragRatio = lines.length ? frags / lines.length : 0;

  return {
    noise,
    headings,
    links,
    lists,
    fragRatio,
    structure: headings + links + lists,
  };
}
