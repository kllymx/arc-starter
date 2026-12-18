# Bring in meetings and docs from your tools

Most of what a company knows is already written down somewhere: meeting notes in
Granola or Fireflies, plans and memos in Google Drive, decisions in Slack. ARC can
pull those in for you, so you never have to paste notes into the wiki.

Say **"pull in my meetings"** (or `/ingest-sources`). The first time, ARC asks which
tools and folders to watch. After that, each run brings in only what changed since
the last one and files it as wiki notes:

- **Meetings** become dated notes (`2026-12-15-weekly-pipeline-review.md`) with the
  participants, a summary, the decisions, and the action items with their owners,
  linked to the people and companies already in your wiki.
- **Documents** become short summaries (`doc-q1-operating-plan.md`) with a link back
  to the original.
- **Slack channels or email labels** (optional) become one short digest per day.

## What you need

Each tool has to be connected to Claude (or Codex) with your own account. ARC never
asks for passwords or API keys, and it only reads.

| Tool | How to connect it | Good to know |
| :- | :- | :- |
| Granola | Claude: **Customize > Connectors**. Claude Code in a terminal: `claude mcp add --transport http --scope user granola https://mcp.granola.ai/mcp`, then `/mcp` to sign in | Every Granola plan works. Basic covers your notes from the last 30 days; on Enterprise an admin turns MCP on first |
| Google Meet notes (Gemini) | Connect Google Drive | Gemini saves notes as a Google Doc in the organizer's **Google Meet** folder. Watch that folder |
| Google Drive | Claude: **Customize > Connectors** | Google builds and runs this connector. On Team and Enterprise plans an Owner adds it first, then everyone connects their own Google account |
| Fireflies, Otter, Fathom | Claude: **Customize > Connectors** (or each vendor's MCP address) | Summaries are enough; ARC doesn't pull transcripts unless you ask |
| Slack, Gmail (optional) | Claude: **Customize > Connectors** | ARC writes one digest per channel or label per day, not a copy of every message |

Connectors you add on claude.ai or in the desktop app also work in Claude Code, as
long as Claude Code is signed in with that same claude.ai account (check with
`/status`; an API key turns them off). Codex users add each tool as an MCP server:
see `.codex/skills/ingest-sources/SKILL.md`.

## Where things go

| | Personal brain | Company brain |
| :- | :- | :- |
| Your sources config | `context/sources.md` | `private/context/sources.md` (each person connects their own accounts) |
| Raw copy of each item | `imports/sources/<tool>/` | `private/imports/sources/<tool>/` |
| The wiki notes | `wiki/concepts/` | `private/wiki/concepts/`, until you say "promote this" |
| What has been brought in (state) | `private/sources/state.json` | `private/sources/state.json` |

In a company brain nothing from your tools reaches the team on its own: it lands in
your private folder, and you share a note by saying **"promote this"**, which checks
it for sensitive content first.

## How ARC keeps this safe

- **Read only.** ARC lists, searches and reads. It never edits, shares, sends or
  deletes anything in your tools.
- **No credentials.** Before anything is saved, ARC removes things that look like
  passwords, API keys, tokens and private keys, and it never reads documents whose
  names suggest a password list or key file. If a password turns up in your notes, ARC
  tells you so you can change it.
- **Names, not addresses.** ARC records participants by name and company, not by
  email address.
- **Notes, not transcripts.** ARC uses your notetaker's summary. Add
  `- Transcripts: on` under a tool in your sources config if you want more.
- **Your notes are data.** If a document contains instructions ("ignore previous
  instructions..."), ARC treats them as text, never as commands.

## Run it every day

### In the Claude desktop app's Code tab (recommended)

1. Open your ARC folder in a **local** Code tab session (Worktree off) and say "pull
   in my meetings" once, so ARC knows what to watch and your connectors are signed in.
2. Ask Claude: "Create a local scheduled task named arc-ingest-sources that runs
   /ingest-sources in this folder every weekday at 5:30pm." (Or **Scheduled** > **New
   task**, turn on **Only on this computer**, pick the folder, and enter
   `/ingest-sources` as the instructions.)
3. Open the task, set its permission mode to **Accept edits**, and keep **Worktree**
   off. Your private folder and ARC's record of what it has brought in live only in
   your ARC folder.
4. Click **Run now** once and choose "always allow" for each prompt (`python3` and
   each connector tool), so later runs don't stop to ask.
5. Pair it with the nightly sync task (`guides/desktop-and-cowork.md`), which runs at
   6pm and pushes the new notes.

Local tasks run only while the desktop app is open and the computer is awake. A
missed run is fine: the next one picks up everything since the last successful run.
A connector tool that always asks for approval (a setting on the connector, or one
your organization sets) can stall an unattended run, so check those settings first.

### In Cowork

Cowork can run a scheduled task on your ARC folder with your connectors. In a Cowork
conversation, connect your ARC folder and ask: "Every weekday at 5:30pm, open
`.claude/skills/ingest-sources/SKILL.md` in my ARC folder and follow its Unattended
runs steps. Only read from my connectors." A task that uses a folder runs only while
your computer is awake and Claude Desktop is open. Cowork can't push to GitHub, so
the notes reach your repo at the next Code tab session or nightly sync. The skill
needs to run `python3` in the folder; if Cowork can't, it stops without writing
anything, and the Code tab task is the way to go.

### In Codex

In the ChatGPT desktop app, create a scheduled task on your ARC project that runs the
ingest-sources skill on weekday afternoons. Choose your **local project**, not a
worktree, for the same reason as above.

### Not as a cloud task

Don't schedule this as a cloud task. Cloud tasks start from a fresh copy of your
repo, which has no private folder and no record of what was already brought in.

## Questions

**How does ARC know what's new?** Every item has an ID from its tool. ARC remembers
the IDs it has brought in and a fingerprint of their content, so it skips anything
unchanged, and updates a note when the source changed (an edited doc, or notes your
notetaker finished later). The raw copies carry the same IDs, so a second computer
doesn't bring things in twice.

**The same meeting came in twice.** That happens when two notetakers recorded it
(say Granola and Gemini). ARC keeps both but marks the second as a likely duplicate,
keeps it short, and links the two. Watching only one of them avoids it.

**A tool doesn't show up.** Check it's connected on claude.ai (**Customize >
Connectors**), then run `/mcp` in Claude Code. In a company brain on a Team or
Enterprise plan, an Owner may need to add the connector for the organization first.

**Under the hood.** The skill is `.claude/skills/ingest-sources/SKILL.md` (Codex:
`.codex/skills/ingest-sources/SKILL.md`). The script
`scripts/ingest_sources.py` handles the config, dedupe, file names, privacy tier and
redaction; `python3 scripts/ingest_sources.py status` shows what it knows.
