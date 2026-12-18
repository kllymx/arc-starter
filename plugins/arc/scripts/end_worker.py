#!/usr/bin/env python3
"""
Detached end-of-session worker for the ARC plugin.

Started by session_end.py in its own process session, so it keeps running
after the hook returns and after Claude Code or Codex exits. For one spooled
job it:

1. extracts the last conversation turns from the transcript (local file I/O),
2. runs flush.py through the launcher (the LLM call that writes the daily log),
3. on session end only, runs git_push.sh (commit, then push with the same
   public-remote and company-mode guards as before).

Jobs for one brain run one at a time (a lock file in .arc/state/), so two
sessions ending together never race on git. Stdlib only; logs to
.arc/logs/worker.log in the brain.

    end_worker.py <spooled-job.json>
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = PLUGIN_ROOT / "scripts"

MAX_TURNS = 30
MAX_CONTEXT_CHARS = 15_000
MIN_TURNS_TO_FLUSH = 3
FLUSH_TIMEOUT = 600
PUSH_TIMEOUT = 180


def extract_conversation_context(transcript_path: Path) -> tuple[str, int]:
    """Last ~N turns of a Claude Code or Codex JSONL transcript, as markdown."""
    turns: list[str] = []
    with open(transcript_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = entry.get("payload", {})
            msg = entry.get("message", payload if isinstance(payload, dict) else {})
            if isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
            else:
                role = entry.get("role", "")
                content = entry.get("content", "")
            if role not in ("user", "assistant"):
                continue
            if isinstance(content, list):
                parts = []
                for block in content:
                    if isinstance(block, dict):
                        text = (
                            block.get("text", "")
                            or block.get("input_text", "")
                            or block.get("output_text", "")
                        )
                        if text:
                            parts.append(text)
                    elif isinstance(block, str):
                        parts.append(block)
                content = "\n".join(parts)
            if isinstance(content, str) and content.strip():
                label = "User" if role == "user" else "Assistant"
                turns.append(f"**{label}:** {content.strip()}\n")

    recent = turns[-MAX_TURNS:]
    context = "\n".join(recent)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[-MAX_CONTEXT_CHARS:]
        boundary = context.find("\n**")
        if boundary > 0:
            context = context[boundary + 1:]
    return context, len(recent)


class _BrainLock:
    """Serialize workers per brain. Best effort on platforms without fcntl."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.handle = None

    def __enter__(self) -> "_BrainLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, "a+")
        try:
            import fcntl

            fcntl.flock(self.handle, fcntl.LOCK_EX)
        except ImportError:
            pass
        return self

    def __exit__(self, *exc: object) -> None:
        if self.handle:
            self.handle.close()


def run(job_path: Path) -> int:
    job = json.loads(job_path.read_text(encoding="utf-8"))
    brain = Path(job["brain"])
    trigger = job["trigger"]
    payload = job.get("payload", {})
    session_id = str(payload.get("session_id", "unknown"))
    env = {**os.environ, "ARC_BRAIN": str(brain)}
    if job.get("harness") == "codex":
        env["CODEX_CLI"] = "1"
    else:
        env["CLAUDE_CODE"] = "1"

    (brain / ".arc" / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(brain / ".arc" / "logs" / "worker.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [worker] %(message)s",
    )

    with _BrainLock(brain / ".arc" / "state" / "worker.lock"):
        logging.info("job %s: %s for session %s", job_path.name, trigger, session_id)
        transcript = Path(str(payload.get("transcript_path") or ""))
        if transcript.is_file():
            try:
                context, turns = extract_conversation_context(transcript)
            except OSError as exc:
                logging.error("transcript read failed: %s", exc)
                context, turns = "", 0
            if context.strip() and turns >= MIN_TURNS_TO_FLUSH:
                ctx_file = job_path.with_suffix(".md")
                ctx_file.write_text(context, encoding="utf-8")
                try:
                    result = subprocess.run(
                        ["bash", str(SCRIPTS / "arc"), "flush.py", str(ctx_file),
                         session_id, "--trigger", trigger],
                        env=env, cwd=str(brain), stdin=subprocess.DEVNULL,
                        capture_output=True, text=True, timeout=FLUSH_TIMEOUT,
                    )
                    logging.info("flush exit %s %s", result.returncode,
                                 (result.stderr or "").strip()[-500:])
                except subprocess.TimeoutExpired:
                    logging.error("flush timed out after %ss", FLUSH_TIMEOUT)
                ctx_file.unlink(missing_ok=True)
            else:
                logging.info("skip capture: %d turns (min %d)", turns, MIN_TURNS_TO_FLUSH)
        else:
            logging.info("skip capture: no transcript at %s", transcript)

        if trigger == "session_end":
            try:
                subprocess.run(
                    ["bash", str(SCRIPTS / "git_push.sh")], env=env, cwd=str(brain),
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=PUSH_TIMEOUT,
                )
                logging.info("git sync finished")
            except subprocess.TimeoutExpired:
                logging.error("git sync timed out after %ss", PUSH_TIMEOUT)

    job_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: end_worker.py <job.json>", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(run(Path(sys.argv[1])))
