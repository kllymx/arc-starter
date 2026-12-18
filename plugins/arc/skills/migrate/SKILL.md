---
name: migrate
description: Move an older ARC folder (one with its own hooks/, scripts/, and .claude/skills/ framework files) onto the ARC plugin, safely and reversibly. Use when the ARC session context says the brain still has its own ARC hooks, or the person asks to migrate, upgrade to the plugin, or stop running /update-starter.
disable-model-invocation: true
---

# /arc:migrate

Strip ARC's framework files out of the brain folder so the plugin runs it, without
losing anything the founder wrote. Every step is on a separate branch with a backup
tag, and `rollback` undoes it.

Run the commands from the brain folder. The script is
`${CLAUDE_PLUGIN_ROOT}/scripts/migrate.py` (stdlib only; `python` on Windows).

## 1. Preview

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/migrate.py" plan
```

Nothing changes. Summarise the plan for the founder in plain words:

- how many unchanged framework files go (the plugin has them now),
- which framework files they edited (these move to `arc-legacy/`, nothing is deleted),
- their own skills and files that stay where they are,
- which of their own files call ARC's old scripts and will need a look afterwards,
- that `CLAUDE.md` and `AGENTS.md` become short brain files, with every section they
  added carried over under "Local preferences".

Ask before continuing.

## 2. Make sure everything is saved

The working tree must be clean. If `git status` shows changes, run `/arc:sync` (or
commit them) first. In company mode, check that nobody else is migrating the same
shared brain right now: one person migrates, everyone else pulls.

## 3. Apply

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/migrate.py" apply
```

It tags the current commit (`arc-pre-plugin-<time>`), switches to the branch
`arc/migrate-to-plugin`, removes or preserves framework files, rewrites
`.claude/settings.json` (ARC hooks out, the plugin and its marketplace in, every
other setting kept), writes `.arc/brain.json`, commits once, and installs the
plugin for this folder (`claude plugin install arc --scope project`).

## 4. Check, then merge

- Start a new session in the folder. The ARC context should load with a
  "Brain folder" line, which means the plugin's hooks are running.
- Personal mode: `git switch <their branch> && git merge --ff-only arc/migrate-to-plugin`,
  then `/arc:sync`.
- Company mode: push the branch and open a PR. Teammates pull after it merges and
  install the plugin when Claude Code asks (the brain's settings name it).
- Codex users: trust the plugin's hooks once in `/hooks`.

## Undo

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/migrate.py" rollback
```

Before the merge it switches back and deletes the branch (their main branch was
never touched). After the merge it reverts the migration commit with a new commit.
The backup tag stays until they delete it.
