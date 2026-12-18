#!/usr/bin/env python3
"""
ARC health record: what the hooks and the background capture last did.

Capture once failed silently for six months (a retired model ID), so every
step now leaves a one-line trace in `scripts/health.json` (gitignored, local to
this computer):

- session_start / session_end: when each hook last ran, and in which harness
- capture: when a background capture last started, succeeded, or failed
- compile: the same for the wiki compile

`notice()` turns that into a short SessionStart warning, and
`scripts/doctor.py` (/doctor) reports it in full. Stdlib only and never
raises: a health write must not break a hook.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HEALTH_FILE = PROJECT_ROOT / "scripts" / "health.json"

# Warn when nothing has been captured for this many days while ARC was in use.
STALE_DAYS = 7
# A capture that started this long ago with no result has died.
STUCK_AFTER = timedelta(minutes=30)
# Failures older than this are history, not news.
RECENT = timedelta(days=7)
MAX_ACTIVE_DAYS = 30
ERROR_CHARS = 200


def _now() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def _parse(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def harness() -> str:
    if os.environ.get("CODEX_CLI") or os.environ.get("CODEX_THREAD_ID"):
        return "codex"
    if os.environ.get("CLAUDE_CODE") or os.environ.get("CLAUDE_PROJECT_DIR"):
        return "claude-code"
    return "unknown"


def load(path: Path | None = None) -> dict:
    path = path or HEALTH_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict, path: Path) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _short(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()
    return text if len(text) <= ERROR_CHARS else text[: ERROR_CHARS - 3] + "..."


def record(step: str, event: str, detail: str = "", *, path: Path | None = None,
           now: datetime | None = None, **extra) -> None:
    """Record one event. `step` is session_start, session_end, capture or
    compile; `event` is "ran", "started", "ok" or "error"."""
    path = path or HEALTH_FILE
    now = now or _now()
    try:
        data = load(path)
        entry = data.setdefault(step, {})
        stamp = _iso(now)
        if event == "ran":
            entry["last"] = stamp
            entry["harness"] = harness()
            days = [d for d in entry.get("days", []) if isinstance(d, str)]
            today = now.date().isoformat()
            if today not in days:
                days.append(today)
            entry["days"] = sorted(days)[-MAX_ACTIVE_DAYS:]
        elif event == "started":
            entry["last_started"] = stamp
        elif event == "ok":
            entry["last_ok"] = stamp
        elif event == "error":
            entry["last_error"] = stamp
            entry["error"] = _short(detail)
        for key, value in extra.items():
            if value is not None:
                entry[key] = value
        _save(data, path)
    except Exception:  # noqa: BLE001 - a health write must never break a hook
        pass


def _ago(when: datetime, now: datetime) -> str:
    seconds = max(0, int((now - when).total_seconds()))
    if seconds < 3600:
        minutes = max(1, seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    if seconds < 2 * 86400:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = seconds // 86400
    return f"{days} days ago"


def last_daily_log(project_root: Path = PROJECT_ROOT) -> datetime | None:
    """Newest daily log by modification time (covers copies that predate
    health.json)."""
    newest = None
    for folder in (project_root / "daily", project_root / "private" / "daily"):
        try:
            for log in folder.glob("*.md"):
                mtime = log.stat().st_mtime
                newest = mtime if newest is None or mtime > newest else newest
        except OSError:
            continue
    if newest is None:
        return None
    return datetime.fromtimestamp(newest, tz=timezone.utc).astimezone()


def problems(data: dict, now: datetime | None = None,
             last_log: datetime | None = None, stale_days: int = STALE_DAYS) -> list[str]:
    """Plain-language problems in the health record, newest-first concerns."""
    now = now or _now()
    found: list[str] = []

    for step, label in (("capture", "Session capture"), ("compile", "The wiki compile")):
        entry = data.get(step) or {}
        ok, error = _parse(entry.get("last_ok")), _parse(entry.get("last_error"))
        started = _parse(entry.get("last_started"))
        if error and (not ok or error > ok) and now - error <= RECENT:
            found.append(f"{label} failed {_ago(error, now)}: {entry.get('error') or 'unknown error'}")
        elif started and now - started > STUCK_AFTER and all(
            not t or started > t for t in (ok, error)
        ):
            found.append(f"{label} started {_ago(started, now)} and never finished")

    # A daily log written another way (Cowork's arc-brain skill, /reflect)
    # counts as a capture too, so take the newer of the two.
    captured = [t for t in (_parse((data.get("capture") or {}).get("last_ok")), last_log) if t]
    last_ok = max(captured) if captured else None
    days = (data.get("session_start") or {}).get("days", [])
    active = sorted(d for d in (_parse(f"{x}T12:00:00+00:00") for x in days if isinstance(x, str)) if d)
    since = last_ok or (active[0] if active else None)
    if since and now - since > timedelta(days=stale_days):
        used = [d for d in active if d.date() > since.date()]
        if len(used) >= 2:
            if last_ok:
                found.append(
                    f"Nothing has been captured since {since.date().isoformat()}, "
                    f"though ARC was used on {len(used)} days since then"
                )
            else:
                found.append(
                    f"Nothing has been captured since ARC was first used here "
                    f"({since.date().isoformat()}), across {len(used) + 1} days of sessions"
                )
    return found


def notice(data: dict | None = None, now: datetime | None = None) -> str:
    """A short SessionStart notice, or "" when all is well. Reads one small
    file and stats the daily folders: no git, no network."""
    try:
        data = load() if data is None else data
        found = problems(data, now=now, last_log=last_daily_log())
    except Exception:  # noqa: BLE001
        return ""
    if not found:
        return ""
    lines = "\n".join(f"- {item}." for item in found[:3])
    return (
        "## ARC health\n\n"
        f"{lines}\n"
        "- Tell the person in one sentence, and offer to run /doctor (\"check ARC\") to find the cause."
    )


if __name__ == "__main__":
    print(notice() or "No ARC health problems recorded.")
