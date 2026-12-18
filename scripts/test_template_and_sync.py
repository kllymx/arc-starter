#!/usr/bin/env python3
"""Stdlib-only tests for template detection, the git hooks' safety guards,
the company snapshot, mode-aware daily logs, session-end gating, and the
/update-starter helpers. Every git repo here is a throwaway temp repo with
system and global git config switched off, so nothing touches real remotes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import scripts.config as config  # noqa: E402

TEMPLATE_URL = "https://github.com/kllymx/arc-starter.git"
NO_PUSH = "no-push-arc-starter-template-is-read-only"
COPY_IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.log", "*.pyc", "state.json", "health.json", ".health.json.*"
)


def assert_equal(actual, expected, message: str) -> None:
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _env(extra: dict | None = None, path_prefix: Path | None = None) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("ARC_", "CLAUDE_", "CODEX_", "GIT_"))
    }
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    if path_prefix is not None:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env.get('PATH', '')}"
    if extra:
        env.update(extra)
    return env


def run(args, cwd: Path, env: dict | None = None, check: bool = True, stdin: str | None = None):
    proc = subprocess.run(
        [str(a) for a in args],
        cwd=str(cwd),
        env=env or _env(),
        input=stdin,
        capture_output=True,
        text=True,
    )
    if check and proc.returncode != 0:
        raise AssertionError(f"{args} failed ({proc.returncode}): {proc.stdout}{proc.stderr}")
    return proc


def git(repo: Path, *args: str, check: bool = True, env: dict | None = None):
    return run(["git", *args], repo, env=env, check=check)


def _identity(repo: Path) -> None:
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "Tester")


def make_workspace(root: Path, name: str = "ws", gitignore: str | None = None) -> Path:
    """A minimal ARC workspace: scripts, hooks, context files, one commit."""
    ws = root / name
    ws.mkdir(parents=True)
    shutil.copytree(PROJECT_ROOT / "scripts", ws / "scripts", ignore=COPY_IGNORE)
    shutil.copytree(PROJECT_ROOT / "hooks", ws / "hooks", ignore=COPY_IGNORE)
    (ws / "context").mkdir()
    shutil.copy(PROJECT_ROOT / "context" / "sharing.md", ws / "context" / "sharing.md")
    shutil.copy(PROJECT_ROOT / "context" / "workspace.md", ws / "context" / "workspace.md")
    if gitignore is None:
        shutil.copy(PROJECT_ROOT / ".gitignore", ws / ".gitignore")
    else:
        (ws / ".gitignore").write_text(gitignore)
    (ws / "wiki").mkdir()
    (ws / "wiki" / "index.md").write_text("# Wiki Index\n")
    git(ws, "init", "-q", "-b", "main")
    _identity(ws)
    git(ws, "add", "-A")
    git(ws, "commit", "-q", "-m", "init")
    return ws


def set_mode(ws: Path, mode: str) -> None:
    sharing = ws / "context" / "sharing.md"
    text = sharing.read_text().replace("- Mode: personal", f"- Mode: {mode}")
    sharing.write_text(text)


def stub_bin(root: Path) -> Path:
    """gh reports $ARC_TEST_VISIBILITY; uv records its arguments."""
    bin_dir = root / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\nprintf "%s\\n" "${ARC_TEST_VISIBILITY:-PRIVATE}"\n')
    uv = bin_dir / "uv"
    uv.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$ARC_TEST_UV_LOG"\n')
    for f in (gh, uv):
        f.chmod(0o755)
    return bin_dir


def bare_remote(root: Path, ws: Path, name: str = "remote.git") -> Path:
    remote = root / name
    git(root, "init", "-q", "--bare", "-b", "main", str(remote))
    git(ws, "remote", "add", "origin", str(remote))
    git(ws, "push", "-q", "-u", "origin", "main")
    return remote


def remote_head(remote: Path, branch: str = "main") -> str:
    return git(remote, "rev-parse", branch).stdout.strip()


# --- config -----------------------------------------------------------------


def test_template_url_detection() -> None:
    for url in (
        "https://github.com/kllymx/arc-starter.git",
        "https://github.com/kllymx/arc-starter",
        "https://github.com/KLLYMX/Arc-Starter/",
        "git@github.com:kllymx/arc-starter.git",
        "ssh://git@github.com/kllymx/arc-starter.git",
    ):
        assert_true(config.is_template_url(url), f"{url} should be the template")
    for url in (
        "https://github.com/someone/arc-starter.git",
        "https://github.com/kllymx/arc-starter-fork.git",
        "https://github.com/acme/brain.git",
        "/tmp/remote.git",
        "",
        None,
    ):
        assert_true(not config.is_template_url(url), f"{url!r} should not be the template")


def test_model_defaults_are_aliases() -> None:
    code = "import scripts.config as c; print(c.CLAUDE_MODEL, c.OPENAI_MODEL)"
    out = run([sys.executable, "-c", code], PROJECT_ROOT).stdout.split()
    assert_equal(out, ["sonnet", "gpt-6-luna"], "default capture models")
    out = run(
        [sys.executable, "-c", code],
        PROJECT_ROOT,
        env=_env({"ARC_CLAUDE_MODEL": "opus", "ARC_OPENAI_MODEL": "gpt-6.2-sol"}),
    ).stdout.split()
    assert_equal(out, ["opus", "gpt-6.2-sol"], "env overrides for capture models")


def test_environment_labels() -> None:
    norm = config._normalize_environment_label
    for label in ("Claude Code", "Claude Code (terminal or IDE)", "Claude desktop app (Code tab)",
                  "Claude desktop app (Cowork)", "Claude Desktop", "Cursor"):
        assert_equal(norm(label), "claude-code", f"label {label!r}")
    assert_equal(norm("Codex"), "codex", "codex label")
    assert_equal(norm("something else"), "unknown", "unknown label")


def test_daily_dir_follows_mode() -> None:
    prior = os.environ.get("ARC_MODE")
    try:
        os.environ["ARC_MODE"] = "personal"
        assert_equal(config.get_daily_dir(), config.DAILY_DIR, "personal daily dir")
        assert_equal(config.get_daily_dirs(), [config.DAILY_DIR], "personal daily dirs")
        os.environ["ARC_MODE"] = "company"
        assert_equal(config.get_daily_dir(), config.PRIVATE_DAILY_DIR, "company daily dir")
        assert_equal(
            config.get_daily_dirs(),
            [config.DAILY_DIR, config.PRIVATE_DAILY_DIR],
            "company reads shared and private daily dirs",
        )
    finally:
        if prior is None:
            os.environ.pop("ARC_MODE", None)
        else:
            os.environ["ARC_MODE"] = prior
    assert_equal(config.daily_log_key(config.DAILY_DIR / "2026-12-18.md"), "2026-12-18.md",
                 "shared daily key keeps the bare name")
    assert_equal(config.daily_log_key(config.PRIVATE_DAILY_DIR / "2026-12-18.md"),
                 "private/daily/2026-12-18.md", "private daily key is prefixed")


# --- github_status: template remote, free origin, snapshot -------------------


def _remotes(ws: Path) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for name in git(ws, "remote").stdout.split():
        fetch = git(ws, "remote", "get-url", name).stdout.strip()
        push = git(ws, "remote", "get-url", "--push", name).stdout.strip()
        out[name] = (fetch, push)
    return out


def test_template_origin_moves_to_fetch_only_upstream() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        git(ws, "remote", "add", "origin", TEMPLATE_URL)
        status = run([sys.executable, "scripts/github_status.py", "--json"], ws).stdout
        assert_true(json.loads(status)["origin_is_template"], "report flags a template origin")
        out = run([sys.executable, "scripts/github_status.py", "--template-remote"], ws)
        assert_equal(out.stdout.strip(), "origin", "a template origin is the update source")

        run([sys.executable, "scripts/github_status.py", "--free-origin"], ws)
        remotes = _remotes(ws)
        assert_true("origin" not in remotes, "origin name is freed")
        assert_equal(remotes.get("upstream"), (TEMPLATE_URL, NO_PUSH), "upstream is fetch-only")
        out = run([sys.executable, "scripts/github_status.py", "--template-remote"], ws)
        assert_equal(out.stdout.strip(), "upstream", "updates now come from upstream")
        push = git(ws, "push", "upstream", "main", check=False)
        assert_true(push.returncode != 0, "pushing to the template remote must fail")


def test_own_origin_gets_upstream_and_is_kept() -> None:
    own = "https://github.com/someone/brain.git"
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        git(ws, "remote", "add", "origin", own)
        out = run([sys.executable, "scripts/github_status.py", "--template-remote"], ws)
        assert_equal(out.stdout.strip(), "upstream", "template remote added as upstream")
        assert_equal(_remotes(ws)["upstream"], (TEMPLATE_URL, NO_PUSH), "upstream push disabled")
        assert_equal(_remotes(ws)["origin"][0], own, "own origin untouched")

        refused = run([sys.executable, "scripts/github_status.py", "--free-origin"], ws, check=False)
        assert_true(refused.returncode != 0, "a non-template origin is not renamed silently")
        run([sys.executable, "scripts/github_status.py", "--free-origin",
             "--rename-origin-to", "personal"], ws)
        remotes = _remotes(ws)
        assert_true("origin" not in remotes, "origin freed")
        assert_equal(remotes["personal"][0], own, "old origin kept as personal")


def test_template_remote_refuses_foreign_upstream() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        git(ws, "remote", "add", "upstream", "https://github.com/other/thing.git")
        out = run([sys.executable, "scripts/github_status.py", "--template-remote"], ws, check=False)
        assert_true(out.returncode != 0, "an unrelated upstream is reported, not reused")


def test_snapshot_main_drops_personal_history() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        note = ws / "wiki" / "candid.md"
        note.write_text("Compensation thoughts that must stay private.\n")
        git(ws, "add", "-A")
        git(ws, "commit", "-q", "-m", "arc: personal capture")
        (ws / "private" / "wiki").mkdir(parents=True)
        shutil.move(str(note), ws / "private" / "wiki" / "candid.md")
        (ws / "wiki" / "team.md").write_text("Shared team article.\n")
        git(ws, "add", "-A")
        git(ws, "commit", "-q", "-m", "arc: classify")

        result = json.loads(run([sys.executable, "scripts/github_status.py",
                                 "--snapshot-main", "--json"], ws).stdout)
        assert_true(result["ok"], f"snapshot ok: {result}")
        assert_equal(result["commits_on_branch"], "1", "main is one commit")
        assert_equal(git(ws, "rev-list", "--count", "main").stdout.strip(), "1", "main history")
        tracked = git(ws, "ls-tree", "-r", "--name-only", "main").stdout.split()
        assert_true("wiki/team.md" in tracked, "shared article is in the snapshot")
        assert_true(not any(p.startswith("private/") for p in tracked), "no private files")
        reachable = git(ws, "log", "main", "--format=%H", "--", "wiki/candid.md").stdout.strip()
        assert_equal(reachable, "", "the old candid note is unreachable from main")
        archive = result["archive_branch"]
        assert_equal(git(ws, "rev-list", "--count", archive).stdout.strip(), "3",
                     "old history kept on the local archive branch")
        assert_true((ws / "private" / "wiki" / "candid.md").exists(), "private file untouched")


def test_snapshot_main_refuses_secrets_and_rolls_back() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp), gitignore="private/\n")
        (ws / ".env").write_text("API_KEY=secret\n")
        before = git(ws, "rev-parse", "HEAD").stdout.strip()
        out = run([sys.executable, "scripts/github_status.py", "--snapshot-main", "--json"],
                  ws, check=False)
        assert_true(out.returncode != 0, "snapshot refuses a .env file")
        assert_equal(json.loads(out.stdout)["tracked_secret_files"], [".env"], "reports the file")
        assert_equal(git(ws, "symbolic-ref", "--short", "HEAD").stdout.strip(), "main",
                     "back on main")
        assert_equal(git(ws, "rev-parse", "HEAD").stdout.strip(), before, "main unchanged")
        assert_equal(git(ws, "branch", "--list", "arc-*").stdout.strip(), "", "no archive branch")
        assert_true((ws / ".env").exists(), "the local .env is untouched")


# --- hooks: git-pull.sh / git-push.sh -----------------------------------------


def _log(ws: Path) -> str:
    log = ws / ".claude" / "last-sync.log"
    return log.read_text() if log.exists() else ""


def test_git_pull_skips_template_origin() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        git(ws, "remote", "add", "origin", TEMPLATE_URL)
        head = git(ws, "rev-parse", "HEAD").stdout.strip()
        run(["bash", "hooks/git-pull.sh"], ws)
        assert_equal(git(ws, "rev-parse", "HEAD").stdout.strip(), head, "no pull from template")
        assert_true("template" in _log(ws), "skip is logged")


def test_template_guard_survives_an_older_config_get() -> None:
    """Mid-update a copy can run new hooks against an older scripts/config_get.py
    that doesn't know `is-template`; the hooks must still recognise the template."""
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        (ws / "scripts" / "config_get.py").write_text(
            "import sys\nprint('usage: config_get.py mode|sync|branch', file=sys.stderr)\n"
            "raise SystemExit(1)\n"
        )
        git(ws, "remote", "add", "origin", TEMPLATE_URL)
        head = git(ws, "rev-parse", "HEAD").stdout.strip()
        run(["bash", "hooks/git-pull.sh"], ws)
        assert_equal(git(ws, "rev-parse", "HEAD").stdout.strip(), head, "no pull from template")
        assert_true("template" in _log(ws), "skip is logged")


