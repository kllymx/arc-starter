---
name: capture
description: Save a fact, decision, preference, or note into the person's ARC brain right now. Use when they say "remember this", "capture this", "add this to ARC" or "note that", or when a decision worth keeping comes up and they agree to save it. Works in Claude Code, Cowork, and Codex.
---

# /arc:capture

Append what the person wants kept to today's daily log in their ARC brain. ARC's
compiler turns daily logs into wiki articles later, so a capture is a short dated
note, not a wiki edit.

## 1. Find the brain

Use the first one that applies:

1. The "Brain folder" line in the ARC session context, or `$ARC_BRAIN`.
2. The session folder, or a connected folder, that contains `.arc/brain.json`
   (or, in an older brain, both `context/overview.md` and `wiki/index.md`).
3. The plugin's configured brain folder: `${user_config.brain_dir}` (empty when the
   person hasn't set one).

If none applies, say so and ask the person to open or connect their brain folder.
Don't capture into any other folder.

## 2. Pick the daily log

Read `context/sharing.md` in the brain. The line `- Mode:` says `personal` or
`company`.

- Personal mode: `daily/YYYY-MM-DD.md`
- Company mode: `private/daily/YYYY-MM-DD.md` (stays on this computer until the
  person promotes it)

Use today's local date. If the file doesn't exist, create it with the heading
`# Daily Log: YYYY-MM-DD` and a blank line.

## 3. Append

```markdown
## Capture (HH:MM)

- One line per fact or decision, in plain language.
- Who said it or where it came from, when that matters.

_provenance: manual capture, captured=YYYY-MM-DDTHH:MM_
```

Keep entries short and factual. Tell the person what you saved and where.

## Boundaries

- Never edit wiki articles or `context/` files from this skill. If the person
  wants a wiki change, do it as a separate, explicit step.
- In a company brain, never copy anything from `private/` into shared folders
  (`wiki/`, `context/`, `daily/`).
- Never write secrets, passwords, API keys, or tokens into the brain.
- Don't run git here. The plugin commits and pushes after the session (Claude
  Code and Codex), and `arc:sync` does it on request. Cowork can't push.
