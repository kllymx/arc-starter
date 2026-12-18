# Sample ARC brain (plugin layout)

This is what an ARC brain folder looks like once the framework ships as the ARC
plugin. It holds only the brain: no `hooks/`, `scripts/`, `.claude/skills/`,
`pyproject.toml`, or `uv.lock`. The content is a fictional example business.

- `.arc/brain.json` marks the folder as a brain, so the plugin's hooks find it from
  any session started inside it. Everything else under `.arc/` (runtime state,
  logs, spooled captures) is ignored by `.arc/.gitignore`.
- `.claude/settings.json` names the ARC marketplace (with auto-update on) and
  enables the plugin for everyone who opens this folder. Each person installs it
  once with `claude plugin install arc@arc-starter --scope project`.
- `CLAUDE.md` and `AGENTS.md` are short and belong to the brain. ARC's own
  instructions update with the plugin.