def test_git_pull_rebases_and_aborts_conflicts() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        remote = bare_remote(root, ws)
        other = root / "other"
        git(root, "clone", "-q", str(remote), str(other))
        _identity(other)
        (other / "wiki" / "index.md").write_text("# Wiki Index\n\nfrom other\n")
        git(other, "commit", "-q", "-am", "other edit")
        git(other, "push", "-q", "origin", "main")

        run(["bash", "hooks/git-pull.sh"], ws)
        assert_equal(git(ws, "rev-parse", "HEAD").stdout.strip(), remote_head(remote),
                     "clean pull fast-forwards")

        (other / "wiki" / "index.md").write_text("# Wiki Index\n\nother again\n")
        git(other, "commit", "-q", "-am", "other again")
        git(other, "push", "-q", "origin", "main")
        (ws / "wiki" / "index.md").write_text("# Wiki Index\n\nlocal change\n")
        git(ws, "commit", "-q", "-am", "local change")
        local = git(ws, "rev-parse", "HEAD").stdout.strip()
        run(["bash", "hooks/git-pull.sh"], ws)
        assert_equal(git(ws, "rev-parse", "HEAD").stdout.strip(), local, "branch left as it was")
        status = git(ws, "status").stdout
        assert_true("rebase" not in status.lower(), "no rebase left in progress")
        assert_true("rebase aborted" in _log(ws), "abort is logged")


