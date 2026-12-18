#!/usr/bin/env python3
"""Tests for what capture reads and how its model calls run (stdlib + the
locked claude-agent-sdk, no network).

Live sessions on Claude Code 2.1.346 and Codex 0.177 showed both harnesses
writing injected context into their transcripts as user messages: Claude Code
logs every API request as an `api-request-blob` entry, and Codex logs
AGENTS.md as a user message. The capture summarized that context instead of the
conversation. These fixtures mirror the real entry shapes."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.transcript import extract_conversation_context, read_turns  # noqa: E402
from scripts.test_template_and_sync import (  # noqa: E402
    assert_equal,
    assert_true,
    bare_remote,
    git,
    make_workspace,
    remote_head,
    run,
    stub_bin,
    _env,
)

REMINDER = "<system-reminder>\nSessionStart hook additional context: ## Business Overview\n</system-reminder>"


def _write(path: Path, entries: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


def _claude_entries() -> list[dict]:
    return [
        {"type": "queue-operation", "operation": "enqueue"},
        {"type": "attachment", "attachment": {"type": "instructions", "files": [
            {"path": "~/.claude/CLAUDE.md", "content": "Global rule: never use tabs."}]}},
        {"type": "user", "message": {"role": "user", "content": "What is our wholesale cutoff?"}},
        {"type": "api-request-blob", "message": {"role": "user", "content": [
            {"type": "text", "text": REMINDER + "\nGlobal rule: never use tabs." * 500}]}},
        {"type": "user", "isMeta": True, "message": {"role": "user", "content": "Caveat: injected"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "Look it up."},
            {"type": "tool_use", "name": "Read", "input": {}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "content": "overview.md: cutoff 7pm"}]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "The cutoff is 7pm."}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "<system-reminder>\n15000 tokens left\n</system-reminder>\nMove it to 6pm."}]}},
        {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": [
            {"type": "text", "text": "Subagent chatter."}]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "Noted: 6pm from now on."}]}},
        {"type": "system", "subtype": "stop_hook_summary"},
    ]


def test_claude_transcript_keeps_only_the_conversation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = _write(Path(tmp) / "claude.jsonl", _claude_entries())
        assert_equal(
            read_turns(path),
            [
                ("user", "What is our wholesale cutoff?"),
                ("assistant", "The cutoff is 7pm."),
                ("user", "Move it to 6pm."),
                ("assistant", "Noted: 6pm from now on."),
            ],
            "Claude turns",
        )
        context, turns = extract_conversation_context(path)
        assert_equal(turns, 4, "turn count")
        for leaked in ("never use tabs", "SessionStart hook", "tokens left", "Subagent", "overview.md"):
            assert_true(leaked not in context, f"{leaked!r} must not reach the capture")


def _codex_injected() -> list[dict]:
    return [
        {"type": "session_meta", "payload": {"id": "s1"}},
        {"type": "response_item", "payload": {"type": "message", "role": "developer", "content": [
            {"type": "input_text", "text": "You are Codex."}]}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": "# AGENTS.md instructions for /brain\n\n<INSTRUCTIONS>Global rule</INSTRUCTIONS>"}]}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": "<environment_context>\n<cwd>/brain</cwd>\n</environment_context>"}]}},
        {"type": "response_item", "payload": {"type": "message", "role": "developer", "content": [
            {"type": "input_text", "text": "## Business Overview (SessionStart)"}]}},
    ]


def test_codex_transcript_prefers_conversation_events() -> None:
    entries = _codex_injected() + [
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": "What is the cutoff?"}]}},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "UserMessage", "content": [{"type": "text", "text": "What is the cutoff?"}]}}},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "Reasoning", "content": [{"type": "text", "text": "thinking"}]}}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": "7pm."}]}},
        {"type": "event_msg", "payload": {"type": "item_completed", "item": {
            "type": "AgentMessage", "content": [{"type": "Text", "text": "7pm."}]}}},
        {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "7pm."}},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = _write(Path(tmp) / "codex.jsonl", entries)
        assert_equal(read_turns(path), [("user", "What is the cutoff?"), ("assistant", "7pm.")],
                     "each Codex message counted once, from the events")


def test_codex_older_formats() -> None:
    legacy_events = _codex_injected() + [
        {"type": "event_msg", "payload": {"type": "user_message", "message": "Hi there"}},
        {"type": "event_msg", "payload": {"type": "agent_message", "message": "Hello."}},
    ]
    items_only = _codex_injected() + [
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": "What is the cutoff?"}]}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": "7pm."}]}},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert_equal(read_turns(_write(root / "a.jsonl", legacy_events)),
                     [("user", "Hi there"), ("assistant", "Hello.")], "user_message events")
        assert_equal(read_turns(_write(root / "b.jsonl", items_only)),
                     [("user", "What is the cutoff?"), ("assistant", "7pm.")],
                     "response items without AGENTS.md or environment context")


def test_session_end_counts_real_turns_only() -> None:
    """A one-question session is below the capture threshold even when the
    transcript is full of injected context (it used to count as 3+ turns)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        uv_log = root / "uv-calls.log"
        env = _env({"ARC_TEST_UV_LOG": str(uv_log)}, path_prefix=stub_bin(root))
        short = _write(root / "short.jsonl", _claude_entries()[:8])
        payload = {"hook_event_name": "SessionEnd", "session_id": "s1",
                   "transcript_path": str(short), "cwd": str(ws)}
        run([sys.executable, "hooks/session-end.py"], ws, env=env, stdin=json.dumps(payload))
        log = (ws / "scripts" / "flush.log").read_text()
        assert_true("only 2 turns" in log, f"injected entries are not turns: {log}")
        assert_true(not uv_log.exists(), "no flush for a one-question session")

        full = _write(root / "full.jsonl", _claude_entries())
        payload["transcript_path"] = str(full)
        run([sys.executable, "hooks/session-end.py"], ws, env=env, stdin=json.dumps(payload))
        written = sorted((ws / "scripts").glob("session-flush-*.md"))
        assert_true(written, "a real conversation is handed to the flush")
        text = written[-1].read_text()
        assert_true("Move it to 6pm." in text and "never use tabs" not in text,
                    "the flush gets the conversation, not the instructions")


