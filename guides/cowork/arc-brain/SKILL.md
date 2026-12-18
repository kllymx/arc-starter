---
name: arc-brain
description: Work from the person's ARC second brain, a connected folder with context/, wiki/ and daily/ folders. Use when they ask about their business, customers, team, projects or past decisions, or say "remember this", "capture this", or "add this to ARC".
---

# ARC brain (Cowork and chat)

ARC is a folder-based second brain. The full ARC loop (context at session start,
capture at session end, git sync) runs in Claude Code and in the Code tab of the
Claude desktop app. This skill is the lighter version for Cowork: read the brain,
answer from it, and capture new knowledge into the folder. The Code tab compiles and
syncs it later.

## 1. Find the ARC folder

Look in the connected folders for one that contains `context/overview.md` and
`wiki/index.md`. If none is connected, say so and ask the person to connect their
ARC folder to this task. Don't answer from memory as if you had read it.

## 2. Orient

Read, in this order, and keep it brief:

1. `context/overview.md`: what the business is.
2. `context/memory.md`: the person's preferences and corrections. Follow them.
3. `wiki/index.md`: the map of the wiki. In a company brain, also read
   `private/wiki/index.md` if it exists (the person's own notes).
4. `context/sharing.md`: the line `- Mode:` says `personal` or `company`.

## 3. Answer from the wiki

Open the articles the index points to before answering. Name the article you used
(for example `wiki/concepts/pricing.md`). If the wiki doesn't cover the question, say
that plainly, then answer from general knowledge and mark which parts are which.

## 4. Capture

When the person asks to remember something, or a decision, fact, or preference worth
keeping comes up, append it to today's daily log:

- Company mode: `private/daily/YYYY-MM-DD.md` (stays on this computer)
- Personal mode: `daily/YYYY-MM-DD.md`

If the file doesn't exist, start it with the same heading ARC's own logs use (copy
it from an older log in that folder, or write `# Daily Log` and the date). Then
append:

```markdown
## Cowork capture (HH:MM)

- One line per fact or decision, in plain language.
- Who said it or where it came from, when that matters.
```

Keep entries short and factual. Tell the person what you captured. ARC's compiler
turns these logs into wiki articles the next time it runs in the Code tab.

## Boundaries

- Never run git commands and never try to push. Cowork can't push to GitHub;
  captures reach the repo when the person next opens the folder in the Code tab
  (session end) or when their nightly sync task runs.
- Don't edit wiki articles or files in `context/` unless the person asks for that
  specific change.
- In a company brain, never copy anything from `private/` into shared files
  (`wiki/`, `context/`, `daily/`). Sharing goes through `/promote` in the Code tab.
- Never write secrets, passwords, or API keys into the folder.
