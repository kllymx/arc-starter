#!/usr/bin/env python3
"""Tests for the ARC health record, the SessionStart notice, and /doctor's
checks. Stdlib only, no network: GitHub is a stub `gh`, remotes are local bare
repos, and Claude/Codex settings are temp files."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import doctor, health  # noqa: E402
from scripts.test_template_and_sync import (  # noqa: E402
    _env,
    assert_equal,
    assert_true,
    bare_remote,
    git,
    make_workspace,
    run,
    set_mode,
    stub_bin,
)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def _iso(delta: timedelta) -> str:
    return (NOW - delta).isoformat()


def _days(*ago: int) -> list[str]:
    return [(NOW - timedelta(days=d)).date().isoformat() for d in ago]


# --- health record and notice ---------------------------------------------------


def test_record_is_atomic_and_never_raises() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "health.json"
        health.record("capture", "started", path=path, now=NOW)
        health.record("capture", "error", "boom " * 100, path=path, now=NOW)
        health.record("session_start", "ran", path=path, now=NOW)
        health.record("session_start", "ran", path=path, now=NOW)
        data = health.load(path)
        assert_equal(data["capture"]["last_started"], NOW.isoformat(timespec="seconds"), "started")
        assert_true(len(data["capture"]["error"]) <= health.ERROR_CHARS, "errors are shortened")
        assert_equal(data["session_start"]["days"], [NOW.date().isoformat()], "days are unique")
        assert_equal(sorted(p.name for p in Path(tmp).iterdir()), ["health.json"], "no temp files left")
        health.record("capture", "ok", path=Path(tmp) / "missing" / "health.json")  # no raise
        (Path(tmp) / "bad.json").write_text("{not json")
        assert_equal(health.load(Path(tmp) / "bad.json"), {}, "a broken file reads as empty")


def test_problems_detects_failures_and_ignores_history() -> None:
    def probs(data, last_log=None):
        return health.problems(data, now=NOW, last_log=last_log)

    assert_equal(probs({}), [], "a fresh workspace has nothing to report")
    healthy = {"capture": {"last_ok": _iso(timedelta(hours=2)), "last_started": _iso(timedelta(hours=2))},
               "compile": {"last_ok": _iso(timedelta(hours=2))},
               "session_start": {"days": _days(0, 1, 2)}}
    assert_equal(probs(healthy), [], "recent successes are fine")

    failing = {"capture": {"last_ok": _iso(timedelta(days=2)), "last_error": _iso(timedelta(hours=3)),
                           "error": "authentication_failed: Failed to authenticate"}}
    found = probs(failing)
    assert_true(len(found) == 1 and "Session capture failed 3 hours ago" in found[0]
                and "authentication_failed" in found[0], f"capture failure: {found}")

    recovered = {"capture": {"last_ok": _iso(timedelta(hours=1)), "last_error": _iso(timedelta(hours=3))}}
    assert_equal(probs(recovered), [], "an error followed by a success is history")
    old = {"capture": {"last_error": _iso(timedelta(days=30)), "error": "x"}}
    assert_equal(probs(old), [], "a month-old error is not news")

    compile_failed = {"compile": {"last_ok": _iso(timedelta(days=1)), "last_error": _iso(timedelta(minutes=5)),
                                  "error": "2026-12-18.md: max turns"}}
    assert_true("The wiki compile failed" in probs(compile_failed)[0], "compile failure")

    stuck = {"capture": {"last_ok": _iso(timedelta(days=1)), "last_started": _iso(timedelta(hours=2))}}
    assert_true("never finished" in probs(stuck)[0], "a capture that died without a result")
    running = {"capture": {"last_ok": _iso(timedelta(days=1)), "last_started": _iso(timedelta(minutes=5))}}
    assert_equal(probs(running), [], "a capture still running is fine")


def test_problems_detects_silence_only_while_arc_is_used() -> None:
    def probs(data, last_log=None):
        return health.problems(data, now=NOW, last_log=last_log)

    silent = {"capture": {"last_ok": _iso(timedelta(days=20))}, "session_start": {"days": _days(10, 5, 1)}}
    found = probs(silent)
    assert_true(found and "Nothing has been captured since" in found[0] and "3 days" in found[0],
                f"stale capture while in use: {found}")
    idle = {"capture": {"last_ok": _iso(timedelta(days=20))}, "session_start": {"days": _days(25, 1)}}
    assert_equal(probs(idle), [], "one session after a break is not enough evidence")
    cowork = dict(silent)
    assert_equal(probs(cowork, last_log=NOW - timedelta(days=1)), [],
                 "a daily log written another way (Cowork) counts as a capture")
    never = {"session_start": {"days": _days(12, 9, 4, 1)}}
    assert_true("since ARC was first used here" in probs(never)[0], "never captured at all")


def test_notice_is_short_and_empty_when_healthy() -> None:
    with patch.object(health, "last_daily_log", lambda *a: None):
        assert_equal(health.notice({}, now=NOW), "", "no notice when healthy")
        failing = {"capture": {"last_error": _iso(timedelta(hours=1)), "error": "model not found"}}
        text = health.notice(failing, now=NOW)
    assert_true(text.startswith("## ARC health") and "model not found" in text and "/doctor" in text,
                f"notice: {text}")
    assert_true(len(text) < 600, "the notice stays short")


def test_session_start_shows_the_notice() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        when = datetime.now(timezone.utc) - timedelta(hours=1)
        (ws / "scripts" / "health.json").write_text(json.dumps(
            {"capture": {"last_error": when.isoformat(), "error": "authentication_failed"}}))
        out = run(["bash", "hooks/session-start.sh"], ws, env=_env({"CLAUDE_CODE": "1"})).stdout
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        assert_true("## ARC health" in context and "authentication_failed" in context,
                    "SessionStart surfaces the failure")
        data = json.loads((ws / "scripts" / "health.json").read_text())
        assert_equal(data["session_start"]["harness"], "claude-code", "the run is recorded")


def test_git_push_never_commits_the_health_record() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root, gitignore="private/\n")
        bare_remote(root, ws)
        (ws / "scripts" / "health.json").write_text("{}")
        (ws / "wiki" / "page.md").write_text("page\n")
        run(["bash", "hooks/git-push.sh"], ws,
            env=_env({"ARC_TEST_VISIBILITY": "PRIVATE"}, path_prefix=stub_bin(root)))
        tracked = git(ws, "ls-files").stdout.split()
        assert_true("wiki/page.md" in tracked, "the wiki change is committed")
        assert_true("scripts/health.json" not in tracked,
                    "health.json stays local even before the .gitignore rule exists")


def test_flush_records_capture_outcomes() -> None:
    from scripts import flush

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "health.json"
        for response, expected in (("FLUSH_ERROR: RuntimeError: model gone", "last_error"),
                                   ("**Context:** pricing [durable]", "last_ok")):
            ctx = root / "ctx.md"
            ctx.write_text("**User:** hi\n")

            async def fake_run_flush(_context: str, response=response) -> str:
                return response

            with patch.object(health, "HEALTH_FILE", path), \
                    patch.object(flush, "run_flush", fake_run_flush), \
                    patch.object(flush, "append_to_daily_log"), \
                    patch.object(flush, "maybe_trigger_compilation"), \
                    patch.object(flush, "save_flush_state"), \
                    patch.object(flush, "load_flush_state", lambda: {}):
                flush.run_flush_pipeline(ctx, f"s-{expected}")
            assert_true(expected in health.load(path).get("capture", {}), f"{expected} recorded")
        assert_equal(health.load(path)["capture"]["error"], "RuntimeError: model gone", "error text")


# --- doctor checks --------------------------------------------------------------


def test_hooks_check() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for folder in (".claude", ".codex", "hooks", ".venv"):
            (root / folder).mkdir()
        (root / ".claude" / "settings.json").write_text(
            (PROJECT_ROOT / ".claude" / "settings.json").read_text())
        (root / ".codex" / "hooks.json").write_text(
            (PROJECT_ROOT / ".codex" / "hooks.json").read_text())
        for script in ("git-pull.sh", "session-start.sh", "session-end-wrapper.sh",
                       "git-push.sh", "pre-compact-wrapper.sh"):
            (root / "hooks" / script).write_text("#!/bin/bash\n")
        with patch.object(doctor.shutil, "which", lambda name: "/usr/bin/" + name):
            ran = {"session_start": {"last": _iso(timedelta(hours=1)), "harness": "codex"}}
            assert_equal(doctor.check_hooks(root, ran).status, doctor.OK, "installed and running")
            assert_equal(doctor.check_hooks(root, {}).status, doctor.INFO, "installed, never reported")
            settings = json.loads((root / ".claude" / "settings.json").read_text())
            del settings["hooks"]["SessionEnd"]
            (root / ".claude" / "settings.json").write_text(json.dumps(settings))
            check = doctor.check_hooks(root, ran)
            assert_true(check.status == doctor.FAIL and "SessionEnd" in check.summary, check.summary)
        with patch.object(doctor.shutil, "which", lambda name: None):
            (root / ".claude" / "settings.json").write_text(
                (PROJECT_ROOT / ".claude" / "settings.json").read_text())
            check = doctor.check_hooks(root, ran)
            assert_true(check.status == doctor.FAIL and "uv" in check.summary, "uv missing")


def test_trust_check_reads_claude_and_codex_settings() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "brain"
        root.mkdir()
        claude_dir, codex_home = Path(tmp) / "claude", Path(tmp) / "codex"
        claude_dir.mkdir()
        codex_home.mkdir()
        env = {"CLAUDE_CONFIG_DIR": str(claude_dir), "CODEX_HOME": str(codex_home)}
        with patch.dict(os.environ, env):
            (claude_dir / ".claude.json").write_text(json.dumps({"projects": {str(root): {}}}))
            check = doctor.check_trust(root, {})
            assert_true(check.status == doctor.WARN and "Claude Code" in check.summary, check.summary)
            ran = {"session_start": {"last": _iso(timedelta(hours=1)), "harness": "claude-code"}}
            assert_equal(doctor.check_trust(root, ran).status, doctor.OK, "hooks ran, so trusted")
            (claude_dir / ".claude.json").write_text(json.dumps(
                {"projects": {str(root.parent): {"hasTrustDialogAccepted": True}}}))
            assert_equal(doctor.check_trust(root, {}).status, doctor.OK, "a trusted parent folder")

            hooks_file = root / ".codex" / "hooks.json"
            (codex_home / "config.toml").write_text(
                f'[projects."{root}"]\ntrust_level = "trusted"\n')
            check = doctor.check_trust(root, {})
            assert_true(check.status == doctor.WARN and "/hooks" in check.fix, "hooks not reviewed")
            (codex_home / "config.toml").write_text(
                f'[projects."{root}"]\ntrust_level = "trusted"\n\n'
                f'[hooks.state."{hooks_file}:session_start:0:0"]\ntrusted_hash = "sha256:abc"\n')
            check = doctor.check_trust(root, {})
            assert_true(check.status == doctor.OK and any("1 ARC hook" in d for d in check.details),
                        f"reviewed hooks: {check.details}")


def test_model_check_flags_pinned_ids_and_reports_probe() -> None:
    with patch.object(doctor.config, "CLAUDE_MODEL", "claude-sonnet-4-20250514"):
        check = doctor.check_model(PROJECT_ROOT, offline=False)
    assert_true(check.status == doctor.WARN and "dated" in check.summary, "pinned snapshot")
    with patch.object(doctor, "probe_claude", lambda m, r: {"ok": True, "model": "claude-sonnet-5-5"}):
        check = doctor.check_model(PROJECT_ROOT, offline=False)
    assert_true(check.status == doctor.OK and "claude-sonnet-5-5" in check.summary, check.summary)
    with patch.object(doctor, "probe_claude", lambda m, r: {"ok": False, "error": "not_found_error"}):
        check = doctor.check_model(PROJECT_ROOT, offline=False)
    assert_true(check.status == doctor.FAIL and "not_found_error" in check.summary, check.summary)
    assert_equal(doctor.check_model(PROJECT_ROOT, offline=True).status, doctor.INFO, "offline")


def _doctor(ws: Path, fn: str, env: dict) -> dict:
    code = (f"import json, dataclasses; from pathlib import Path; from scripts import doctor; "
            f"print(json.dumps(dataclasses.asdict(doctor.{fn}(Path('.'), offline=False))))")
    return json.loads(run([sys.executable, "-c", code], ws, env=env).stdout)


def test_remote_and_sync_checks() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bin_dir = stub_bin(root)
        ws = make_workspace(root)
        env = _env(path_prefix=bin_dir)
        assert_equal(_doctor(ws, "check_remote", env)["status"], "warn", "no origin")
        bare_remote(root, ws)
        assert_equal(_doctor(ws, "check_remote", env)["status"], "info", "local bare remote")
        git(ws, "remote", "set-url", "origin", "https://github.com/acme/brain.git")
        git(ws, "remote", "set-url", "--push", "origin", str(root / "remote.git"))
        for vis, status in (("PRIVATE", "ok"), ("INTERNAL", "ok"), ("PUBLIC", "fail")):
            got = _doctor(ws, "check_remote", _env({"ARC_TEST_VISIBILITY": vis}, path_prefix=bin_dir))
            assert_equal(got["status"], status, f"{vis} origin")
        git(ws, "remote", "set-url", "origin", "https://github.com/kllymx/arc-starter.git")
        got = _doctor(ws, "check_remote", env)
        assert_true(got["status"] == "warn" and "template" in got["summary"], "template origin")

        git(ws, "remote", "set-url", "origin", str(root / "remote.git"))
        git(ws, "fetch", "-q", "origin")
        assert_equal(_doctor(ws, "check_sync", env)["status"], "ok", "in sync")
        (ws / "wiki" / "a.md").write_text("a\n")
        git(ws, "add", "-A")
        git(ws, "commit", "-q", "-m", "local")
        got = _doctor(ws, "check_sync", env)
        assert_true(got["status"] == "warn" and "1 commit" in got["summary"], f"unpushed: {got}")

        set_mode(ws, "company")
        got = _doctor(ws, "check_sync", env)
        assert_true(got["status"] == "warn" and "shared main" in got["summary"], f"company main: {got}")


def test_env_check() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        assert_equal(doctor.check_env(ws).status, doctor.OK, "template .gitignore covers .env")
        (ws / ".gitignore").write_text("private/\n")
        check = doctor.check_env(ws)
        assert_true(check.status == doctor.FAIL and "gitignored" in check.summary, check.summary)
        (ws / ".env").write_text("KEY=1\n")
        git(ws, "add", ".env")
        check = doctor.check_env(ws)
        assert_true(check.status == doctor.FAIL and "git rm --cached .env" in check.fix, check.fix)


def test_version_compare() -> None:
    local = "# Changelog\n\n## [2026-12-18] Current Claude Code\n\n## [2026-06-25] Company mode\n"
    upstream = ("# Changelog\n\n## [2027-01-05] Health check\n\n## [2026-12-18] Capture fix\n\n"
                "## [2026-12-18] Current Claude Code\n\n## [2026-06-25] Company mode\n")
    assert_equal(doctor.compare_versions(local, upstream),
                 [("2027-01-05", "Health check"), ("2026-12-18", "Capture fix")],
                 "two entries are new, including one on the same date")
    assert_equal(doctor.compare_versions(upstream, upstream), [], "up to date")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "CHANGELOG.md").write_text(local)
        with patch.object(doctor, "_upstream_changelog", lambda r, o: (upstream, "the template")):
            check = doctor.check_version(root, offline=False)
        assert_true(check.status == doctor.WARN and "2 template update" in check.summary, check.summary)
        with patch.object(doctor, "_upstream_changelog", lambda r, o: ("", "")):
            assert_equal(doctor.check_version(root, offline=True).status, doctor.INFO, "offline")


def test_capture_check_reads_health_and_logs() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        (root / "scripts" / "flush.log").write_text(
            f"{stamp} INFO [flush] fine\n{stamp} ERROR [flush] Result: FLUSH_ERROR: expired\n")
        recent = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        data = {"capture": {"last_error": recent, "error": "expired login"}}
        check = doctor.check_capture(root, data)
        assert_true(check.status == doctor.FAIL and "expired login" in check.summary, check.summary)
        assert_true(any("1 error line" in d for d in check.details), check.details)
        ok = {"capture": {"last_ok": recent, "model": "claude-sonnet-5-5", "backend": "claude"}}
        check = doctor.check_capture(root, ok)
        assert_true(check.status == doctor.OK and any("claude-sonnet-5-5" in d for d in check.details),
                    check.details)


def test_render_and_exit_code() -> None:
    checks = [doctor.Check("env", doctor.OK, "fine"),
              doctor.Check("remote", doctor.FAIL, "origin is PUBLIC", "make it private")]
    text = doctor.render(checks)
    assert_true("[FAIL] remote" in text and "Fix: make it private" in text and "1 problem" in text, text)
    with patch.object(doctor, "run_checks", lambda root, offline: checks):
        assert_equal(doctor.main(["--offline"]), 1, "a failure exits 1")


def main() -> int:
    tests = [
        test_record_is_atomic_and_never_raises,
        test_problems_detects_failures_and_ignores_history,
        test_problems_detects_silence_only_while_arc_is_used,
        test_notice_is_short_and_empty_when_healthy,
        test_session_start_shows_the_notice,
        test_git_push_never_commits_the_health_record,
        test_flush_records_capture_outcomes,
        test_hooks_check,
        test_trust_check_reads_claude_and_codex_settings,
        test_model_check_flags_pinned_ids_and_reports_probe,
        test_remote_and_sync_checks,
        test_env_check,
        test_version_compare,
        test_capture_check_reads_health_and_logs,
        test_render_and_exit_code,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("All doctor tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
