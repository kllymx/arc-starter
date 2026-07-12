// Render helpers for the FireFlex live comparison.
// Pure functions: each returns a string with blessed tag markup ({color-fg}…{/}).
// The visual story is "two lanes, same input, measured live" — Firecrawl is
// always the primary (heavy orange) card; the baseline is honest and secondary.
import { maskedKey, inputKindOf, nativeStatusLabel, EXAMPLES } from "./model.js";
import { formatBytes } from "./util.js";

const FLAME = "🔥";
const ORANGE = "#ff7a18";
const ORANGE_LT = "#ff9d4d";

// ---- width-aware string helpers ----------------------------------------
// Blessed tags ({red-fg}, {/}, {bold}, {#ff7a18-fg}) take zero display width.
// Literal braces are escaped as {open}/{close} and count as one char each.
// Only two wide glyphs are ever emitted (🔥, ⚡); whitelist keeps padding exact.
const WIDE = new Set([0x1f525, 0x26a1]);

function charWidth(cp) {
  if (cp === 0xfe0f) return 0; // variation selector-16
  return WIDE.has(cp) ? 2 : 1;
}

function detag(s) {
  // Escaped literal braces ({open}/{close}) count as one display char each;
  // style tags ({red-fg}, {/}, {bold}, {#ff7a18-fg}) take zero width.
  return String(s)
    .replace(/\{open\}/g, "\u0001")
    .replace(/\{close\}/g, "\u0001")
    .replace(/\{[^}]*\}/g, "")
    .replace(/\u0001/g, "x");
}

// Display width of a tagged string.
function visw(s) {
  let w = 0;
  for (const ch of detag(s)) w += charWidth(ch.codePointAt(0));
  return w;
}

// Pad a tagged string on the right to display width n.
function padEnd(s, n) {
  const gap = n - visw(s);
  return gap > 0 ? s + " ".repeat(gap) : s;
}

// Truncate plain text (no tags) to a display width, adding an ellipsis.
function clip(text, n) {
  const str = String(text);
  let w = 0;
  let out = "";
  for (const ch of str) {
    const cw = charWidth(ch.codePointAt(0));
    if (w + cw > n - 1 && str.length > out.length) {
      return out + "…";
    }
    out += ch;
    w += cw;
  }
  return out;
}

function esc(text) {
  return String(text).replace(/[{}]/g, (ch) => (ch === "{" ? "{open}" : "{close}"));
}

// Wrap plain text into lines of a max display width.
function wrap(text, width) {
  width = Math.max(8, width);
  const out = [];
  for (const raw of String(text).split("\n")) {
    let line = raw.replace(/\t/g, "  ").replace(/[  ]+/g, " ").trim();
    if (!line) {
      out.push("");
      continue;
    }
    while (visw(line) > width) {
      let cut = line.lastIndexOf(" ", width);
      if (cut <= 0) cut = width;
      out.push(line.slice(0, cut).trimEnd());
      line = line.slice(cut).replace(/^\s+/, "");
    }
    out.push(line);
  }
  return out;
}

// ---- top chrome ---------------------------------------------------------

// Top status bar: brand + Firecrawl key state + native-provider state.
export function renderStatusBar(model) {
  let key;
  if (!model.apiKey) {
    key = "{red-fg}● firecrawl: no key{/}";
  } else if (model.keyFromEnv) {
    key = `{green-fg}● firecrawl: env · ${maskedKey(model)}{/}`;
  } else {
    key = `{green-fg}● firecrawl: ${maskedKey(model)}{/}`;
  }
  const native = nativeStatusLabel();
  const nativeTag = native
    ? `{green-fg}● native: ${native}{/}`
    : "{gray-fg}○ native: off{/}";
  return ` {bold}{${ORANGE}-fg}${FLAME} FireFlex{/} {gray-fg}· Live Compare{/}     ${key}    ${nativeTag}`;
}

export function renderTagline() {
  return " {gray-fg}Same input, two lanes, measured live — see how much cleaner Firecrawl's context is.{/}";
}

// Label for the bordered input box (mode auto-detected from the input).
export function inputBoxLabel(model) {
  const kind = inputKindOf(model);
  return kind === "url"
    ? ` {cyan-fg}URL{/} {gray-fg}· scrape vs direct fetch{/} `
    : ` {magenta-fg}QUERY{/} {gray-fg}· search vs native web{/} `;
}

// Content line shown inside the input box.
export function renderInputLine(model) {
  const value = model.input ? esc(model.input) : "{gray-fg}(empty — press / to type a URL or a question){/}";
  return `{white-fg}${value}{/}`;
}

// The action hint sitting right under the input box.
export function renderHint() {
  return (
    ` {bold}{${ORANGE_LT}-fg}Enter ▸ Run Live Comparison{/}` +
    `    {gray-fg}1-3{/} examples    {gray-fg}/{/} edit    {gray-fg}k{/} key    {gray-fg}e{/} export    {gray-fg}q{/} quit`
  );
}

