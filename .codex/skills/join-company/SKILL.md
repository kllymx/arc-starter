---
name: join-company
description: Join an existing ARC company brain. For a teammate who has cloned the shared company repo and wants to get set up without re-running the business interview. Trigger on "join the company brain", "join an existing company", "I was added to the team brain", or "/join-company".
metadata:
  short-description: Onboard a teammate onto an existing shared brain
---

# join-company

Set this person up on an **existing** company brain they've just cloned. The wiki is
already built; this flow configures *them* (their environment, their private tier,
their personal branch, their desktop app setup) and gets them syncing. It does NOT
re-interview the business.

## First: clone the right thing

A teammate does **not** clone `arc-starter`. They clone the **company brain repo** from
the org (it already contains the full framework plus the team's wiki). The founder sends
them: "run `gh auth login` as yourself, `git clone <org>/<repo>`, open it in your agent,
and say *join the company brain*."

## When to use

- The user says "join the company brain", "join an existing company", "I was added to
  the team brain", "/join-company".
- Or you detect at session start that this is a cloned company brain and the person
  isn't set up yet (Mode is `company`, the wiki is populated, but they're on `main` with
  no personal `arc/<slug>` branch).

## Step 1: Confirm this really is a company brain

- `context/sharing.md` says `- Mode: company`. Check with
  `python3 scripts/config_get.py mode` (stdlib only, so it works before setup; use
  `python` on Windows). It must print `company`.
- The wiki is populated (not the starter placeholder).
- `git remote get-url origin` is the team's private repo, **not** the public
  `github.com/kllymx/arc-starter` template.

If instead this looks like a fresh arc-starter (placeholder wiki, Mode `personal`, or
origin is the template), STOP and say: "This looks like a fresh ARC workspace, not a
company brain. Run `/setup` to start your own." Don't run the join flow.

## Step 2: Confirm their GitHub identity

```bash
uv run python scripts/github_status.py
```

They must be authenticated as **themselves** (not the founder). If not authenticated,
walk them through `gh auth login`. They already have access since they cloned the repo.

Then point `gh` at the company repo, so later PRs and checks never go to the template:

```bash
gh repo set-default <owner>/<repo>      # the owner/repo from the origin URL
gh repo view <owner>/<repo> --json visibility -q .visibility   # PRIVATE or INTERNAL
```

If it says `PUBLIC`, stop and tell them to ask the founder before anything is pushed.

## Step 3: Install capture + their private tier

Run `setup.sh` (macOS/Linux/Git Bash) or `setup.ps1` (Windows). This installs the
capture tooling and creates their own local, gitignored `private/` tier (including
`private/daily/`, where their session logs go) via `scripts/scaffold_private.py`. If
`.venv` already exists, just run `uv run python scripts/scaffold_private.py`.

**Heads up about hooks:** the repo ships with hooks wired in `.claude/settings.json` /
`.codex/hooks.json`. Claude Code (terminal, IDE, or the desktop app's Code tab) asks
them to **trust the folder** the first time they open it; Codex asks them to review and
trust the hooks in `/hooks`. Tell them to approve it. That is what enables auto-capture
and the session-start sync reminder. Until then, those won't fire.

## Step 4: Configure their environment

Ask the two setup questions and write THEIR answers into `context/workspace.md` (a
per-person file):

> "What are you using ARC in: Claude Code in a terminal or IDE, the Claude desktop app
> (the Code tab or Cowork), Codex, or Cursor? And how technical should I be:
> non-technical, somewhat technical, technical?"

Don't touch `context/sharing.md`: Mode and Sync are shared settings that already came
with the clone.

**If they use the Claude desktop app**, explain the two ways in and set up the one they
want (details in `guides/desktop-and-cowork.md`):

- **Code tab (full ARC).** Open this cloned folder as a local session with **Worktree**
  off. Hooks, skills, and CLAUDE.md work exactly as in the terminal: context loads at
  start, captures save at the end, git sync runs. Offer to schedule the nightly sync:
  in a Code tab session, ask Claude to "create a local scheduled task that runs the
  nightly-sync skill every weekday at 6pm". Then open the task, set the permission mode
  to **Accept edits**, click **Run now** once, and choose "always allow" for the git
  commands it asks about.
- **Cowork (read and capture).** Cowork can work from the connected folder, but it
  doesn't run ARC's hooks and it can't push to GitHub. Upload
  `guides/cowork/arc-brain/SKILL.md` as a personal skill (Customize > Skills > Add >
  Upload skill) so Cowork knows how to read the wiki and where captures go. Pair it
  with the Code tab nightly sync so captures reach the team.

Point them at the "Team and Enterprise plan checklist" in `SHARING.md` if the company
uses a Claude Team or Enterprise plan (connectors sign-in, feedback settings).

## Step 5: Put them on their own branch

```bash
git fetch origin main
# Get the exact branch name (handles GitHub noreply emails correctly):
uv run python -c "from scripts.config import get_user_branch; print(get_user_branch())"
git switch -c arc/<slug>
```

If the branch already exists remotely (they've joined before from another machine):
`git switch arc/<slug>` then `git rebase origin/main`.

If the team uses `Sync: direct` (check `python3 scripts/config_get.py sync`), skip the
branch: everyone works on `main`.

## Step 6: Orient them

They're in. **Give them an immediate first win:** ask what they work on, then run
`uv run python scripts/wiki_query.py "<their area>"` and show them what the brain already
knows about it (their team, the relevant product, recent decisions). This makes the value
land in the first minute instead of asking them to imagine it.

Then briefly explain the team workflow:

- The wiki is already here: ask it anything about the business; retrieval works now.
- New captures and their session logs land in their local `private/` tier by default;
  `/promote` shares one.
- `/sync` pushes their work and opens/updates a PR into `main` (or pushes `main` directly
  if the team uses `Sync: direct`); ARC reminds them at session start when there's
  unsynced work.
- `private/` is theirs and never leaves their machine. Keep secrets in `.env` (gitignored).

Do a first `/sync` so their branch/commits land on the remote and they see the loop work.
