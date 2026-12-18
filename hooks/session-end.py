"""
SessionEnd hook - captures conversation transcript for knowledge extraction.

Wired to Claude Code's SessionEnd event: fires exactly once when a session
terminates. Reads the transcript path from stdin, extracts the most recent
conversation context, and spawns flush.py as a background process to extract
knowledge into the daily log.

Long sessions that auto-compact are handled separately by pre-compact.py
(PreCompact event), which captures each pre-summarization slice so nothing
is lost to the compaction summary.

Codex added a SessionEnd event (it fires when Codex closes, when an open
conversation is archived or deleted, or after 30 idle minutes), so this script
is wired on both harnesses. Codex caps SessionEnd hooks at 3 seconds, which is
why all the slow work happens in the detached flush.py process. The script only
acts on a SessionEnd payload, so a hook mis-wired to a per-turn event such as
Stop cannot spawn a flush for every exchange.

The hook itself does NO API calls - only local file I/O for speed (<10s).
The actual API work runs in the detached flush.py subprocess.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Recursion guard: if we were spawned by flush.py (which calls Agent SDK,
# which runs Claude Code, which would fire this hook again), exit immediately.
if os.environ.get("ARC_HOOK_INVOKED"):
    sys.exit(0)

ROOT = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT / "daily"
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(ROOT))

from scripts import health  # noqa: E402
from scripts.transcript import extract_conversation_context  # noqa: E402

logging.basicConfig(
    filename=str(SCRIPTS_DIR / "flush.log"),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [session-end] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

MIN_TURNS_TO_FLUSH = 3


def main() -> None:
    # Read hook input from stdin
    try:
        raw_input = sys.stdin.read()
        try:
            hook_input: dict = json.loads(raw_input)
        except json.JSONDecodeError:
            # Windows may pass paths with unescaped backslashes
            fixed_input = re.sub(r'(?<!\\)\\(?!["\\])', r'\\\\', raw_input)
            hook_input = json.loads(fixed_input)
    except (json.JSONDecodeError, ValueError, EOFError) as e:
        logging.error("Failed to parse stdin: %s", e)
        return

    event = hook_input.get("hook_event_name")
    if event != "SessionEnd":
        logging.info("SKIP: not a SessionEnd payload (hook_event_name=%s)", event)
        return

    session_id = hook_input.get("session_id", "unknown")
    transcript_path_str = hook_input.get("transcript_path", "")

    logging.info("SessionEnd hook fired: session=%s", session_id)
    health.record("session_end", "ran")

    if not transcript_path_str or not isinstance(transcript_path_str, str):
        logging.info("SKIP: no transcript path")
        return

    transcript_path = Path(transcript_path_str)
    if not transcript_path.exists():
        logging.info("SKIP: transcript missing: %s", transcript_path_str)
        return

    # Extract conversation context in the hook (fast, no API calls)
    try:
        context, turn_count = extract_conversation_context(transcript_path)
    except Exception as e:
        logging.error("Context extraction failed: %s", e)
        return

    if not context.strip():
        logging.info("SKIP: empty context")
        return

    if turn_count < MIN_TURNS_TO_FLUSH:
        logging.info("SKIP: only %d turns (min %d)", turn_count, MIN_TURNS_TO_FLUSH)
        return

    # Write context to a temp file for the background process
    timestamp = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d-%H%M%S")
    context_file = SCRIPTS_DIR / f"session-flush-{session_id}-{timestamp}.md"
    context_file.write_text(context, encoding="utf-8")

    # Spawn flush.py as a background process (outside hook timeout)
    flush_script = SCRIPTS_DIR / "flush.py"

    cmd = [
        "uv",
        "run",
        "--directory",
        str(ROOT),
        "python",
        str(flush_script),
        str(context_file),
        session_id,
        "--trigger",
        "session_end",
    ]

    # Detach the flush so it outlives the hook: Claude Code and Codex stop a
    # hook's process when its timeout ends, and Codex allows SessionEnd at most
    # 3 seconds. A new session keeps flush.py out of the hook's process group.
    detach: dict = (
        {"creationflags": subprocess.CREATE_NO_WINDOW}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )

    try:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **detach,
        )
        logging.info(
            "Spawned flush.py for session %s (%d turns, %d chars)",
            session_id, turn_count, len(context),
        )
        health.record("capture", "started")
    except Exception as e:
        logging.error("Failed to spawn flush.py: %s", e)
        health.record("capture", "error", f"could not start the capture: {e}")


if __name__ == "__main__":
    main()
