---
name: sync
description: Manually pull, commit, and push ARC changes to the founder's own GitHub repo. The primary git-sync path for Codex users (Codex's SessionEnd hook is too short for a push). Trigger when the user asks to push their changes, sync to GitHub, save to GitHub, or uses "/sync".
metadata:
  short-description: Manual git sync (pull, commit, push) to the founder's own remote
---

# sync

Push the founder's ARC changes to their own git remote. This is the manual
version of what the auto-pull and auto-push hooks do at session boundaries,
and the step the nightly-sync scheduled task runs.

## Mode check (do this first)

Run `python3 scripts/config_get.py mode` (use `python` on Windows). It reads
`- Mode:` from `context/sharing.md` (the shared setting), honors the `ARC_MODE`
override, and prints `personal` or `company`.

- **`personal`** (default) → follow the personal-mode phases below.
- **`company`** → follow **Company mode** immediately below instead. The shared
  brain is multiplayer, so you never push straight to `main`.

## Remotes: only ever push to origin

- Get the repo once: `<owner>/<repo>` from `git remote get-url origin`. Pass it with
  `-R <owner>/<repo>` to every `gh` call. A copy that tracks the template also has an
  `upstream` remote, and `gh` would otherwise default to it.
- Push only to `origin`, naming the branch (`git push origin <branch>`). Never push
  to `upstream` or to any remote that points at `github.com/kllymx/arc-starter`; ARC
  disables pushes to it.
- Never `git push --force`, never merge a PR, never delete a branch you didn't create.
  The one exception: after rebasing your own `arc/<slug>` branch (PR strategy),
  push it with `--force-with-lease`. Only you push that branch, and the lease
  refuses if the remote moved. Never force-push `main`.

## Unattended runs (scheduled tasks)

When this runs from a scheduled task (for example the `nightly-sync` skill) nobody is
there to answer questions:

- Never ask; never wait for input. Anything that would need a decision is a stop.
- PR strategy: skip step 3 (integrating `main`). Commit and push your branch as it is;
  the PR shows whether it needs an update, and the next live /sync integrates it. This
  keeps unattended runs to plain fast-forward pushes.
- Direct strategy and personal mode: on a rebase conflict, run `git rebase --abort`,
  leave the work committed on the local branch, and report "conflict: run /sync in a
  session to reconcile". Don't run `/reconcile` unattended.
- On a failed or refused push (auth, network, PUBLIC remote, template remote), keep the
  local commit and report the reason.
