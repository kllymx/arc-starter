#!/usr/bin/env python3
"""
Deterministic helpers for /update-starter (stdlib + git only).

    python3 scripts/starter_update.py retired --remote upstream [--delete] [--json]
    python3 scripts/starter_update.py gitignore --remote upstream [--apply] [--json]

retired: files the template once shipped and has since removed (for example the
old .claude/commands/*.md files, now skills). A local copy is only deleted when
it sits in a framework path AND its content is byte-identical to a version the
template shipped, so a founder's edited copy is never removed. Matching files
outside the framework paths are listed for the founder to decide. User paths
(context/, daily/, wiki/, imports/, private/) are never considered.

gitignore: lists the template's .gitignore rules missing from the local file and,
with --apply, appends them in template order. Existing lines are never removed
or reordered.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

FRAMEWORK_PREFIXES = (
    ".claude/commands/",
    ".claude/agents/",
    ".claude/skills/",
    ".codex/agents/",
    ".codex/skills/",
    "extensions/active/",
    "scripts/",
    "hooks/",
    "guides/",
    "arc_starter/",
)
USER_PREFIXES = ("context/", "daily/", "wiki/", "imports/", "private/")
NULL_SHA = "0" * 40


def _git(*args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True
    )
    return proc.returncode, proc.stdout


def _ref(remote: str) -> str | None:
    ref = f"{remote}/main"
    code, _ = _git("rev-parse", "--verify", "--quiet", f"refs/remotes/{ref}")
    return ref if code == 0 else None


def _history(ref: str) -> dict[str, set[str]]:
    _, out = _git("log", ref, "--format=", "--raw", "--no-abbrev", "--no-renames")
    blobs: dict[str, set[str]] = {}
    for line in out.splitlines():
        if not line.startswith(":") or "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        fields = meta.split()
        if len(fields) < 4:
            continue
        for sha in (fields[2], fields[3]):
            if sha != NULL_SHA:
                blobs.setdefault(path, set()).add(sha)
    return blobs


def retired(remote: str, delete: bool = False) -> dict:
    ref = _ref(remote)
    if ref is None:
        return {"ok": False, "error": f"{remote}/main not found. Run git fetch {remote} main first."}
    head = set(_git("ls-tree", "-r", "--name-only", ref)[1].splitlines())
    history = _history(ref)
    removable: list[str] = []
    edited: list[str] = []
    leftover: list[str] = []
    for path in sorted(history):
        if path in head or path.startswith(USER_PREFIXES):
            continue
        local = PROJECT_ROOT / path
        if not local.is_file():
            continue
        blob = _git("hash-object", "--", path)[1].strip()
        same = blob in history[path]
        if path.startswith(FRAMEWORK_PREFIXES):
            (removable if same else edited).append(path)
        elif same:
            leftover.append(path)
    deleted: list[str] = []
    if delete:
        for path in removable:
            tracked = bool(_git("ls-files", "--", path)[1].strip())
            if tracked:
                _git("rm", "-q", "--", path)
            else:
                (PROJECT_ROOT / path).unlink(missing_ok=True)
            deleted.append(path)
            parent = (PROJECT_ROOT / path).parent
            while parent != PROJECT_ROOT and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
    return {
        "ok": True,
        "ref": ref,
        "removable": removable,
        "deleted": deleted,
        "edited_keep": edited,
        "leftover_ask": leftover,
    }


def _rule(line: str) -> str:
    return line.strip()


def gitignore(remote: str, apply: bool = False) -> dict:
    ref = _ref(remote)
    if ref is None:
        return {"ok": False, "error": f"{remote}/main not found. Run git fetch {remote} main first."}
    code, upstream = _git("show", f"{ref}:.gitignore")
    if code != 0:
        return {"ok": True, "missing": [], "applied": False}
    path = PROJECT_ROOT / ".gitignore"
    local_text = path.read_text(encoding="utf-8") if path.exists() else ""
    have = {_rule(line) for line in local_text.splitlines()}
    missing: list[str] = []
    for line in upstream.splitlines():
        rule = _rule(line)
        if rule and not rule.startswith("#") and rule not in have and rule not in missing:
            missing.append(rule)
    if apply and missing:
        block = "\n".join(
            [f"# Added by /update-starter on {date.today():%Y-%m-%d} (template rules)", *missing]
        )
        sep = "" if not local_text or local_text.endswith("\n") else "\n"
        path.write_text(local_text + sep + "\n" + block + "\n", encoding="utf-8")
    return {"ok": True, "missing": missing, "applied": bool(apply and missing)}


def _option(args: list[str], name: str, default: str) -> str:
    if name in args:
        idx = args.index(name)
        if idx + 1 < len(args):
            return args[idx + 1]
    return default


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args[0] if args else ""
    remote = _option(args, "--remote", "upstream")
    if command == "retired":
        result = retired(remote, delete="--delete" in args)
    elif command == "gitignore":
        result = gitignore(remote, apply="--apply" in args)
    else:
        print(
            "usage: starter_update.py retired|gitignore --remote <name> [--delete|--apply] [--json]",
            file=sys.stderr,
        )
        return 2
    if "--json" in args or not result.get("ok"):
        print(json.dumps(result, indent=2))
    else:
        for key, value in result.items():
            if key in ("ok", "ref"):
                continue
            if isinstance(value, list):
                print(f"{key}: {len(value)}")
                for item in value:
                    print(f"  {item}")
            else:
                print(f"{key}: {value}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
