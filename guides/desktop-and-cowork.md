# ARC in the Claude desktop app: the Code tab and Cowork

The Claude desktop app gives you two ways to work with an ARC folder. They are not
the same, and ARC treats them differently:

- **The Code tab is the full ARC path.** It is Claude Code with a desktop interface.
  A local Code tab session reads the same `CLAUDE.md`, `.claude/settings.json` hooks,
  and `.claude/skills/` as Claude Code in a terminal, so context loads at session
  start, captures save at session end, and git sync runs.
- **Cowork can read and capture, but it can't sync.** Cowork works on a connected
  folder, but ARC's hooks don't run there and it can't push to GitHub. Pair it with a
  nightly sync task in the Code tab.

| | Code tab (local session) | Cowork |
| :- | :- | :- |
| Wiki context at session start | Yes (SessionStart hook) | Through the `arc-brain` skill, which reads the folder |
| Capture at session end | Yes (SessionEnd hook) | The `arc-brain` skill appends to the daily log as you go |
| Git pull and push | Yes (hooks, `/sync`, `/nightly-sync`) | No. Push from the Code tab or a terminal |
| ARC skills (`/sync`, `/promote`, ...) | Yes (`.claude/skills/` in the folder) | Not documented for folder skills; upload `arc-brain` to your account |
| `CLAUDE.md` instructions | Yes | Documented as "Folder instructions" for the legacy Cowork layout only |
| Scheduled tasks | Local tasks run on this computer against this folder | Cowork tasks (they run in the cloud unless a folder is attached) |

Sources are linked at the end. Where the table says "not documented", Claude's docs
don't say either way, so ARC doesn't rely on it.

## The Code tab: full ARC

1. Install the Claude desktop app and open the **Code** tab.
2. Start a **local** session and choose your ARC folder. Leave **Worktree** off: ARC
   needs to work in the folder itself, not in an isolated copy.
3. Trust the folder when asked. Hooks in `.claude/settings.json` run only in a trusted
   folder.
4. If this is the first time on this computer, ask Claude to run `bash setup.sh`
   (macOS/Linux) or `setup.ps1` (Windows), or run it in a terminal.

That's it: the same hooks as the terminal CLI now run here. The session start hook
pulls your latest changes and loads the wiki; the session end hook captures the
conversation and commits and pushes (personal mode) or commits to your `arc/<slug>`
branch (company mode).

**If `git push` fails from the Code tab:** where Claude Code's sandbox is on (the
default on managed macOS and Linux machines), sandboxed commands can't read saved
SSH logins. Switch the remote to HTTPS and let the GitHub CLI handle credentials:
`git remote set-url origin https://github.com/<owner>/<repo>.git` then
`gh auth setup-git`. See `guides/troubleshooting.md`.

## Nightly sync (recommended for desktop users)

A Code tab session only syncs when it ends, and Cowork never syncs. A local scheduled
task closes the gap: once a day it compiles pending daily logs into the wiki and runs
`/sync` without asking questions. It never merges and never force-pushes.

1. In a local Code tab session on your ARC folder, ask Claude:
   "Create a local scheduled task named arc-nightly-sync that runs /nightly-sync in
   this folder every weekday at 6pm."
2. Open the task (**Scheduled** in the sidebar). Set its permission mode to
   **Accept edits** and keep **Worktree** unchecked.
3. Click **Run now** once and choose "always allow" for the git, uv, and gh commands,
   so later runs don't stall on a permission prompt.

Local tasks fire only while the desktop app is open and the computer is awake. If the
computer slept through the scheduled time, Desktop starts one catch-up run when it
wakes. The skill itself is `.claude/skills/nightly-sync/SKILL.md`.

## Cowork: read and capture

Cowork can read, create, and edit files in a folder you connect, while the desktop app
is open. What it doesn't do for ARC:

- It doesn't run the hooks in `.claude/settings.json`, so nothing loads or captures
  automatically (plugin hooks do load in Cowork; ARC doesn't ship as a plugin).
- It can't push. Cowork's network docs say `git push` is blocked in restricted
  network setups and to push from a terminal on your own computer.
- Loading skills from the folder's `.claude/skills/` isn't documented. Cowork loads the
  skills on your Claude account.

So give Cowork the one skill it needs:

1. In the desktop app, select **Customize** in the sidebar, then **Skills** (or
   **Plugins**), then **Add** > **Upload skill**.
2. Upload `guides/cowork/arc-brain/SKILL.md` from your ARC folder. A single `.md` file
   with `name` and `description` frontmatter is accepted.
3. In a Cowork task, connect your ARC folder. Ask about the business, or say
   "remember this", and the skill reads the wiki and appends captures to today's daily
   log (`private/daily/` in a company brain, `daily/` in a personal one).

Your captures reach the wiki and GitHub the next time a Code tab session ends or the
nightly sync task runs.

**On a Team or Enterprise plan:** uploading your own skill needs the organization's
**User-created skills** (or **Members can create plugins**) setting on. An Owner can
instead upload `arc-brain` once for everyone: zip the `arc-brain` folder and add it
under Organization settings > Plugins & skills. See the checklist in `SHARING.md`.

## Pull in meetings and docs on a schedule

Connectors you add in the desktop app (Granola, Google Drive, Fireflies and others)
are available in local Code tab sessions. `/ingest-sources` uses them to bring new
meeting notes and documents into the wiki. To run it every day, create a second local
task the same way as the nightly sync: "Create a local scheduled task named
arc-ingest-sources that runs /ingest-sources in this folder every weekday at 5:30pm."
Set it to **Accept edits** with **Worktree** off, and click **Run now** once to allow
its tools. The 6pm nightly sync then pushes the new notes. Cowork can run the same
skill as a scheduled task on your connected ARC folder. See
`guides/ingest-sources.md` for both.

## Codex and other tools

Nothing here changes Codex: it runs ARC's hooks from `.codex/hooks.json` (context at
start, capture at compaction and session end) and uses `/sync` to push.

## Sources

- Hooks run in the terminal, IDE extensions, the Desktop app, and cloud sessions:
  <https://code.claude.com/docs/en/hooks>
- Desktop and CLI share configuration (hooks, skills, CLAUDE.md); worktrees are off by
  default: <https://code.claude.com/docs/en/desktop>
- Local scheduled tasks (Accept edits, Run now, always allow, catch-up runs):
  <https://code.claude.com/docs/en/desktop-scheduled-tasks>
- Cowork folders, account skills, and instructions:
  <https://claude.com/docs/cowork/overview>
- Cowork network access and `git push`: <https://claude.com/docs/cowork/guide/network-access>
- Cowork scheduled tasks (connectors, folders, Require this computer):
  <https://claude.com/docs/cowork/scheduled-tasks>
- claude.ai connectors in Claude Code sessions:
  <https://code.claude.com/docs/en/mcp#use-mcp-servers-from-claude-ai>
- Uploading a skill: <https://claude.com/docs/skills/how-to>
- Skills in Claude Code, Cowork, and claude.ai: <https://code.claude.com/docs/en/skills>
