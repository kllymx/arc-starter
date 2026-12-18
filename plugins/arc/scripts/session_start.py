#!/usr/bin/env python3
"""
ARC plugin SessionStart hook (Claude Code and Codex).

1. Find the brain for this session (arc_brain). No brain: print nothing.
2. Stand down if the brain still runs its own legacy ARC hooks.
3. On startup and resume: pull the brain (git_pull.sh, same guards as before).
4. Export ARC_BRAIN and the plugin paths for the session's shell commands.
5. Refresh the plugin's Python environment in the background when the
   lockfile changed (never blocks the session).
6. Print the tiered context slice (overview, memory, wiki index, recent logs)
   plus a short orientation block, as SessionStart additionalContext.

Stdlib only: runs with the system python3 before any dependency is installed.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from scripts.arc_brain import (  # noqa: E402
    find_brain,
    has_legacy_framework,
    outside_brain_mode,
)

LEGACY_NOTICE = (
    "## ARC\n\n"
    "The ARC plugin is installed, and this brain folder still has its own ARC "
    "hooks (hooks/ and .claude/settings.json), so the plugin's hooks are idle "
    "here and the folder's hooks run instead. The `arc:migrate` skill moves this "
    "brain to the plugin."
)


def _read_payload() -> dict:
    try:
        raw = sys.stdin.read()
        return json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        return {}


def _emit(text: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
        }
    }))


def ensure_arc_dir(brain: Path) -> None:
    """Create .arc/ with a self-contained .gitignore: only brain.json is shared."""
    arc = brain / ".arc"
    try:
        arc.mkdir(exist_ok=True)
        ignore = arc / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n!.gitignore\n!brain.json\n", encoding="utf-8")
    except OSError:
        pass


def persist_env(brain: Path) -> None:
    """Make the brain and plugin paths visible to the session's Bash commands."""
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if not env_file:
        return
    values = {
        "ARC_BRAIN": str(brain),
        "ARC_PLUGIN_ROOT": str(PLUGIN_ROOT),
        "ARC_PLUGIN_DATA": os.environ.get("ARC_PLUGIN_DATA", ""),
    }
    try:
        with open(env_file, "a", encoding="utf-8") as handle:
            for key, value in values.items():
                if value:
                    handle.write(f"export {key}={shlex.quote(value)}\n")
    except OSError:
        pass


def prewarm_python_env() -> None:
    """Install or refresh the locked dependencies in the plugin data folder.

    Runs detached so a first install (which can take a minute) never delays
    the session. Skipped when the recorded lockfile hash already matches.
    """
    data = os.environ.get("ARC_PLUGIN_DATA")
    lock = PLUGIN_ROOT / "uv.lock"
    if not data or not lock.exists():
        return
    current = hashlib.sha256(lock.read_bytes()).hexdigest()
    recorded = Path(data) / "uv.lock.sha256"
    try:
        if recorded.read_text().strip() == current and (Path(data) / "venv").is_dir():
            return
    except OSError:
        pass
    detach: dict = (
        {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        subprocess.Popen(
            ["bash", str(PLUGIN_ROOT / "scripts" / "arc"), "--sync"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **detach,
        )
    except OSError:
        pass


def git_pull(brain: Path) -> None:
    try:
        subprocess.run(
            ["bash", str(PLUGIN_ROOT / "scripts" / "git_pull.sh")],
            env={**os.environ, "ARC_BRAIN": str(brain)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def orientation(brain: Path, how: str) -> str:
    from scripts.config import get_daily_dir, get_mode

    mode = get_mode()
    daily = get_daily_dir().relative_to(brain)
    found = {
        "env": "from ARC_BRAIN",
        "cwd": "from the session folder",
        "configured": "from the plugin's brain_dir option",
    }.get(how, how)
    launcher = PLUGIN_ROOT / "scripts" / "arc"
    lines = [
        "## ARC brain",
        "",
        f"- Brain folder: {brain} ({found}).",
        f"- Mode: {mode}. New captures go to `{daily.as_posix()}/`.",
        f"- ARC scripts run through `{launcher} <script.py>` (skills: arc:capture, "
        "arc:query, arc:sync).",
    ]
    if how == "configured":
        lines.append(
            "- This session's own folder is not part of the brain. Read and write "
            "brain files by their full path."
        )
    return "\n".join(lines)


def main() -> int:
    if os.environ.get("ARC_HOOK_INVOKED"):
        return 0
    payload = _read_payload()
    source = payload.get("source", "startup")
    brain, how = find_brain(
        payload.get("cwd"), allow_configured=outside_brain_mode() != "off"
    )
    if brain is None:
        return 0
    if has_legacy_framework(brain):
        _emit(LEGACY_NOTICE)
        return 0

    os.environ["ARC_BRAIN"] = str(brain)
    ensure_arc_dir(brain)
    if source in ("startup", "resume"):
        git_pull(brain)
    persist_env(brain)
    prewarm_python_env()

    from scripts.context_select import INJECT_BUDGET_CHARS, build_session_context

    try:
        from scripts.sync_status import build_sync_status

        sync = build_sync_status()
    except Exception:  # never block session start on the sync reminder
        sync = ""

    parts = [orientation(brain, how)]
    context = build_session_context(budget_chars=INJECT_BUDGET_CHARS)
    if context:
        parts.append(context)
    if sync:
        parts.append(sync)
    _emit("\n\n---\n\n".join(parts))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        raise SystemExit(0)
