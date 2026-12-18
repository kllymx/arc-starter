---
name: query
description: Search the person's ARC wiki and answer from it. Use when they ask about their business, customers, team, projects, pricing, or past decisions, or ask "what do we know about", "what did we decide", or "check the wiki".
---

# /arc:query

Answer from the ARC brain's wiki before answering from general knowledge.

## 1. Search

From the brain folder (the "Brain folder" line in the ARC session context, or
`$ARC_BRAIN`), run:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/arc" wiki_query.py "<the question's key terms>" --k 5
```

It ranks wiki articles by keyword overlap and prints paths, one-line summaries,
and excerpts. In a company brain it also searches the local `private/wiki/`.
Add `--full` to print whole articles when the excerpts aren't enough.

The first run in a new plugin version can take a minute while the launcher
installs the plugin's locked Python dependencies into the plugin's data folder.

If the launcher can't run (no `uv`, as in Cowork, or the path isn't filled in, as
in Codex without the launcher line in context), read `wiki/index.md` and open
the articles it points to instead.

## 2. Answer

- Open the top articles before answering, and name the ones you used (for
  example `wiki/concepts/pricing.md`).
- If the wiki doesn't cover the question, say that plainly, then answer from
  general knowledge and mark which parts are which.
- If the answer turned up something worth keeping, offer `arc:capture`.
