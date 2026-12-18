---
name: update-starter
description: Pull the latest framework updates from the arc-starter template while preserving all of the user's context work. Trigger when the user asks to update arc-starter, pull the latest, upgrade the starter kit, or uses "/update-starter".
metadata:
  short-description: Safe update of framework files, preserving user context
---

# update-starter

Update this ARC workspace to the latest framework version from the public
arc-starter template. Preserve all user-authored context. Overwrite only
framework files.

## The contract

**NEVER touch these paths under any circumstance.** These are my work:

- `context/**`
- `daily/**`
- `wiki/**`
- `imports/**`
- `private/**`
- Any file not in the framework allowlist below.

**OVERWRITE these (safe, no founder customization expected):**

- `.claude/agents/**`
- `.claude/settings.json`
- `.claude/skills/**`
- `.codex/agents/**`
- `.codex/skills/**`
- `.codex/hooks.json`
- `extensions/active/**`
- `scripts/**`
- `hooks/**`
- `guides/**`
- `arc_starter/**`
- `setup.sh`
- `setup.ps1`
- `.gitattributes`
- `pyproject.toml`
- `uv.lock`
- `CHANGELOG.md`

Checking out a folder only writes the files the template has, so skills or
agents the founder added under `.claude/skills/` or `.codex/skills/` stay.

**MERGE CAREFULLY (founder agents may have added preferences):**

- `AGENTS.md`
- `CLAUDE.md`
- `README.md`
- `SHARING.md`

**APPEND ONLY:**

- `.gitignore`: add the template's rules that are missing locally. Never
  remove or reorder a local line.

**RETIRED FILES:** files the template once shipped and has since removed (for
example the old `.claude/commands/*.md` files, which are skills now). Delete one
only when it is an unchanged copy of a version the template shipped (step 5).

For MERGE CAREFULLY paths: read local + `git show <tpl>/main:<path>`,
preserve any sections present only locally (founder additions), add any
sections present only upstream (new framework content), and STOP + ask
if the same section differs in ways that look like founder customization
vs minor upstream rewording. Full protocol is in
`guides/update-prompt.md` on `<tpl>/main`.

If unsure whether a path is framework or user, ASK. Don't guess.

## Steps

1. **Find the template remote.**
   `uv run python scripts/github_status.py --template-remote`
   It prints the name of the remote that points at the public template
   (call it `<tpl>` below). Usually that is `upstream`, which it adds as a
   fetch-only remote the first time. It prints `origin` when this copy is still
   a plain clone of the template. Never fetch framework updates from any other
   remote: in a copy with its own GitHub backup or a company repo, `origin` is
   the founder's own repo, not the template.

   If the script does not know `--template-remote` (an older copy), set it up by
   hand: if no remote points at `https://github.com/kllymx/arc-starter`, run
   `git remote add upstream https://github.com/kllymx/arc-starter.git` and
   `git remote set-url --push upstream no-push-arc-starter-template-is-read-only`.

2. **Keep a backup of local changes (non-destructive).**
   Record a snapshot of uncommitted tracked changes without touching the
   working tree:
   `ref=$(git stash create) && [ -n "$ref" ] && git stash store -m "arc-update-backup-$(date +%Y%m%d-%H%M%S)" "$ref"`
   Use the equivalent syntax in PowerShell. Nothing is removed from the
   working tree, so in-progress wiki or context edits stay where they are.
   Report the backup entry from `git stash list` (or "nothing to back up").

3. **Fetch without merging.**
   `git fetch <tpl> main`

4. **Read the CHANGELOG diff.**
   Compare my `CHANGELOG.md` at HEAD to `<tpl>/main:CHANGELOG.md`.
   Summarise in plain English what's new. 3-6 bullets max.

