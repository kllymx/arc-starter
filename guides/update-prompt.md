# Update arc-starter prompt

This is the canonical instruction the agent should follow when asked to
update arc-starter. The on-screen prompt in Session 2 is a one-line
pointer to this file. From Session 3 onwards, `/update-starter` does
the same thing.

---

Update my arc-starter to the latest version from the public template
(`https://github.com/kllymx/arc-starter`). Preserve all of my context work.
Overwrite only framework files.

Below, `<tpl>` is the git remote that points at that template (step 2 finds
or adds it). It is `upstream` in most copies, and `origin` only in a copy that is
still a plain clone of the template. Never fetch framework updates from my own
GitHub repo.

## Rules

**NEVER touch these paths.** They are my work:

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
agents I added under `.claude/skills/` or `.codex/skills/` stay.

**MERGE CAREFULLY (founder agents may have added preferences over time):**

- `AGENTS.md`
- `CLAUDE.md`
- `README.md`
- `SHARING.md` (a company brain keeps its own governance notes here)

**APPEND ONLY:** `.gitignore`. Add the template's rules that are missing
locally; never remove or reorder a local line.

**RETIRED FILES:** files the template once shipped and has since removed, such
as the old `.claude/commands/*.md` files (they are skills now). Delete one only
when it is an unchanged copy of a version the template shipped.

For every MERGE CAREFULLY path, do this instead of a straight checkout:

1. Read the current local file (`cat <path>` or file-read tool).
2. Read the upstream file (`git show <tpl>/main:<path>`).
3. Compare section by section:
   - **Sections present ONLY in local** → founder or founder's agent added
     these. PRESERVE them exactly. Common targets: personal preferences,
     saved workflows, project-specific notes, "## Memory and Learning"
     extensions.
   - **Sections present ONLY upstream** → new framework content, like
     new guidance, new capabilities, new harness notes. ADD them to the
     local file in the same position they sit upstream.
   - **Sections present in both but differ** → the hard case. If the
     difference is minor rewording/clarification from upstream, prefer
     upstream. If the difference looks like founder customization
     (tone changes, added bullets, reordered priorities), STOP and ask
     the founder which to keep.
4. Write the merged result back to disk.
5. Report a short diff-summary to the founder so they can see what you
   preserved and what you updated.

If the file has less than ~5% drift from upstream, a straight checkout is
fine — note this and proceed. Only engage the careful merge if there's
meaningful founder content at stake.

If unsure whether a path is framework or user work, ASK. Don't guess.

## Steps

1. **Keep a backup of local changes (non-destructive).**
   Record a snapshot of uncommitted tracked changes without touching the
   working tree. In bash:
   `ref=$(git stash create) && [ -n "$ref" ] && git stash store -m "arc-update-backup-$(date +%Y%m%d-%H%M%S)" "$ref"`
   Use the equivalent syntax in PowerShell. Nothing leaves the working tree,
   so in-progress edits stay where they are. Report the backup entry from
   `git stash list` (or "nothing to back up"). Skip this step in a
   folder that has no git history yet (the zip case below).

2. **Find the template remote, then fetch without merging.**
   `uv run python scripts/github_status.py --template-remote`
   prints `<tpl>`, adding a fetch-only `upstream` remote the first time.
   If the script doesn't know that flag (an older copy), do it by hand: if no
   remote points at `https://github.com/kllymx/arc-starter`, run
   `git remote add upstream https://github.com/kllymx/arc-starter.git` and
   `git remote set-url --push upstream no-push-arc-starter-template-is-read-only`.
   Then:
   `git fetch <tpl> main`

   If the user downloaded arc-starter as a zip instead of cloning (no
   `.git` directory), do this first:
   - Initialize: `git init`
   - Add the template as a fetch-only `upstream` (not `origin`, which is
     reserved for their own private backup repo):
     `git remote add upstream https://github.com/kllymx/arc-starter.git`
     `git remote set-url --push upstream no-push-arc-starter-template-is-read-only`
   - Fetch: `git fetch upstream main`
   - Do NOT reset their working tree afterwards. Continue from step 3
     with the allowlist checkout. Their local files are preserved
     because `git checkout upstream/main -- <path>` only touches the
     paths you hand it.

   If `git fetch` stalls for more than ~20 seconds (likely auth prompt
   on HTTPS), STOP and tell the user: "your git remote needs credentials.
   Cache them with `git config --global credential.helper osxkeychain`
   (macOS) / `manager` (Windows) / `store` (Linux), then retry."

