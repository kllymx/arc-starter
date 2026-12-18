#!/usr/bin/env bash
# ARC plugin hook dispatcher, shared by Claude Code and Codex.
#
#   arc-hook.sh session-start | pre-compact | session-end   (hook JSON on stdin)
#
# Claude Code exports CLAUDE_PLUGIN_ROOT and CLAUDE_PLUGIN_DATA to plugin hooks.
# Codex exports PLUGIN_ROOT and PLUGIN_DATA and also sets the CLAUDE_ names for
# compatibility, so one hooks.json serves both. PLUGIN_ROOT is set only by
# Codex, which is how the scripts tell the two harnesses apart.
#
# Every path exits 0: a hook must never block or break a session. Outside an
# ARC brain the scripts print nothing and return in milliseconds.

ROOT="${CLAUDE_PLUGIN_ROOT:-${PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}}"
export ARC_PLUGIN_ROOT="$ROOT"
export ARC_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA:-${PLUGIN_DATA:-}}"
if [ -n "${PLUGIN_ROOT:-}" ] || [ -n "${CODEX_THREAD_ID:-}" ]; then
  export ARC_HARNESS=codex CODEX_CLI=1
else
  export ARC_HARNESS=claude CLAUDE_CODE=1
fi

PY="$(command -v python3 || command -v python)"
[ -n "$PY" ] || exit 0

case "${1:-}" in
  session-start) "$PY" "$ROOT/scripts/session_start.py" ;;
  pre-compact|session-end) "$PY" "$ROOT/scripts/session_end.py" "$1" ;;
esac
exit 0
