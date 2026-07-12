# FireFlex Live Compare

A small, live **comparison demo** that shows Firecrawl gives a model cleaner, more usable context than a raw fetch — often with fewer tokens too. Give it one input, press Enter, and it runs **two lanes in parallel** and shows the side-by-side outcome with real measured metrics.

No dashboards, no fake results, no spin — every number is a real round-trip, and the verdict only claims what the measurements support.

## Install

```bash
npm install
npm start
```

(Or `npm link` then run `fireflex`.)

## How the comparison works

You type **one** input. FireFlex auto-detects whether it's a URL or a natural-language query and picks the lanes:

**URL input** → page extraction:
- **Firecrawl** — live `scrape(url, { formats: ["markdown"], onlyMainContent: true })` → clean main-content markdown.
- **Direct fetch baseline** — native `fetch(url)` + crude HTML-to-text. No key required. This is "what you get without Firecrawl": raw, noisy, but real. Labeled honestly — it is **not** a model.

**Natural-language input** → web search:
- **Firecrawl** — live `search(query, { sources: ["web"], limit: 5 })` → titles, URLs, snippets.
- **Native model web search** — if `OPENAI_API_KEY` (OpenAI Responses API + `web_search`) or `ANTHROPIC_API_KEY` (Messages API + `web_search`) is set, runs a real model-native web search. **If no provider key is set, the lane is shown as `unavailable`** with the env var that enables it — it is never faked.

Both lanes run with `Promise.allSettled`, so one failing never breaks the other. For every completed lane you get: **elapsed ms, estimated tokens (chars/4), a quality profile (structure vs boilerplate), status, and a preview / top URLs**.

### The verdict picks the strongest *honest* claim

FireFlex measures more than token count. For each lane it computes a small **quality profile** (all real, none faked):

- **Structure** — markdown headings, links, and list items Firecrawl preserves (a raw fetch returns flat text → ~0).
- **Boilerplate** — count of nav/cookie/"sign in"/"subscribe"/footer markers left in the text (Firecrawl's `onlyMainContent` strips these; a raw fetch keeps them).
- **Nav-fragment ratio** — share of short, menu-like lines (raw fetch is full of them).

The big verdict then chooses the single strongest claim the numbers actually support, in this order:

1. **Token win** — only when Firecrawl's tokens are genuinely lower (*"58% fewer tokens"*).
2. **Cleaner-context win** — when structure/boilerplate clearly favor Firecrawl, even if tokens are similar or higher. In that case it says so plainly: *"uses 9% more tokens here — it keeps real link URLs + headings."*
3. **No win** — if the data doesn't support one, it says *"comparable on this page — try a messier one"* rather than spin.

Speed is always reported as an honest tradeoff line (a raw fetch is usually faster) — never the headline. **The verdict never implies "fewer tokens" unless Firecrawl actually used fewer.**

The evidence is shown as two side-by-side **lane cards**: Firecrawl is the primary (heavy orange) card; the baseline is honest and secondary.

## API keys

- **Firecrawl** (required): `export FIRECRAWL_API_KEY=fc-…` before launch, or press `k` and paste it. The key is masked and held **in memory only** — never written to disk. Optional `FIRECRAWL_API_URL` points at a self-hosted instance.
- **Native web search** (optional): `export OPENAI_API_KEY=…` or `export ANTHROPIC_API_KEY=…`. Optional `OPENAI_MODEL` / `ANTHROPIC_MODEL` override the default model.

## Built-in examples

Press `1`–`3` to load (and immediately run) a curated demo input:

1. **Marketing page** (`https://stripe.com`) — nav/cookie/footer chrome a raw fetch drags in. The default.
2. **Docs page** (`https://docs.firecrawl.dev`) — already fairly clean; a good honesty check (the win here is structure, not always tokens).
3. **Search query** — Firecrawl web search vs the native-web lane.

## Controls

- `Enter` / `r` — run the comparison
- `1` / `2` / `3` — load and run a built-in example
- `/` — edit the input (Enter saves, Esc cancels)
- `k` — set the Firecrawl API key (masked, memory-only)
- `e` — export the last comparison to `fireflex-compare-report.md`
- `↑` / `↓` — scroll the evidence cards
- `q` — quit

## Files

- `bin/fireflex.js` — blessed UI layout, key handling, example/run loop
- `lib/model.js` — state, parallel orchestration, curated examples, honest verdict engine, Markdown report
- `lib/render.js` — status bar, hero verdict, side-by-side lane cards (width-aware layout engine)
- `lib/firecrawl-live.js` — Firecrawl scrape/search lanes
- `lib/competitors.js` — direct-fetch baseline + native model web-search lanes
- `lib/util.js` — shared helpers (URL detection, HTML→text, token estimate, content-quality analysis)
