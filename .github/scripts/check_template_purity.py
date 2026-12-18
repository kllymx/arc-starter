#!/usr/bin/env python3
"""
Keep personal brain content out of the public arc-starter template.

Twice, an auto-sync commit ("arc: <date>") from a personal ARC copy reached the
public template: a .firecrawl/ docs cache and an unrelated demo folder. This
check fails when the template contains:

  - a file that matches no line of .github/template-allowlist.txt, or matches
    one of its "!" lines (.env files, ARC runtime state);
  - brain content: anything beyond the empty placeholders in context/, daily/,
    imports/, wiki/, or private/;
  - (with --commits) an ARC auto-sync commit, whose subject is "arc: <date>".

Usage:
    python3 .github/scripts/check_template_purity.py                  # working tree
    python3 .github/scripts/check_template_purity.py --ref <commit>   # any commit
    python3 .github/scripts/check_template_purity.py --commits BASE..HEAD

Stdlib only. Exits 1 and prints a GitHub annotation per problem.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / ".github" / "template-allowlist.txt"
AUTO_SYNC_SUBJECT = re.compile(r"^arc: \d{4}-\d{2}-\d{2}-\d{4}$")
NULL_SHA = "0" * 40

# Placeholder files whose every content line must be a heading or a quote.
PLACEHOLDER_ONLY = (
    "context/memory.md",
    "context/overview.md",
    "context/setup-status.md",
    "context/workspace.md",
)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True,
                          text=True, check=True).stdout


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def load_rules(text: str) -> tuple[list[re.Pattern[str]], list[re.Pattern[str]]]:
    allow, deny = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        (deny if line.startswith("!") else allow).append(glob_to_regex(line.lstrip("!")))
    return allow, deny


def path_problems(paths: list[str], allowlist_text: str) -> list[tuple[str, str]]:
    allow, deny = load_rules(allowlist_text)
    found = []
    for path in paths:
        if any(p.match(path) for p in deny):
            found.append((path, "is never allowed in the template (secrets or local ARC state)"))
        elif not any(p.match(path) for p in allow):
            top = path.split("/", 1)[0]
            found.append((path, f"is not in .github/template-allowlist.txt (new path under '{top}'). "
                                "If it belongs in the template, add a line for it there."))
    return found


def _content_lines(text: str) -> list[str]:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    return [line.strip() for line in text.splitlines() if line.strip()]


def content_problems(read) -> list[tuple[str, str]]:
    """Brain placeholders must still be placeholders. `read(path)` returns the
    file's text, or None when the file isn't there."""
    found = []
    for path in PLACEHOLDER_ONLY:
        text = read(path)
        if text is None:
            continue
        extra = [line for line in _content_lines(text) if not line.startswith(("#", ">"))]
        if extra:
            found.append((path, f"has content beyond the template placeholder: {extra[0][:80]!r}"))
    sharing = read("context/sharing.md")
    if sharing is not None:
        settings = {line for line in _content_lines(sharing) if line.startswith("- ")}
        if not {"- Mode: personal", "- Sync: pr"} <= settings:
            found.append(("context/sharing.md", "must ship the defaults '- Mode: personal' and '- Sync: pr'"))
        extra = [line for line in _content_lines(sharing)
                 if not line.startswith(("#", ">", "- Mode:", "- Sync:"))]
        if extra:
            found.append(("context/sharing.md", f"has content beyond the template: {extra[0][:80]!r}"))
    index = read("wiki/index.md")
    if index is not None and ("[[" in index or "**Total articles:** 0" not in index):
        found.append(("wiki/index.md", "lists wiki articles; the template's index must be empty"))
    log = read("wiki/log.md")
    if log is not None and re.search(r"^## \[", log, re.MULTILINE):
        found.append(("wiki/log.md", "has log entries; the template's log must be empty"))
    return found


def commit_problems(commit_range: str) -> list[tuple[str, str]]:
    base, _, head = commit_range.partition("..")
    if not base or not head or set(base) <= {"0"}:
        return []
    found = []
    for line in _git("log", "--format=%h %s", f"{base}..{head}").splitlines():
        sha, _, subject = line.partition(" ")
        if AUTO_SYNC_SUBJECT.match(subject):
            found.append((sha, f"is an ARC auto-sync commit ('{subject}') from a personal copy. "
                               "Rebuild the branch from the template without it."))
    return found


def check(ref: str | None = None, commits: str | None = None,
          allowlist_text: str | None = None) -> list[tuple[str, str]]:
    if ref:
        paths = _git("ls-tree", "-r", "--name-only", ref).splitlines()

        def read(path: str) -> str | None:
            return _git("show", f"{ref}:{path}") if path in paths else None
    else:
        paths = _git("ls-files").splitlines()

        def read(path: str) -> str | None:
            file = ROOT / path
            return file.read_text(encoding="utf-8") if path in paths and file.exists() else None

    if allowlist_text is None:
        allowlist_text = read(".github/template-allowlist.txt") or ALLOWLIST.read_text(encoding="utf-8")
    problems = path_problems(paths, allowlist_text) + content_problems(read)
    if commits:
        problems += commit_problems(commits)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--ref", help="check this commit's tree instead of the working tree")
    parser.add_argument("--commits", help="BASE..HEAD range to scan for auto-sync commits")
    args = parser.parse_args(argv)
    problems = check(ref=args.ref, commits=args.commits)
    for where, what in problems:
        print(f"::error title=Template purity::{where} {what}")
    if problems:
        print(f"\n{len(problems)} problem(s). The public template must hold only framework "
              "files and empty brain placeholders.")
        return 1
    print("Template purity: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
