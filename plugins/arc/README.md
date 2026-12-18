# ARC plugin (prototype)

ARC's framework (hooks, skills, and scripts) packaged as a Claude Code plugin, so a
brain folder holds only the brain. This is a prototype for review. The full design,
rollout plan, and open questions are in the plan document that accompanies the PR.

## Install

In a brain folder (see `examples/sample-brain/` for the layout):

```bash
claude plugin install arc --marketplace kllymx/arc-starter --scope project
```

`--scope project` records the plugin in the brain's `.claude/settings.json`, so it is
on in that folder (and for teammates who clone it) and nowhere else. Codex reads the
same marketplace: `codex plugin marketplace add kllymx/arc-starter`, then
`codex plugin add arc@arc-starter`, then trust the hooks once in `/hooks`.

## What it does

| Event | What runs | Time budget |
| :- | :- | :- |
| SessionStart (startup, resume) | Pull the brain, then inject overview, memory, wiki index, recent logs | 45 s hook timeout |
| SessionStart (clear, compact) | Inject the same context, no pull | 15 s |
| PreCompact, SessionEnd | Spool the hook payload and start a detached worker | Under 0.3 s (Claude Code gives plugin SessionEnd hooks 1.5 s in total, Codex 3 s) |
| Worker (detached) | Capture the conversation into the daily log, then commit and push with the existing guards | No hook limit |

Outside a brain folder every hook prints nothing and exits.

## How a hook finds the brain

1. `ARC_BRAIN`, when set.
2. The session's folder (the hook payload's `cwd`, then `CLAUDE_PROJECT_DIR`),
   walking up to the first folder with `.arc/brain.json` (or, for a brain that hasn't
   migrated yet, `context/overview.md` plus `wiki/index.md`).
3. The `brain_dir` plugin option, only when `outside_brain` is `context` or
   `context-and-capture`. Skills always fall back to `brain_dir`.

A brain that still has its own `hooks/session-start.sh` is a pre-plugin copy: the
plugin's hooks stand down there and point at `arc:migrate`, so nothing runs twice.

## Python

Hooks use the system `python3` and the standard library only. Scripts that need
packages (capture, wiki search) run through `scripts/arc`, which runs
`uv run --project <plugin> --frozen` with the environment in the plugin's data
folder (`UV_PROJECT_ENVIRONMENT=${CLAUDE_PLUGIN_DATA}/venv`). The data folder
survives plugin updates; SessionStart refreshes it in the background whenever
`uv.lock` changes.

## Files

- `.claude-plugin/plugin.json`: manifest, with the `brain_dir` and `outside_brain` options
- `hooks/hooks.json`, `hooks/arc-hook.sh`: one hook file for Claude Code and Codex
- `scripts/arc_brain.py`: brain discovery
- `scripts/session_start.py`, `scripts/session_end.py`, `scripts/end_worker.py`: the hooks and the worker
- `scripts/git_pull.sh`, `scripts/git_push.sh`: the existing git guards, pointed at `ARC_BRAIN`
- `scripts/config.py`, `context_select.py`, `sync_status.py`, `flush.py`, `wiki_query.py`, `config_get.py`: copies of the starter's scripts, changed only to find the brain and keep state in `.arc/`
- `scripts/migrate.py`, `migration/`: the migration (plan, apply, rollback) and the list of every framework file version the template shipped
- `scripts/test_plugin.py`: tests
- `skills/`: `capture`, `query`, `sync`, `migrate`