- Opening a PR is fine (it's reviewable); merging is never part of an unattended run.

## Company mode (shared brain)

First run `python3 scripts/config_get.py sync`:

- **`pr`** (default) → follow **PR strategy** below.
- **`direct`** (small trusted teams) → follow **Direct strategy** at the end.

**Before pushing (either strategy), check for oversized files.** GitHub rejects any
single file over 100 MB, which would break the push for everyone. Run
`find imports daily wiki -type f -size +50M 2>/dev/null`. If anything shows up, warn the
founder: keep large decks/videos out of the repo (link to Drive instead) or set up Git
LFS. Don't push a >100 MB file.

### PR strategy (default)

Goal: get this person's captures onto their own branch and into an open PR
against `main`, integrating teammates' work safely along the way.

1. **Be on a personal branch.** Get the exact name with
   `uv run python -c "from scripts.config import get_user_branch; print(get_user_branch())"`
   (it's `arc/<slug>`). If currently on `main`/`master`:
   - Create/switch to the personal branch carrying any local commits:
     `git switch -c arc/<slug>` (or `git switch arc/<slug>` if it exists, then
     cherry-pick/rebase the stray commits over).
   - Reset local `main` back to the remote: `git fetch origin && git branch -f main origin/main`.
2. **Commit** pending changes: `git add -A && git commit -m "arc: $(date -u +%Y-%m-%d-%H%M)"`
   (or a description the founder gives). Private content (including `private/daily/`)
   and `.env` files are gitignored, so they won't be staged. Check `git status` anyway
   and never commit a `.env` file.
3. **Integrate `main`.** `git fetch origin main` then `git rebase origin/main`.
   - **Conflicts?** Run `/reconcile` (it unions additive wiki knowledge and flags
     real contradictions), then `git rebase --continue`. Repeat until clean.
     (Unattended: abort and report instead, see above.)
4. **Push the branch.** Confirm the remote is private first:
   `gh repo view <owner>/<repo> --json visibility -q .visibility`; **abort and warn if
   PUBLIC**. Then `git push -u --force-with-lease origin arc/<slug>`. The rebase in
   step 3 rewrote commits that may already be on the remote, so a plain push would be
   rejected; the lease only replaces your own branch, and only if nobody else pushed
   to it. (Unattended runs skip step 3, so their push is a plain `git push -u origin arc/<slug>`.)
5. **Open or update the PR.**
   - If a PR for this branch exists (`gh pr view arc/<slug> -R <owner>/<repo>`), the
     push already updated it. Report the PR number/URL.
   - If not, open one (offer first in a live session):
     `gh pr create -R <owner>/<repo> --base main --head arc/<slug> --fill`.
     (If `gh` is missing or unauthenticated, give the compare URL to open manually.)
6. **End-of-day / merge.** If it's late in the day or the founder is wrapping up,
   remind them they can merge their PR so teammates get their latest. Only merge on
   explicit confirmation in a live session; never auto-merge. When they do merge, clean
   up the branch: `gh pr merge <pr> -R <owner>/<repo> --squash --delete-branch` so
   `arc/<slug>` branches don't pile up.

Report: branch, commits synced, conflicts reconciled (if any), and the PR link.
Then stop. The personal-mode phases below do NOT apply in company mode.

### Direct strategy (small trusted teams, no PRs)

Everyone works on `main` and shares by pushing it directly. Faster for two trusted
founders; no branches or PRs. `/reconcile` still protects against clobbering.

1. **Commit** pending changes on `main`:
   `git add -A && git commit -m "arc: $(date -u +%Y-%m-%d-%H%M)"`.
2. **Integrate then push.** `git fetch origin main` then `git rebase origin/main`.
   - **Conflicts?** Run `/reconcile`, then `git rebase --continue`. Repeat until clean.
     (Unattended: abort and report instead.)
3. **Push `main`.** Confirm private first
   (`gh repo view <owner>/<repo> --json visibility -q .visibility`; abort if PUBLIC),
   then `git push origin main`. If rejected because `main` moved again, repeat from
   step 2.

Report what was synced and any conflicts reconciled. Never `git push --force`.

## When to use

- Founder wants to push captures right now without ending the session
- They're on Codex, where ARC captures at session end but doesn't auto-push
- They use Cowork in the Claude desktop app, which can't push; run this from the Code
  tab or let the nightly-sync task do it
- They've made changes to context, wiki, or skills and want them safe in GitHub
- Before switching machines, they want the latest pushed

## Pre-sync check

Run `git status` and `git remote -v`. If any of these is true, **stop
and tell the founder before running anything** (unattended: stop and report):

- **Not a git repo** → tell them ARC works locally, but if they want sync,
  walk through `git init` + `gh repo create <name> --private --source=. --remote=origin --push`
  (require `gh` CLI installed and `gh auth status` clean first)
- **No `origin` remote** → ask if they want a private GitHub repo created
  (`gh repo create <name> --private --source=. --remote=origin --push`), then
  `gh repo set-default <owner>/<name>`
- **`origin` points to the public `kllymx/arc-starter` template** → they can't (and
  shouldn't) push there, and ARC's hooks skip it. Offer to set up their own private
  repo: `uv run python scripts/github_status.py --free-origin` (keeps the template as
  a fetch-only `upstream` for `/update-starter`), then
  `gh repo create <name> --private --source=. --remote=origin --push` and
  `gh repo set-default <owner>/<name>`.
- **Working tree has unrelated changes** in framework files (e.g.,
  experimental edits to `.claude/skills/` or `scripts/`) → list them and ask before
  committing

If everything looks normal (wiki, daily, context updates), proceed.

## Phase 1: Pull first

Always integrate the remote before pushing to avoid conflicts:

```bash
git pull --rebase --autostash origin <current-branch>
```

If pull fails (auth, network), report the error and stop. On a conflict, run
`git rebase --abort` so the branch is back where it was, then report. Don't push on
top of a failed pull.

## Phase 2: Stage changes

```bash
git add -A
```

The `.gitignore` is the founder's safety net (it keeps `.env` and `private/` out). If
you're worried about something, run `git status` first and show them what would be
staged.

## Phase 3: Commit

```bash
git commit -m "arc: $(date -u +%Y-%m-%d-%H%M)"
```

If the founder describes what they did, use that as the message
instead. Keep under 60 characters.

## Phase 4: Push

Check the visibility first (`gh repo view <owner>/<repo> --json visibility -q .visibility`).
If it says `PUBLIC`, don't push unless the founder explicitly confirms in a live session.

```bash
git push origin <current-branch>
```

If push fails on auth: walk through `gh auth login` and `gh auth setup-git`, or check
the remote. In the Claude desktop app with the sandbox on, saved SSH logins may not be
readable; an HTTPS remote with `gh auth setup-git` works there.

## Report

Tell the founder:
- What was committed (line count or short file list)
- That it's safely pushed (or what to do if push failed)
- Whether the remote is private (quote the visibility check back)

## Skip if nothing changed

If `git status` shows no changes and nothing is ahead of the remote, say *"nothing to
sync, your ARC is up to date"* and exit. Don't make empty commits.

## Notes

- Claude Code (terminal, IDE, and the desktop app's Code tab) auto-pushes from the
  `SessionEnd` hook, so most Claude users rarely need `/sync`. It's still useful
  mid-session.
- Codex now has a `SessionEnd` hook too, and ARC uses it for capture, but Codex limits
  it to 3 seconds: too short for a push. Codex users run `/sync`.
- **Never push to a public remote** unless the founder explicitly confirms. Check
  visibility with an explicit `-R <owner>/<repo>` and warn if `PUBLIC`.