def test_git_push_never_pushes_template() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        git(ws, "remote", "add", "origin", TEMPLATE_URL)
        (ws / "wiki" / "note.md").write_text("note\n")
        run(["bash", "hooks/git-push.sh"], ws, env=_env(path_prefix=stub_bin(root)))
        assert_equal(git(ws, "rev-list", "--count", "HEAD").stdout.strip(), "2",
                     "work is committed locally")
        assert_true("public arc-starter template" in _log(ws), "push skipped and logged")


def test_git_push_visibility_and_secrets() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bin_dir = stub_bin(root)
        ws = make_workspace(root, gitignore="private/\n")
        remote = bare_remote(root, ws)
        start = remote_head(remote)

        (ws / "wiki" / "a.md").write_text("a\n")
        run(["bash", "hooks/git-push.sh"], ws,
            env=_env({"ARC_TEST_VISIBILITY": "PUBLIC"}, path_prefix=bin_dir))
        assert_equal(remote_head(remote), start, "personal mode never pushes a PUBLIC repo")

        (ws / "wiki" / "b.md").write_text("b\n")
        (ws / ".env").write_text("API_KEY=secret\n")
        (ws / ".env.local").write_text("TOKEN=secret\n")
        (ws / ".env.example").write_text("API_KEY=\n")
        run(["bash", "hooks/git-push.sh"], ws,
            env=_env({"ARC_TEST_VISIBILITY": "PRIVATE"}, path_prefix=bin_dir))
        assert_equal(remote_head(remote), git(ws, "rev-parse", "HEAD").stdout.strip(),
                     "PRIVATE repo is pushed")
        tracked = git(ws, "ls-files").stdout.split()
        assert_true(".env" not in tracked and ".env.local" not in tracked,
                    ".env files are never committed, even without a .gitignore rule")
        assert_true(".env.example" in tracked, ".env.example is still committed")


