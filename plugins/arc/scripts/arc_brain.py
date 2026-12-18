#!/usr/bin/env python3
"""
Find the ARC brain folder a session belongs to.

The plugin's code lives in the plugin cache; the brain (context/, wiki/,
daily/, private/) lives wherever the person keeps it. Every hook and script
resolves the brain through this module, in this order:

1. ARC_BRAIN: an explicit path (set by the hook dispatcher, a shell profile,
   or a scheduled task). Used as given.
2. The session's working directory (the hook payload's `cwd` and
   CLAUDE_PROJECT_DIR; the process cwd only when neither is known), walking up
   to the filesystem root. The first folder with `.arc/brain.json` wins. A folder with the
   legacy markers (`context/overview.md` and `wiki/index.md`) also counts, so
   a brain that hasn't migrated yet is still found.
3. The `brain_dir` plugin option (CLAUDE_PLUGIN_OPTION_BRAIN_DIR), only when
   the caller allows it. Hooks allow it only when the `outside_brain` option
   is not `off`; skills and the launcher always allow it.

Nothing found means "not an ARC session": callers exit quietly.

Stdlib only, so the SessionStart hook can run it with the system python3
before any dependency is installed.

    python3 arc_brain.py [--cwd DIR] [--allow-configured] [--json]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

MARKER = Path(".arc") / "brain.json"
LEGACY_MARKERS = (Path("context") / "overview.md", Path("wiki") / "index.md")
LEGACY_HOOK = Path("hooks") / "session-start.sh"
OUTSIDE_BRAIN_MODES = ("off", "context", "context-and-capture")


def is_brain(path: Path) -> bool:
    if (path / MARKER).is_file():
        return True
    return all((path / marker).is_file() for marker in LEGACY_MARKERS)


def has_legacy_framework(brain: Path) -> bool:
    """True when the brain still ships its own ARC hooks (a pre-plugin copy).

    The plugin's hooks stand down in that case so a session never loads
    context or captures twice. /arc:migrate removes the legacy files.
    """
    return (brain / LEGACY_HOOK).is_file()


def _walk_up(start: Path) -> Path | None:
    try:
        current = start.expanduser().resolve()
    except OSError:
        return None
    for candidate in (current, *current.parents):
        if is_brain(candidate):
            return candidate
    return None


def outside_brain_mode() -> str:
    value = os.environ.get("CLAUDE_PLUGIN_OPTION_OUTSIDE_BRAIN", "").strip().lower()
    return value if value in OUTSIDE_BRAIN_MODES else "off"


def configured_brain() -> Path | None:
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_BRAIN_DIR", "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    return path.resolve() if is_brain(path) else None


def find_brain(
    cwd: str | os.PathLike[str] | None = None,
    *,
    allow_configured: bool = False,
) -> tuple[Path | None, str]:
    """Return (brain, how) where how is env, cwd, configured, or none."""
    explicit = os.environ.get("ARC_BRAIN", "").strip()
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_dir():
            return path.resolve(), "env"

    # The hook payload's cwd follows Claude as it moves; CLAUDE_PROJECT_DIR is
    # where the session started. Either one inside a brain counts. The process
    # cwd is only a fallback for scripts run by hand, where neither is set.
    starts: list[Path] = []
    if cwd:
        starts.append(Path(cwd))
    if os.environ.get("CLAUDE_PROJECT_DIR"):
        starts.append(Path(os.environ["CLAUDE_PROJECT_DIR"]))
    if not starts:
        starts.append(Path.cwd())
    for start in starts:
        found = _walk_up(start)
        if found:
            return found, "cwd"

    if allow_configured:
        found = configured_brain()
        if found:
            return found, "configured"
    return None, "none"


def resolve_brain(cwd: str | None = None) -> Path | None:
    """The brain for scripts and skills (the configured folder is a fallback)."""
    brain, _ = find_brain(cwd, allow_configured=True)
    return brain


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cwd = None
    if "--cwd" in args:
        cwd = args[args.index("--cwd") + 1]
    brain, how = find_brain(cwd, allow_configured="--allow-configured" in args)
    if "--json" in args:
        print(json.dumps({
            "brain": str(brain) if brain else None,
            "how": how,
            "legacy_framework": bool(brain and has_legacy_framework(brain)),
        }))
    elif brain:
        print(brain)
    return 0 if brain else 1


if __name__ == "__main__":
    raise SystemExit(main())
