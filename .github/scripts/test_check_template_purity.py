#!/usr/bin/env python3
"""Tests for the template-purity check, including the two real leaks in this
repo's history (7d8cba2: .firecrawl/, 6dc68e5: fireflex/). Stdlib only."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import check_template_purity as purity  # noqa: E402

ALLOWLIST = purity.ALLOWLIST.read_text(encoding="utf-8")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True,
                          env={"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                               "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
                               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
                               "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}).stdout


def where(problems) -> list[str]:
    return [w for w, _ in problems]


def test_glob_matching() -> None:
    rx = purity.glob_to_regex
    assert rx("scripts/*.py").match("scripts/doctor.py")
    assert not rx("scripts/*.py").match("scripts/fixtures/a.py")
    assert rx("scripts/**").match("scripts/fixtures/a/b.json")
    assert rx("**/.env").match(".env") and rx("**/.env").match("a/b/.env")
    assert rx("**/.env.*").match("hooks/.env.local")
    assert not rx("wiki/index.md").match("wiki/index.md.bak")


def test_current_tree_is_clean() -> None:
    problems = purity.check()
    assert not problems, f"the template itself must pass: {problems}"


def test_paths_outside_the_allowlist_fail() -> None:
    paths = ["README.md", "scripts/doctor.py", "scripts/fixtures/x/y.json",
             ".firecrawl/claude-code-hooks.md", "fireflex/lib/model.js", "notes.md",
             "daily/2026-12-18.md", "wiki/concepts/pricing.md", "private/context/comp.md",
             ".env", "guides/.env.local", ".env.example", "scripts/health.json",
             "scripts/flush.log", ".claude/settings.local.json", ".claude/skills/doctor/SKILL.md"]
    bad = where(purity.path_problems(paths, ALLOWLIST))
    assert bad == [".firecrawl/claude-code-hooks.md", "fireflex/lib/model.js", "notes.md",
                   "daily/2026-12-18.md", "wiki/concepts/pricing.md", "private/context/comp.md",
                   ".env", "guides/.env.local", ".env.example", "scripts/health.json",
                   "scripts/flush.log", ".claude/settings.local.json"], bad


def test_brain_placeholders_must_stay_empty() -> None:
    root = purity.ROOT
    pristine = {p: (root / p).read_text() for p in
                ("context/overview.md", "context/memory.md", "context/sharing.md",
                 "context/workspace.md", "context/setup-status.md", "wiki/index.md", "wiki/log.md")}
    assert not purity.content_problems(pristine.get), "pristine placeholders pass"

    filled = dict(pristine)
    filled["context/overview.md"] += "\n**Acme** sells widgets to dentists.\n"
    filled["context/sharing.md"] = filled["context/sharing.md"].replace("- Mode: personal", "- Mode: company")
    filled["wiki/index.md"] += "\n- [[pricing]]: how we price\n"
    filled["wiki/log.md"] += "\n## [2026-12-18] compile | Added pricing\n"
    assert where(purity.content_problems(filled.get)) == [
        "context/overview.md", "context/sharing.md", "wiki/index.md", "wiki/log.md"
    ], purity.content_problems(filled.get)


def test_real_leaks_in_history_are_caught() -> None:
    """Both auto-sync commits that reached the public template fail the check."""
    try:
        purity._git("cat-file", "-e", "6dc68e5^{commit}")
        purity._git("cat-file", "-e", "7d8cba2^{commit}")
    except subprocess.CalledProcessError:
        print("SKIP test_real_leaks_in_history_are_caught (shallow clone)")
        return
    fireflex = where(purity.check(ref="6dc68e5", allowlist_text=ALLOWLIST))
    assert any(p.startswith("fireflex/") for p in fireflex), fireflex
    firecrawl = where(purity.check(ref="7d8cba2", allowlist_text=ALLOWLIST))
    assert any(p.startswith(".firecrawl/") for p in firecrawl), firecrawl
    assert ".claude/last-sync.log" in firecrawl, "the sync log came along too"
    commits = where(purity.commit_problems("fb1226f..6dc68e5"))
    assert commits == ["6dc68e5"], commits


def test_auto_sync_commits_fail() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        git(repo, "init", "-q", "-b", "main")
        git(repo, "commit", "-q", "--allow-empty", "-m", "base")
        base = git(repo, "rev-parse", "HEAD").strip()
        git(repo, "commit", "-q", "--allow-empty", "-m", "Add a guide")
        git(repo, "commit", "-q", "--allow-empty", "-m", "arc: 2026-07-12-2200")
        head = git(repo, "rev-parse", "HEAD").strip()
        real = purity.ROOT
        purity.ROOT = repo
        try:
            found = purity.commit_problems(f"{base}..{head}")
            assert len(found) == 1 and "auto-sync" in found[0][1], found
            assert purity.commit_problems(f"{'0' * 40}..{head}") == [], "new branch push: skipped"
        finally:
            purity.ROOT = real


def main() -> int:
    tests = [
        test_glob_matching,
        test_current_tree_is_clean,
        test_paths_outside_the_allowlist_fail,
        test_brain_placeholders_must_stay_empty,
        test_real_leaks_in_history_are_caught,
        test_auto_sync_commits_fail,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("All template-purity tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