def test_git_push_company_pr_keeps_main_local() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        remote = bare_remote(root, ws)
        start = remote_head(remote)
        set_mode(ws, "company")
        (ws / "wiki" / "c.md").write_text("c\n")
        run(["bash", "hooks/git-push.sh"], ws,
            env=_env({"ARC_TEST_VISIBILITY": "PRIVATE"}, path_prefix=stub_bin(root)))
        assert_equal(remote_head(remote), start, "company + pr never pushes main from the hook")
        assert_equal(git(ws, "rev-list", "--count", "HEAD").stdout.strip(), "2",
                     "committed locally")


# --- session hooks --------------------------------------------------------------


def _transcript(path: Path, turns: int) -> None:
    lines = []
    for i in range(turns):
        role = "user" if i % 2 == 0 else "assistant"
        lines.append(json.dumps({"message": {"role": role, "content": f"turn {i} about pricing"}}))
    path.write_text("\n".join(lines) + "\n")


def test_session_end_only_acts_on_session_end() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = make_workspace(root)
        uv_log = root / "uv-calls.log"
        env = _env({"ARC_TEST_UV_LOG": str(uv_log)}, path_prefix=stub_bin(root))
        transcript = root / "t.jsonl"
        _transcript(transcript, 6)
        base = {"session_id": "s1", "transcript_path": str(transcript), "cwd": str(ws)}

        stop = dict(base, hook_event_name="Stop")
        run([sys.executable, "hooks/session-end.py"], ws, env=env, stdin=json.dumps(stop))
        time.sleep(0.5)
        assert_true(not uv_log.exists(), "a Stop payload never spawns a flush")
        assert_true("not a SessionEnd payload" in (ws / "scripts" / "flush.log").read_text(),
                    "the skip is logged")

        end = dict(base, hook_event_name="SessionEnd", reason="other")
        run([sys.executable, "hooks/session-end.py"], ws,
            env=dict(env, CODEX_CLI="1"), stdin=json.dumps(end))
        for _ in range(50):
            if uv_log.exists():
                break
            time.sleep(0.1)
        assert_true(uv_log.exists(), "SessionEnd spawns the flush (Codex included)")
        assert_true("flush.py" in uv_log.read_text(), "flush.py is what gets spawned")