3. **Read the CHANGELOG diff.**
   Compare local `CHANGELOG.md` at HEAD to `<tpl>/main:CHANGELOG.md`.
   Summarise in plain English. 3-6 bullets max.

4. **Apply framework updates, path by path.**

   For each path in the **OVERWRITE** list, run:
   `git checkout <tpl>/main -- <path>`
   If a path doesn't exist on `<tpl>/main`, skip silently.

   For each path in the **MERGE CAREFULLY** list, follow the merge
   protocol described in the Rules section above: read local + upstream,
   preserve sections present only locally (founder additions), add
   sections present only upstream (new framework content), and STOP +
   ask if the same section differs in a non-trivial way. After writing
   the merged file, report which sections were preserved and which were
   added from upstream so the founder can verify.

   For `.gitignore`, append the missing template rules:
   `uv run python scripts/starter_update.py gitignore --remote <tpl> --apply`

   For retired files, run
   `uv run python scripts/starter_update.py retired --remote <tpl>`.
   Delete the `removable` files (unchanged copies) by adding `--delete`.
   Keep `edited_keep` files and say so. List `leftover_ask` files and ask
   before deleting any.

   Then check the hooks and secrets:
   - Codex marks new or changed hooks for review and skips them until they
     are trusted. If `.codex/hooks.json` changed, tell Codex users to open
     `/hooks` and trust the ARC hooks. Claude Code reloads
     `.claude/settings.json` on its own.
   - If `git ls-files` shows a tracked `.env` or `.env.*` file (other than
     `.env.example`), tell the founder: `git rm --cached <file>` stops tracking
     it and keeps the local copy. Rotate the keys if the repo was ever shared.

5. **Report.**
   - Which update this was, based on the CHANGELOG header you
     summarised in step 3 (e.g. "Session 2 update — here's what landed")
   - What was overwritten (list the files)
   - What was merged (list the files + a short summary of what was
     preserved from the local version)
   - What was appended (`.gitignore`) and which retired files were deleted
   - What was preserved untouched (point at `context/`, `daily/`,
     `wiki/`, `imports/`, `private/`)
   - The backup entry from step 1 and how to inspect it
     (`git stash show -p stash@{N}`)
   - One concrete next move picked from the CHANGELOG you just read —
     not a generic example. If the CHANGELOG added a new slash command,
     name it and suggest something the founder could try with it right
     now, using a real entity from their context layer when possible.

6. **Do not commit.** Leave the working tree for me to review. In a
   company brain, do this on your own `arc/<slug>` branch and share it with
   /sync as a normal PR so teammates get it from `main`.

## Guardrails

- **Pre-flight check for dirty framework files.** Run `git status` and
  split any dirty framework files into two groups based on the
  allowlist:

  - Dirty files in **OVERWRITE** paths are unexpected (these aren't
    files founders usually edit). For these, STOP, list them, and ask:
    keep (abort update), overwrite (proceed and replace from upstream),
    or move-to-backup (copy to `*.backup-<timestamp>` before
    overwriting). Show a short diff summary when you ask so the
    founder can decide.

  - Dirty files in **MERGE CAREFULLY** paths are *expected* — these are
    the files founders and their agents naturally customize. Do NOT
    stop for these. Continue to step 1, and handle them via the merge
    protocol at step 4.

  - Dirty files outside the allowlist (e.g. `context/`, `daily/`,
    `wiki/`, `imports/`, `private/`, `.obsidian/`) are user-owned. Leave them
    alone and don't mention them in the pre-flight report.

- If fetch fails (network, auth, missing remote), STOP and report
  exactly what went wrong. Do not attempt offline guesses.
- If the CHANGELOG diff is empty and no retired files are found, exit
  early: "already on latest."
- NEVER run `git reset --hard`, `git clean`, `git stash push`,
  `git stash pop`, or `git push`. Not part of this job.
- NEVER touch paths outside the framework allowlist.
