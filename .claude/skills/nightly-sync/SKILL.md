---
name: nightly-sync
description: Unattended end-of-day ARC sync, built for a local scheduled task in the Claude desktop app's Code tab. Compiles pending daily logs into the wiki, then commits and pushes by the /sync rules. Never merges, never force-pushes, never asks questions. Use when a scheduled task asks for the nightly ARC sync, or when the person asks to set one up.
---

# /nightly-sync

Closes the ARC loop once a day without anyone watching: pending session logs are
compiled into the wiki, and the day's work is committed and pushed to the founder's
own repo (or their `arc/<slug>` branch and PR in a company brain). It exists mostly
for desktop app users: Cowork can capture into the folder but can't push, and a
Code tab session only syncs when it ends.

## When this runs from a scheduled task

Nobody is there to answer. Never ask a question and never wait for input: anything
that would need a decision is a stop, reported at the end.

1. **Check the folder.** Run `git status`.
   - Not a git repo, a rebase or merge already in progress, or a detached HEAD: stop
     and report it. Don't try to fix it.
   - Run `git remote get-url origin`. No `origin`, or `origin` is the public
     `github.com/kllymx/arc-starter` template: compile (step 2), skip the push, and
     report that the workspace has no private repo yet (run /sync in a session to set
     one up).
2. **Compile pending daily logs.** `uv run python scripts/compile.py`
   It compiles only logs that changed since the last compile, in the right tier for
   the mode (company mode compiles into `private/wiki/`). If it fails (for example no
   model access in this session), note the error and continue to step 3.
3. **Sync.** Follow the `sync` skill with its **Unattended runs** rules:
   - Mode and strategy come from `python3 scripts/config_get.py mode` and `sync`.
   - Company + `pr`: commit on `arc/<slug>`, check the repo is not PUBLIC, push the
     branch as it is (no rebase unattended), and open a PR if none exists. Never merge.
   - Company + `direct`: commit on `main`, rebase onto `origin/main`, check visibility,
     push `main`.
   - Personal: commit, `git pull --rebase --autostash origin <branch>`, check
     visibility, `git push origin <branch>`.
   - Any rebase conflict: `git rebase --abort`, keep the local commit, skip the push.
   - A rejected push: keep the local commit and report it. Never retry with force.
4. **Report** in a few lines: logs compiled, files committed, where it was pushed, the
   PR link if there is one, and anything that stopped the run (with the one command or
   skill the founder should run next, usually `/sync` or `/reconcile`).

## Never

- Merge a pull request, force-push (`--force` or `--force-with-lease`), or delete a branch.
- Push to `upstream` or the template, or push a repo that reports `PUBLIC`.
- Run `/reconcile`, `git reset --hard`, `git clean`, or `git stash pop`.
- Commit anything under `private/` or any `.env` file (both are gitignored; check
  `git status` before committing anyway).
- Edit `context/` files or wiki articles yourself; only `compile.py` writes to the wiki here.

## Setting up the schedule (Claude desktop app, Code tab)

Local scheduled tasks run on this computer against this folder, so they use the
founder's own git and `gh` login. They only fire while the desktop app is open and the
computer is awake; after a missed time, Desktop starts one catch-up run.

1. Open this ARC folder in a **local** Code tab session with **Worktree** off.
2. Ask Claude: "Create a local scheduled task named arc-nightly-sync that runs
   /nightly-sync in this folder every weekday at 6pm."
   (Or use **Scheduled** > **New task**, turn on **Only on this computer**, pick this
   folder, and enter `/nightly-sync` as the instructions.)
3. Open the task, set its permission mode to **Accept edits**, and keep **Worktree**
   unchecked so the run sees the real working tree.
4. Click **Run now** once. Approve the `git`, `uv`, and `gh` commands with "always allow"
   so later runs don't stall on a prompt.

Docs: <https://code.claude.com/docs/en/desktop-scheduled-tasks>
