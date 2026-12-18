"""
Read the conversation out of a Claude Code or Codex session transcript.

Both harnesses write more than the conversation into their JSONL transcripts.
Claude Code records every API request (SessionStart context, CLAUDE.md, skill
lists, system reminders) as `api-request-blob` entries whose message role is
"user", and marks injected messages `isMeta`. Codex records AGENTS.md,
environment and skills instructions as user or developer messages. Capture must
read only what the person and the agent said to each other, or the daily log
summarizes instructions and settings instead of decisions (and can copy a
person's global instructions into a brain that gets pushed).

Stdlib only: the hooks run it before `uv sync` has built the environment.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MAX_TURNS = 30
MAX_CONTEXT_CHARS = 15_000

_INJECTED_BLOCKS = re.compile(
    r"<(system-reminder|local-command-caveat)>.*?</\1>", re.DOTALL
)
# Codex wraps the context it injects as a user message in these markers.
_CODEX_INJECTED_PREFIXES = (
    "# AGENTS.md instructions",
    "<environment_context",
    "<user_instructions",
    "<INSTRUCTIONS>",
    "<skills_instructions",
    "<permissions instructions",
    "<turn_aborted",
)


def _text(content) -> str:
    """Join the text blocks of a message; tool calls, tool results and
    thinking blocks carry no `text` and are left out."""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = (
                    block.get("text")
                    or block.get("input_text")
                    or block.get("output_text")
                    or ""
                )
                if isinstance(text, str) and text:
                    parts.append(text)
    return "\n".join(parts)


def _clean(text: str) -> str:
    return _INJECTED_BLOCKS.sub("", text).strip()


def _claude_turn(entry: dict) -> tuple[str, str] | None:
    """(role, text) for a Claude Code conversation entry, else None."""
    kind = entry.get("type")
    if kind is not None and kind not in ("user", "assistant"):
        return None  # api-request-blob, attachment, queue-operation, system, ...
    if entry.get("isMeta") or entry.get("isCompactSummary") or entry.get("isSidechain"):
        return None
    msg = entry.get("message")
    if isinstance(msg, dict):
        role, content = msg.get("role", ""), msg.get("content", "")
    else:
        role, content = entry.get("role", ""), entry.get("content", "")
    if role not in ("user", "assistant"):
        return None
    text = _clean(_text(content))
    return (role, text) if text else None


def _codex_event_turn(payload: dict) -> tuple[str, str] | None:
    """(role, text) from a Codex event_msg: the conversation as the person saw it."""
    kind = payload.get("type")
    if kind == "item_completed" and isinstance(payload.get("item"), dict):
        item = payload["item"]
        role = {"UserMessage": "user", "AgentMessage": "assistant"}.get(item.get("type"))
        text = _text(item.get("content"))
    elif kind in ("user_message", "agent_message"):
        role = "user" if kind == "user_message" else "assistant"
        text = payload.get("message") if isinstance(payload.get("message"), str) else ""
    else:
        return None
    text = _clean(text or "")
    return (role, text) if role and text else None


def _codex_item_turn(payload: dict) -> tuple[str, str] | None:
    """(role, text) from a Codex response_item, skipping injected context."""
    role = payload.get("role")
    if role not in ("user", "assistant"):
        return None  # developer and system messages are instructions
    text = _clean(_text(payload.get("content")))
    if not text or (role == "user" and text.startswith(_CODEX_INJECTED_PREFIXES)):
        return None
    return role, text


def read_turns(transcript_path: Path) -> list[tuple[str, str]]:
    """Every conversation turn in a transcript, oldest first, as (role, text)."""
    claude: list[tuple[str, str]] = []
    codex_events: list[tuple[str, str]] = []
    codex_items: list[tuple[str, str]] = []

    with open(transcript_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            payload = entry.get("payload")
            if entry.get("type") == "event_msg" and isinstance(payload, dict):
                turn = _codex_event_turn(payload)
                if turn:
                    codex_events.append(turn)
            elif entry.get("type") == "response_item" and isinstance(payload, dict):
                turn = _codex_item_turn(payload)
                if turn:
                    codex_items.append(turn)
            else:
                turn = _claude_turn(entry)
                if turn:
                    claude.append(turn)

    # Codex logs each message twice (as an event and as a model item); the
    # events hold exactly what was said, so they win when the version has them.
    return claude or codex_events or codex_items


def extract_conversation_context(
    transcript_path: Path,
    max_turns: int = MAX_TURNS,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> tuple[str, int]:
    """The last `max_turns` turns as markdown, capped at `max_chars`."""
    turns = [
        f"**{'User' if role == 'user' else 'Assistant'}:** {text}\n"
        for role, text in read_turns(transcript_path)
    ]
    recent = turns[-max_turns:]
    context = "\n".join(recent)

    if len(context) > max_chars:
        context = context[-max_chars:]
        boundary = context.find("\n**")
        if boundary > 0:
            context = context[boundary + 1:]

    return context, len(recent)