// ---- verdict (hero) -----------------------------------------------------

const RULE = (label, width, color = "gray") => {
  const head = `{${color}-fg}── {bold}${label}{/}{${color}-fg} `;
  const fill = Math.max(0, width - (label.length + 4));
  return `${head}${"─".repeat(fill)}{/}`;
};

// Big-verdict-first block. Displays the single strongest HONEST claim that
// the model already chose (model.verdict); render only formats it.
export function renderVerdict(model, width = 90) {
  const w = Math.max(40, width);
  const top = RULE("VERDICT", w, ORANGE);

  if (model.status === "idle") {
    return [top, " {gray-fg}Press Enter to run — the verdict and the numbers land here.{/}"].join("\n");
  }
  if (model.status === "running") {
    return [top, ` {${ORANGE_LT}-fg}◍ running both lanes live…{/} {gray-fg}measuring time, tokens, structure & boilerplate{/}`].join("\n");
  }

  const v = model.verdict;
  if (!v || v.kind === "none") return [top, " {gray-fg}No result.{/}"].join("\n");

  const lines = [top];
  const isWin = v.good;
  const headColor = v.kind === "fc-error" ? "red" : isWin ? ORANGE_LT : "yellow";
  const icon = v.kind === "fc-error" ? "{red-fg}✗{/}" : isWin ? `{green-fg}▲{/}` : `{yellow-fg}△{/}`;
  const flame = isWin && v.kind !== "neutral" ? `${FLAME} ` : "";

  // Headline + compact metric on one line (drop metric if it would overflow).
  const headTxt = `${flame}${esc(clip(v.headline, w - 6))}`;
  let head = ` ${icon} {bold}{${headColor}-fg}${headTxt}{/}`;
  if (v.metric) {
    const withMetric = `${head}   {gray-fg}${esc(v.metric)}{/}`;
    head = visw(withMetric) <= w ? withMetric : head;
  }
  lines.push(head);

  // Up to two honest supporting lines (box shows rule + 3 lines).
  for (const s of (v.support || []).slice(0, 2)) {
    const m = s.good ? "{green-fg}▲{/}" : "{gray-fg}△{/}";
    lines.push(` ${m} {gray-fg}${esc(clip(s.text, w - 4))}{/}`);
  }

  return lines.join("\n");
}

// ---- evidence (lane cards) ---------------------------------------------

const DOT = {
  success: "{green-fg}✓{/}",
  error: "{red-fg}✗{/}",
  skipped: "{yellow-fg}○{/}",
};

// Build one lane card as { top, rows[], bottom, width }. Inner rows are
// assembled first so renderEvidence can equalize height before the borders
// are attached (keeps both cards' bottom edges aligned).
function laneCardParts(lane, W, primary) {
  const B = primary
    ? { tl: "┏", tr: "┓", bl: "┗", br: "┛", h: "━", v: "┃" }
    : { tl: "┌", tr: "┐", bl: "└", br: "┘", h: "─", v: "│" };
  const accent = primary ? ORANGE : "gray";
  const inner = W - 4; // 1 space padding inside each border

  // Title embedded in the top border.
  const badge = primary ? `${FLAME} ` : "";
  const titleTxt = ` ${badge}{bold}{${primary ? ORANGE_LT : "white"}-fg}${esc(lane.label.toUpperCase())}{/} `;
  const titleW = visw(`${B.h} ${badge}${lane.label.toUpperCase()} `);
  const fill = Math.max(1, W - 2 - titleW);
  const top = `{${accent}-fg}${B.tl}${B.h}{/}${titleTxt}{${accent}-fg}${B.h.repeat(fill)}${B.tr}{/}`;
  const bottom = `{${accent}-fg}${B.bl}${B.h.repeat(W - 2)}${B.br}{/}`;

  const row = (content) => `{${accent}-fg}${B.v}{/} ${padEnd(content, inner)} {${accent}-fg}${B.v}{/}`;
  const blank = () => row("");
  const rows = [];

  rows.push(row(`{gray-fg}${esc(clip(lane.sub || "", inner))}{/}`));

  if (lane.status === "skipped") {
    rows.push(blank());
    rows.push(row(`${DOT.skipped} {yellow-fg}not configured{/}`));
    rows.push(blank());
    for (const l of wrap(lane.note || "Unavailable.", inner)) rows.push(row(`{gray-fg}${esc(l)}{/}`));
  } else if (lane.status === "error") {
    rows.push(blank());
    rows.push(row(`${DOT.error} {red-fg}failed{/}`));
    rows.push(blank());
    for (const l of wrap(lane.note || "Request failed.", inner)) rows.push(row(`{red-fg}${esc(l)}{/}`));
  } else {
    // Stat strip: tokens are the headline, time + size secondary.
    const tokColor = primary ? ORANGE_LT : "white";
    rows.push(
      row(
        `${DOT.success} {bold}{${tokColor}-fg}${Number(lane.tokens).toLocaleString()}{/} {gray-fg}tokens{/}` +
          `   {gray-fg}${lane.elapsedMs}ms · ${formatBytes(lane.chars)}{/}`
      )
    );
    // Quality strip — measured structure vs boilerplate (page extraction only).
    const q = lane.quality;
    if (q && lane.count <= 1) {
      const noisy = q.noise >= 5 || q.fragRatio >= 0.5;
      const clean = q.structure >= 4 && q.noise <= 2;
      const qc = noisy ? "yellow" : clean ? "green" : "gray";
      let qt = `${q.structure} structure · ${q.noise} boilerplate`;
      // Only append the nav-fragment signal when it fits the card cleanly.
      if (q.fragRatio >= 0.4) {
        const withFrag = `${qt} · ${Math.round(q.fragRatio * 100)}% nav`;
        if (withFrag.length <= inner - 2) qt = withFrag;
      }
      rows.push(row(`{${qc}-fg}◆ ${esc(clip(qt, inner - 2))}{/}`));
    }
    rows.push(blank());
    // Top URLs (search mode) then a content preview.
    let shown = 0;
    if (lane.topUrls?.length && lane.count > 1) {
      for (const u of lane.topUrls.slice(0, 2)) {
        rows.push(row(`{blue-fg}${esc(clip(u, inner))}{/}`));
        shown++;
      }
      if (shown) rows.push(blank());
    }
    const previewLines = wrap(lane.preview || "(empty)", inner);
    const room = Math.max(3, 9 - shown);
    for (const l of previewLines.slice(0, room)) rows.push(row(`{white-fg}${esc(l)}{/}`));
    if (previewLines.length > room) rows.push(row(`{gray-fg}… (press e to export the full content){/}`));
  }

  return { top, rows, bottom, blank, width: W };
}