5. **Apply framework updates, path by path.**

   For each path in the **OVERWRITE** list, run:
   `git checkout <tpl>/main -- <path>`
   If the path doesn't exist on `<tpl>/main`, skip silently.

   For each path in the **MERGE CAREFULLY** list:
   - Read the local file and `git show <tpl>/main:<path>`
   - If the files are identical, skip silently. If the path doesn't exist
     locally, check it out from `<tpl>/main`.
   - If only upstream changed (no founder edits since clone), run
     `git checkout <tpl>/main -- <path>`, same as overwrite.
   - If the local file has founder additions (new sections,
     preference notes, extra bullets), MERGE:
     · Preserve every section present only locally.
     · Add every section present only upstream.
     · If a section exists in both but differs meaningfully, STOP and
       ask the founder which version to keep.
     · Write the merged result back.
   - In a company brain, `SHARING.md` usually carries the team's own
     governance notes from /upgrade-to-company. Keep them.
   - After merging, report what you preserved and what you added from
     upstream so the founder can verify.

   For `.gitignore`:
   `uv run python scripts/starter_update.py gitignore --remote <tpl> --apply`
   It appends the missing template rules (for example the `.env` secrets
   rules) under a dated comment and never removes a line.

   For retired files:
   `uv run python scripts/starter_update.py retired --remote <tpl>`
   - `removable`: unchanged copies of framework files the template removed.
     Delete them with the same command plus `--delete`.
   - `edited_keep`: retired framework files the founder edited. Keep them and
     say so. A skill with the same name now takes precedence over a command.
   - `leftover_ask`: unchanged template leftovers outside the framework paths.
     List them and ask before deleting any.

6. **Check the hooks and secrets.**
   - If `.claude/settings.json` or `.codex/hooks.json` changed: Claude Code reloads
     project settings on its own. Codex marks new or changed hooks for review
     and skips them until they are trusted, so tell Codex users to open
     `/hooks` and trust the updated ARC hooks.
   - Run `git ls-files` and look for a tracked `.env` or `.env.*` file (other
     than `.env.example`). If one is tracked, tell the founder: older ARC versions
     could commit it. `git rm --cached <file>` stops tracking it and keeps the
     local file. If the repo was ever shared or public, rotate those keys.
   - If `origin` is still the public template, say so: ARC is not backing up
     this workspace. Offer /sync, which walks through creating a private repo.

7. **Report.**
   Tell me:
   - What was updated (list the files that changed)
   - What was merged, appended, or deleted as retired
   - What was preserved (point at my context/, daily/, wiki/, imports/, private/)
   - The backup entry from step 2 and how to inspect it
     (`git stash show -p stash@{N}`)
   - One suggested next move to try a new skill

8. **Do not commit.** Leave the working tree for me to review. In a company
   brain, run this on your own `arc/<slug>` branch and share it with /sync as a
   normal PR, so teammates get the update from `main`. One person updates;
   everyone else picks it up from `main`.

## Guardrails

- **Pre-flight check.** Run `git status`. Dirty framework files split
  into two groups:
  - Dirty files in **OVERWRITE** paths are unexpected. STOP, list them,
    and ask: keep (abort), overwrite, or move-to-backup.
  - Dirty files in **MERGE CAREFULLY** paths (`AGENTS.md`, `CLAUDE.md`,
    `README.md`, `SHARING.md`) are expected: founders and their agents extend
    these. Do NOT stop. Continue; the merge protocol at step 5 handles them.
  - Dirty files outside the allowlist (`context/`, `daily/`, `wiki/`,
    `imports/`, `private/`, `.obsidian/`) are user-owned. Leave alone.
- If fetch fails (no network, no remote, auth issue), STOP and tell me
  exactly what went wrong. Do not attempt offline guesses.
- If the CHANGELOG diff is empty and the retired-files check finds nothing,
  exit early: "already on latest."
- NEVER run `git reset --hard`, `git clean`, `git stash push`, `git stash pop`, or
  `git push`.
- NEVER touch paths outside the framework allowlist.