def test_claude_calls_run_isolated_and_raise_on_errors() -> None:
    import claude_agent_sdk
    from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

    from scripts import config

    seen: list = []

    def fake_query(messages, then_raise: Exception | None = None):
        async def _gen(prompt, options):
            seen.append(options)
            for message in messages:
                yield message
            if then_raise:
                raise then_raise
        return _gen

    ok = [AssistantMessage(content=[TextBlock(text="Summary")], model="claude-sonnet-5-5"),
          ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False,
                        num_turns=1, session_id="x")]
    with patch.object(claude_agent_sdk, "query", fake_query(ok)):
        assert_equal(asyncio.run(config._claude_summarize("ctx", "", "sonnet")), "Summary",
                     "summary text")
    options = seen[-1]
    assert_equal(options.model, "sonnet", "model alias is passed through")
    assert_equal(options.tools, [], "capture has no tools")
    assert_true("safe-mode" in options.extra_args,
                "capture starts Claude Code without the person's CLAUDE.md, hooks, plugins and MCP")

    failed = [AssistantMessage(content=[TextBlock(text="Failed to authenticate")],
                               model="<synthetic>", error="authentication_failed")]
    with patch.object(claude_agent_sdk, "query", fake_query(failed)):
        try:
            asyncio.run(config._claude_summarize("ctx", "", "sonnet"))
        except RuntimeError as e:
            assert_true("authentication_failed" in str(e), "the error is named")
        else:
            raise AssertionError("an error message must raise, not become the summary")

    # The SDK itself raises once the stream ends; the error message still wins.
    with patch.object(claude_agent_sdk, "query", fake_query(failed, RuntimeError("exit code 1"))):
        try:
            asyncio.run(config._claude_summarize("ctx", "", "sonnet"))
        except RuntimeError as e:
            assert_true("authentication_failed" in str(e), f"the real cause is kept: {e}")

    from scripts import compile as compile_mod

    done = [ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False,
                          num_turns=1, session_id="x", total_cost_usd=0.0)]
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "2026-12-18.md"
        log.write_text("# Daily Log\n")
        with patch.object(claude_agent_sdk, "query", fake_query(done)), \
                patch.object(compile_mod, "STATE_FILE", Path(tmp) / "state.json"), \
                patch.object(compile_mod.health, "HEALTH_FILE", Path(tmp) / "health.json"):
            asyncio.run(compile_mod.compile_daily_log(log, {}))
    assert_true("safe-mode" in seen[-1].extra_args, "compile runs isolated too")


def test_compile_sync_pushes_through_the_guarded_hook() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        remote = bare_remote(root, ws)
        (ws / "wiki" / "new-page.md").write_text("# New page\n")
        code = "from scripts.compile import sync_after_compile; sync_after_compile()"
        run([sys.executable, "-c", code], ws,
            env=_env({"ARC_TEST_VISIBILITY": "PRIVATE"}, path_prefix=stub_bin(root)))
        assert_equal(remote_head(remote), git(ws, "rev-parse", "HEAD").stdout.strip(),
                     "compiled pages are committed and pushed")
        assert_true("wiki/new-page.md" in git(ws, "ls-files").stdout, "page committed")


def main() -> int:
    tests = [
        test_claude_transcript_keeps_only_the_conversation,
        test_codex_transcript_prefers_conversation_events,
        test_codex_older_formats,
        test_session_end_counts_real_turns_only,
        test_claude_calls_run_isolated_and_raise_on_errors,
        test_compile_sync_pushes_through_the_guarded_hook,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("All capture tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
