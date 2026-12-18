# Troubleshooting

If ARC is not behaving the way you expect, use this guide to get unstuck quickly.

---

## Slash Commands Don't Work

That is normal in some environments.

- In Claude Code (terminal, IDE, or the desktop app's Code tab), slash commands like
  `/setup` work as shortcuts. ARC's workflows are skills in `.claude/skills/`.
- In Codex, Cowork, or other environments, they may not.
- You do not need slash commands to use ARC.

Instead, just say things naturally:
- "Let's set up"
- "Get me a quick win"
- "Brainstorm what I should automate"
- "Audit my tasks"
- "Explore this idea"
- "Ingest this document"

---

## ARC Doesn't Seem To Know My Business Yet

Check the wiki. If `wiki/index.md` still says "No articles yet", setup has not been completed.

- Start by saying "let's set up" or "help me get started".
- If setup was interrupted, ARC should use `context/setup-status.md` to resume instead of starting over.

If the wiki has articles but ARC gives generic answers, ask:

> "Check the wiki index and tell me what you know about my business."

That verifies the agent is actually reading the wiki.

---

## Automated Knowledge Capture Isn't Working

Start by saying **"check ARC"** (`/doctor`, or `uv run python scripts/doctor.py`). It
reports whether the hooks are installed and trusted, when capture and compile last
worked, whether the capture model answers, and what to fix. ARC also adds a short
"ARC health" note at session start when capture or compile has failed recently.

ARC should install automated capture during first setup. If it didn't work:

1. **Check if `.venv` exists** in the project root. If not, dependencies weren't installed.
2. **Run `./setup.sh`** from the terminal. This installs everything needed.
3. **If `./setup.sh` fails**, it will tell you what went wrong — usually a missing tool like `curl`.
4. **Run `uv run python scripts/smoke_test.py`** to verify bootstrap, hook startup behavior, and the basic lint path.

You can test if hooks are working by starting a new session — you should see your wiki context loaded automatically.

If automated capture can't be installed on your machine, the wiki still works through commands like `/reflect` and `/ingest` — but you'll need to use them manually.

If you're running ARC scripts manually for debugging and need to force the backend, set `ARC_ENVIRONMENT=Codex` or `ARC_ENVIRONMENT="Claude Code"` for that command.

Session capture uses the `sonnet` model alias (the newest Sonnet) on Claude and `gpt-6-luna` on Codex. Older copies pinned `claude-sonnet-4-20250514`, which retired on June 15, 2026, so capture silently stopped; `/update-starter` fixes it. To choose a different model, set `ARC_CLAUDE_MODEL` or `ARC_OPENAI_MODEL`.

Codex skips new or changed hooks until you trust them. If capture stopped on Codex after an update, open `/hooks` in Codex and trust the ARC hooks.

On Codex, the OpenAI capture path needs `OPENAI_API_KEY` set in the environment Codex starts from. Without it, capture falls back to the Claude Agent SDK, which needs a Claude login on the same computer.

Capture reads only what you and the agent said. If an older daily log repeats your global instructions, tool settings, or MCP server names, that came from a bug fixed on 2026-12-18 (recent Claude Code and Codex versions write injected instructions into the session transcript). Delete those lines.

---

## Sync Isn't Happening (or It Says "origin Is the Template")

ARC's hooks never pull from or push to the public arc-starter template. If your copy is still a plain clone of it, `origin` points at the template, so ARC only commits locally and logs "origin is the public arc-starter template" in `.claude/last-sync.log`.

Fix: say "sync" (or `/sync`). ARC moves the template to a fetch-only `upstream` remote (`uv run python scripts/github_status.py --free-origin`) and creates your own private GitHub repo as `origin`.

Other reasons a push is skipped, all logged in `.claude/last-sync.log`:
- GitHub reports the repo as public (personal mode never auto-pushes a public repo).
- Company mode on `main` with the `pr` strategy: commits stay local until `/sync`.
- A pull at session start conflicted: ARC aborts the rebase and leaves your branch as it was. Run `/sync` to reconcile.
- The hook had no saved credentials (hooks can't answer a login prompt). Run `gh auth login` and `gh auth setup-git` once.

---

## A `.env` File Showed Up in Git

Older versions of ARC didn't gitignore `.env`, and the session-end hook commits with `git add -A`. Current versions ignore `.env` and `.env.*`, and the hook unstages them. If one is already tracked, run `git rm --cached .env` (this keeps your local file), commit, and rotate the keys if the repo was ever shared or public.

---

## I'm Using Codex

Codex should read `AGENTS.md`.

- Open the `arc-starter` folder in your editor
- Start a conversation naturally
- Do not assume ARC-specific slash commands are available

If ARC seems generic, point it back to the workspace:

> "Use the instructions in AGENTS.md and the wiki in wiki/index.md."

---

## I'm Using the Claude Desktop App

Which part of the app matters. Full steps are in `guides/desktop-and-cowork.md`.

**The Code tab** is Claude Code, so ARC works fully there: hooks, skills, capture, and sync.
- Start a **local** session in your ARC folder and leave **Worktree** off.
- Trust the folder when the app asks. Hooks don't run in an untrusted folder.
- If the wiki context doesn't load, check that the session's folder is the ARC folder itself (the one with `CLAUDE.md`), not a parent folder.
- **`git push` fails from the Code tab:** where Claude Code's sandbox is on (the default on managed macOS and Linux), sandboxed commands can't read saved SSH logins. Switch to HTTPS and let the GitHub CLI handle credentials: `git remote set-url origin https://github.com/<owner>/<repo>.git`, then `gh auth setup-git`.

**Cowork** doesn't run ARC's hooks and can't push to GitHub.
- Upload `guides/cowork/arc-brain/SKILL.md` as a skill (Customize > Skills > Add > Upload skill) so Cowork knows how to read the wiki and where to capture.
- If you can't upload, your organization may have user-created skills turned off. Ask an Owner (see the checklist in `SHARING.md`).
- Captures reach the wiki and GitHub when a Code tab session ends or the nightly sync task runs (`/nightly-sync`).

**The nightly sync task stalls or doesn't run:** local scheduled tasks only run while the app is open and the computer is awake. Open the task's latest run to answer any permission prompt, set the task to **Accept edits**, and click **Run now** once to "always allow" the git and uv commands.

**Plain chat** (no Code tab or Cowork) has no access to your folder. Use the Code tab instead.

---

## Setup Was Interrupted

That is fine. ARC should resume rather than restart.

Ask:

> "Check setup-status and resume setup from where we left off."

If needed, you can also ask:

> "What parts of setup are already complete and what is still missing?"

---

## I Want Less Technical Explanations

Tell ARC directly. It should remember.

Try:
- "Keep this non-technical."
- "Explain it simply."
- "I want the practical version, not the technical version."

ARC stores that in `context/workspace.md` and `context/memory.md`.

---

## I Want ARC To Feel More Useful

Don't ask it broad questions first. Ask for a concrete outcome.

Good prompts:
- "Get me a quick win."
- "Draft the email I need to send about X."
- "Summarize what matters about this competitor."
- "Help me think through this decision."
- "Turn this recurring task into a repeatable workflow."

ARC gets more impressive when it is asked to produce something specific, not just discuss possibilities.

---

## I Want to Add More Knowledge

Drop documents into the `imports/` folder and tell ARC to ingest them:

> "Ingest the new documents in imports"

This reads each document, creates wiki articles, updates cross-references, and grows the knowledge base. Meeting notes, articles, competitor research, pitch decks — anything relevant.

---

## I Installed A Later Session Pack But Nothing Changed

If you extend ARC in a later session, the new files should land in `extensions/active/` plus any new commands or guides.

Check:
- that the pack was added into this workspace, not a separate folder
- that `extensions/active/` contains the new overlay files
- that you started a fresh conversation after installation

If needed, tell ARC:

> "Re-read CLAUDE.md or AGENTS.md and any files in extensions/active/ before continuing."