def test_session_start_reads_private_daily_in_company_mode() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_workspace(Path(tmp))
        set_mode(ws, "company")
        daily = ws / "private" / "daily"
        daily.mkdir(parents=True)
        (daily / "2026-12-18.md").write_text(
            "# Daily Log\n\nPrivate pricing call.\n\n## Session (10:00)\n\nDetails.\n"
        )
        for impl in ("python", "bash"):
            out = run(["bash", "hooks/session-start.sh"], ws,
                      env=_env({"ARC_SESSION_START_IMPL": impl})).stdout
            assert_true(out.strip(), f"{impl}: context is injected")
            context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
            assert_true("Private pricing call." in context, f"{impl}: private daily log included")


# --- /update-starter helpers -------------------------------------------------------


def test_starter_update_retired_files_and_gitignore() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tpl = root / "template"
        tpl.mkdir()
        git(tpl, "init", "-q", "-b", "main")
        _identity(tpl)
        cmds = tpl / ".claude" / "commands"
        cmds.mkdir(parents=True)
        (cmds / "foo.md").write_text("foo v1\n")
        (cmds / "bar.md").write_text("bar v1\n")
        (tpl / "notes.txt").write_text("old demo\n")
        (tpl / ".gitignore").write_text("private/\n")
        git(tpl, "add", "-A")
        git(tpl, "commit", "-q", "-m", "v1")

        ws = root / "ws"
        git(root, "clone", "-q", str(tpl), str(ws))
        _identity(ws)
        (ws / ".claude" / "commands" / "bar.md").write_text("bar v1\nmy own tweak\n")
        (ws / ".claude" / "commands" / "mine.md").write_text("my command\n")
        (ws / "scripts").mkdir()
        shutil.copy(PROJECT_ROOT / "scripts" / "starter_update.py", ws / "scripts")

        git(tpl, "rm", "-q", "-r", ".claude/commands", "notes.txt")
        skill = tpl / ".claude" / "skills" / "foo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: foo\ndescription: foo\n---\n")
        (tpl / ".gitignore").write_text("private/\n.env\n.env.*\n!.env.example\n")
        git(tpl, "add", "-A")
        git(tpl, "commit", "-q", "-m", "v2: commands become skills")
        git(ws, "fetch", "-q", "origin", "main")

        def helper(*args: str) -> dict:
            out = run([sys.executable, "scripts/starter_update.py", *args, "--remote", "origin",
                       "--json"], ws)
            return json.loads(out.stdout)

        report = helper("retired")
        assert_equal(report["removable"], [".claude/commands/foo.md"], "unchanged retired file")
        assert_equal(report["edited_keep"], [".claude/commands/bar.md"], "edited file is kept")
        assert_equal(report["leftover_ask"], ["notes.txt"], "non-framework leftover is asked about")
        report = helper("retired", "--delete")
        assert_equal(report["deleted"], [".claude/commands/foo.md"], "deleted only the copy")
        assert_true(not (ws / ".claude" / "commands" / "foo.md").exists(), "foo.md removed")
        assert_true((ws / ".claude" / "commands" / "bar.md").exists(), "bar.md kept")
        assert_true((ws / ".claude" / "commands" / "mine.md").exists(), "founder command kept")
        assert_true((ws / "notes.txt").exists(), "leftover not deleted without asking")

        (ws / ".gitignore").write_text("private/\nmy-own-rule/\n")
        report = helper("gitignore")
        assert_equal(report["missing"], [".env", ".env.*", "!.env.example"], "missing rules")
        helper("gitignore", "--apply")
        text = (ws / ".gitignore").read_text()
        assert_true(text.startswith("private/\nmy-own-rule/\n"), "local lines kept in place")
        assert_equal(helper("gitignore")["missing"], [], "second run finds nothing")
        ignored = git(ws, "check-ignore", "-q", ".env", check=False).returncode
        assert_equal(ignored, 0, ".env is ignored after the append")


def main() -> int:
    tests = [
        test_template_url_detection,
        test_model_defaults_are_aliases,
        test_environment_labels,
        test_daily_dir_follows_mode,
        test_template_origin_moves_to_fetch_only_upstream,
        test_own_origin_gets_upstream_and_is_kept,
        test_template_remote_refuses_foreign_upstream,
        test_snapshot_main_drops_personal_history,
        test_snapshot_main_refuses_secrets_and_rolls_back,
        test_git_pull_skips_template_origin,
        test_template_guard_survives_an_older_config_get,
        test_git_pull_rebases_and_aborts_conflicts,
        test_git_push_never_pushes_template,
        test_git_push_visibility_and_secrets,
        test_git_push_company_pr_keeps_main_local,
        test_session_end_only_acts_on_session_end,
        test_session_start_reads_private_daily_in_company_mode,
        test_starter_update_retired_files_and_gitignore,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("All template_and_sync tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
