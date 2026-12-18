#!/usr/bin/env python3
"""
ARC plugin SessionEnd and PreCompact hook (Claude Code and Codex).

Claude Code gives plugin SessionEnd hooks a shared 1.5-second budget (a
plugin hook's own timeout doesn't raise it), and Codex caps SessionEnd at 3
seconds. So this hook does no real work: it writes the hook payload to the
brain's spool folder and starts end_worker.py in its own process session,
which outlives the hook and does the capture, then the commit and push.

Stdlib only. Prints nothing.

    session_end.py session-end|pre-compact   (hook JSON on stdin)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from scripts.arc_brain import (  # noqa: E402
    find_brain,
    has_legacy_framework,
    outside_brain_mode,
)

EVENTS = {"SessionEnd": "session_end", "PreCompact": "precompact"}


def main(argv: list[str]) -> int:
    if os.environ.get("ARC_HOOK_INVOKED"):
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except (OSError, ValueError):
        return 0
    trigger = EVENTS.get(payload.get("hook_event_name", ""))
    if trigger is None:
        return 0

    brain, how = find_brain(
        payload.get("cwd"),
        allow_configured=outside_brain_mode() == "context-and-capture",
    )
    if brain is None or has_legacy_framework(brain):
        return 0

    spool = brain / ".arc" / "spool"
    try:
        spool.mkdir(parents=True, exist_ok=True)
    except OSError:
        return 0
    session = str(payload.get("session_id", "unknown")).replace(os.sep, "_")
    job = spool / f"{trigger}-{session}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    job.write_text(json.dumps({
        "trigger": trigger,
        "brain": str(brain),
        "found": how,
        "harness": os.environ.get("ARC_HARNESS", "claude"),
        "payload": payload,
    }), encoding="utf-8")

    detach: dict = (
        {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)
         | getattr(subprocess, "DETACHED_PROCESS", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        subprocess.Popen(
            [sys.executable, str(PLUGIN_ROOT / "scripts" / "end_worker.py"), str(job)],
            env={**os.environ, "ARC_BRAIN": str(brain)},
            cwd=str(brain),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **detach,
        )
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception:
        raise SystemExit(0)