// Join equal-height card blocks horizontally with a gutter.
function joinCards(blocks, widths, gutter = 2) {
  const height = Math.max(...blocks.map((b) => b.length));
  const padded = blocks.map((b, i) => {
    const filled = b.slice();
    while (filled.length < height) filled.push(" ".repeat(widths[i]));
    return filled.map((ln) => padEnd(ln, widths[i]));
  });
  const out = [];
  const gap = " ".repeat(gutter);
  for (let r = 0; r < height; r++) out.push(padded.map((b) => b[r]).join(gap));
  return out.join("\n");
}

// The evidence area: the empty-state teaser, or side-by-side lane cards.
export function renderEvidence(model, width = 90) {
  const w = Math.max(48, width);

  if (!model.lanes.length) {
    const exLines = EXAMPLES.map(
      (e) => `   {${ORANGE_LT}-fg}${e.key}{/} {white-fg}${esc(e.label)}{/}  {gray-fg}${esc(e.input)} · ${esc(e.hint)}{/}`
    );
    return [
      RULE("HOW IT WORKS", w, "gray"),
      "",
      ` {bold}{${ORANGE_LT}-fg}${FLAME} Firecrawl{/}     {gray-fg}clean main-content markdown — structured, low-boilerplate context{/}`,
      "   {white-fg}Direct fetch{/}  {gray-fg}raw HTML stripped to text — fast, but noisy and bloated{/}",
      "   {white-fg}Native web{/}    {gray-fg}a real model-native search (needs a provider key to enable){/}",
      "",
      ` {gray-fg}Try a built-in example:{/}`,
      ...exLines,
      "",
      ` {bold}{${ORANGE_LT}-fg}Press Enter to run{/} {gray-fg}— or 1-3 to load an example, / to type your own.{/}`,
    ].join("\n");
  }

  // Order: Firecrawl first (primary), baseline second.
  const ordered = [...model.lanes].sort((a, b) => (a.id === "firecrawl" ? -1 : b.id === "firecrawl" ? 1 : 0));
  const gutter = 2;
  const cardW = Math.floor((w - gutter) / 2);
  const widths = [cardW, w - gutter - cardW];
  const parts = ordered.map((lane, i) => laneCardParts(lane, widths[i], lane.id === "firecrawl"));

  // Equalize body height so both cards' bottom borders line up.
  const bodyH = Math.max(...parts.map((p) => p.rows.length));
  const cards = parts.map((p) => {
    const rows = p.rows.slice();
    while (rows.length < bodyH) rows.push(p.blank());
    return [p.top, ...rows, p.bottom];
  });

  return [RULE("EVIDENCE", w, "gray"), "", joinCards(cards, widths, gutter)].join("\n");
}

// Persistent footer / flash line.
export const FOOTER =
  " {gray-fg}Firecrawl vs the raw web — every number is a real round-trip.{/} ";
