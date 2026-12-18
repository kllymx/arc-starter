#!/usr/bin/env python3
"""
Move a pre-plugin ARC copy (framework files inside the brain folder) onto the
ARC plugin, safely and reversibly.

    migrate.py plan      [--brain DIR] [--json]
    migrate.py apply     [--brain DIR] [--marketplace SOURCE] [--no-install]
    migrate.py rollback  [--brain DIR]
    migrate.py manifest  --repo TEMPLATE_CHECKOUT [--ref main] [--out FILE]

plan (the default) changes nothing. It sorts every tracked file:

  keep       the brain itself: context/, daily/, wiki/, imports/, private/,
             .obsidian/, .gitignore, .gitattributes, and any file the template
             never shipped (the founder's own skills, agents, and files)
  remove     a framework file whose content matches a version the template
             shipped (framework-blobs.json), so nothing the founder wrote is lost
  preserve   a framework file the founder edited: moved to arc-legacy/ (still
             tracked, so it stays backed up), never deleted
  rewrite    .claude/settings.json (ARC hooks out, plugin in, other keys kept),
             .codex/hooks.json (ARC hooks out)
  merge      CLAUDE.md and AGENTS.md: replaced by the short brain version, with
             every section the founder added carried over under "Local
             preferences"

apply needs a clean working tree. It tags the current commit
(arc-pre-plugin-<time>), does all the work on a new branch
(arc/migrate-to-plugin), commits once, and records what it did in
.arc/state/migration.json. The founder's main branch is untouched until they
merge that branch themselves (personal mode) or through a PR (company mode).

rollback undoes apply: before the merge it switches back and deletes the
branch; after the merge it reverts the migration commit (a new commit, safe on
pushed history). Runtime state moved into .arc/ is moved back either way.

Stdlib + git only.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = PLUGIN_ROOT / "migration" / "framework-blobs.json"
BRAIN_TEMPLATE = PLUGIN_ROOT / "migration" / "brain-CLAUDE.md"
DEFAULT_MARKETPLACE = {"source": "github", "repo": "kllymx/arc-starter"}
PLUGIN_ID = "arc@arc-starter"
BRANCH = "arc/migrate-to-plugin"
LEGACY_DIR = "arc-legacy"

KEEP_PREFIXES = (
    "context/", "daily/", "wiki/", "imports/", "private/", ".obsidian/", ".arc/",
)
KEEP_FILES = {".gitignore", ".gitattributes"}
FRAMEWORK_PREFIXES = (
    ".claude/agents/", ".claude/skills/", ".claude/commands/", ".codex/agents/",
    ".codex/skills/", "extensions/", "scripts/", "hooks/", "guides/",
    "arc_starter/", ".github/workflows/",
)
FRAMEWORK_FILES = {
    "setup.sh", "setup.ps1", "pyproject.toml", "uv.lock", "CHANGELOG.md",
    "README.md", "SHARING.md", "arc-system.png", ".codex/config.toml",
}
REWRITE_FILES = {".claude/settings.json", ".codex/hooks.json"}
MERGE_FILES = {"CLAUDE.md", "AGENTS.md"}
RUNTIME_STATE = {
    "scripts/state.json": ".arc/state/state.json",
    "scripts/last-flush.json": ".arc/state/last-flush.json",
    "scripts/flush.log": ".arc/logs/flush.log",
    "scripts/compile.log": ".arc/logs/compile.log",
    "scripts/wiki_query.log": ".arc/logs/wiki_query.log",
    ".claude/last-sync.log": ".arc/logs/sync.log",
}
ARC_HOOK_PATTERN = re.compile(r"(^|[\"'/\s])hooks/(session-start|session-end|pre-compact|git-pull|git-push)")


def git(brain: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=brain, capture_output=True, text=True
    )
    if check and proc.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{proc.stderr.strip()}")
    return proc.stdout


def blob_sha(brain: Path, path: str) -> str:
    return git(brain, "rev-parse", f"HEAD:{path}").strip()


def load_manifest() -> dict[str, set[str]]:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {path: set(blobs) for path, blobs in data["paths"].items()}


# --- plan ------------------------------------------------------------------

def _skill_root(path: str) -> str | None:
    match = re.match(r"^(\.claude|\.codex)/(skills|commands|agents)/([^/]+)", path)
    return match.group(0) if match else None


def classify(brain: Path) -> dict:
    manifest = load_manifest()
    shipped_roots = {_skill_root(p) for p in manifest if _skill_root(p)}
    tracked = [p for p in git(brain, "ls-files", "-z").split("\0") if p]
    plan: dict[str, list] = {
        "keep": [], "remove": [], "preserve": [], "rewrite": [], "merge": [],
        "custom": [], "runtime_state": [],
    }
    for path in sorted(tracked):
        if path in KEEP_FILES or path.startswith(KEEP_PREFIXES):
            plan["keep"].append(path)
            continue
        if path in REWRITE_FILES:
            plan["rewrite"].append(path)
            continue
        if path in MERGE_FILES:
            plan["merge"].append(path)
            continue
        is_framework = path in FRAMEWORK_FILES or path.startswith(FRAMEWORK_PREFIXES)
        if not is_framework:
            plan["keep"].append(path)
            continue
        if path in manifest:
            if blob_sha(brain, path) in manifest[path]:
                plan["remove"].append(path)
            else:
                plan["preserve"].append(path)
            continue
        root = _skill_root(path)
        if root and root not in shipped_roots:
            plan["custom"].append(path)
        elif root:
            plan["preserve"].append(path)
        else:
            plan["custom"].append(path)
    for src, dst in RUNTIME_STATE.items():
        if (brain / src).is_file():
            plan["runtime_state"].append([src, dst])
    plan["custom_using_framework"] = [
        path for path in plan["custom"]
        if path.endswith(".md") and re.search(
            r"uv run|scripts/|hooks/", (brain / path).read_text(errors="ignore")
        )
    ]
    return plan


# --- helpers for apply -----------------------------------------------------

def _sections(markdown: str) -> dict[str, str]:
    """Split on level-2 headings: {heading line: section text}."""
    parts = re.split(r"(?m)^(?=## )", markdown)
    return {part.splitlines()[0].strip(): part for part in parts if part.startswith("## ")}


def founder_sections(brain: Path, path: str) -> list[str]:
    """Sections of CLAUDE.md/AGENTS.md whose heading no template version had."""
    local = (brain / path).read_text(encoding="utf-8")
    headings = json.loads(MANIFEST.read_text(encoding="utf-8")).get("section_headings", {})
    shipped = set(headings.get(path, []))
    return [body.rstrip() for head, body in _sections(local).items() if head not in shipped]


def rewrite_claude_settings(brain: Path, marketplace: dict) -> None:
    path = brain / ".claude" / "settings.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hooks = data.get("hooks", {})
    for event in list(hooks):
        kept_groups = []
        for group in hooks[event]:
            kept = [h for h in group.get("hooks", [])
                    if not ARC_HOOK_PATTERN.search(str(h.get("command", "")))]
            if kept:
                kept_groups.append({**group, "hooks": kept})
        if kept_groups:
            hooks[event] = kept_groups
        else:
            del hooks[event]
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    data.setdefault("extraKnownMarketplaces", {})["arc-starter"] = {
        "source": marketplace,
        "autoUpdate": True,
    }
    data.setdefault("enabledPlugins", {})[PLUGIN_ID] = True
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def rewrite_codex_hooks(brain: Path) -> bool:
    """Drop ARC's entries from .codex/hooks.json. True when the file is now empty."""
    path = brain / ".codex" / "hooks.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    hooks = data.get("hooks", {})
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            kept = [h for h in group.get("hooks", [])
                    if not ARC_HOOK_PATTERN.search(str(h.get("command", "")))]
            if kept:
                groups.append({**group, "hooks": kept})
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        return True
    path.write_text(json.dumps({**data, "hooks": hooks}, indent=2) + "\n", encoding="utf-8")
    return False


def brain_instructions(extra: list[str]) -> str:
    text = BRAIN_TEMPLATE.read_text(encoding="utf-8").rstrip() + "\n"
    if extra:
        text += (
            "\n## Local preferences (kept from your previous instructions)\n\n"
            + "\n\n".join(section.replace("## ", "### ", 1) for section in extra)
            + "\n"
        )
    return text


# --- commands --------------------------------------------------------------

def cmd_plan(brain: Path, as_json: bool) -> int:
    plan = classify(brain)
    if as_json:
        print(json.dumps(plan, indent=2))
        return 0
    print(f"ARC plugin migration plan for {brain} (nothing changed)\n")
    labels = [
        ("remove", "framework files to remove (unchanged template copies)"),
        ("preserve", f"framework files you edited (moved to {LEGACY_DIR}/, not deleted)"),
        ("rewrite", "settings to rewrite (ARC hooks out, plugin in)"),
        ("merge", "instructions to shorten (your own sections carried over)"),
        ("custom", "your own skills and files in framework folders (kept in place)"),
        ("runtime_state", "local runtime state to move into .arc/"),
    ]
    for key, label in labels:
        items = plan[key]
        print(f"{label}: {len(items)}")
        for item in items[:12]:
            print(f"  {item if isinstance(item, str) else ' -> '.join(item)}")
        if len(items) > 12:
            print(f"  ... and {len(items) - 12} more")
    print(f"brain files kept untouched: {len(plan['keep'])}")
    if plan["custom_using_framework"]:
        print("\nThese custom files call ARC's old scripts and need a look after migrating:")
        for path in plan["custom_using_framework"]:
            print(f"  {path}")
    return 0


def cmd_apply(brain: Path, marketplace: dict, install: bool) -> int:
    if git(brain, "status", "--porcelain").strip():
        raise SystemExit("The working tree has uncommitted changes. Commit or sync them first, then rerun.")
    git_dir = Path(git(brain, "rev-parse", "--absolute-git-dir").strip())
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists() or (git_dir / "MERGE_HEAD").exists():
        raise SystemExit("A rebase or merge is in progress. Finish or abort it first.")
    if git(brain, "rev-parse", "--verify", "--quiet", f"refs/heads/{BRANCH}", check=False).strip():
        raise SystemExit(f"Branch {BRANCH} already exists. Run rollback first or delete it.")

    plan = classify(brain)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tag = f"arc-pre-plugin-{stamp}"
    previous = git(brain, "symbolic-ref", "--short", "-q", "HEAD", check=False).strip()
    if not previous:
        raise SystemExit("HEAD is detached. Switch to your branch first.")
    git(brain, "tag", tag)
    git(brain, "switch", "-c", BRANCH)

    for src, dst in plan["runtime_state"]:
        target = brain / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(brain / src), str(target))

    if plan["remove"]:
        git(brain, "rm", "-q", "--", *plan["remove"])
    for path in plan["preserve"]:
        dest = Path(LEGACY_DIR) / path
        (brain / dest).parent.mkdir(parents=True, exist_ok=True)
        git(brain, "mv", path, str(dest))
    if plan["preserve"]:
        (brain / LEGACY_DIR / "README.md").write_text(
            "# Edited ARC framework files\n\n"
            "These are framework files from before the ARC plugin that you had edited.\n"
            "The plugin now provides these files, so the copies here are no longer used.\n"
            "They are kept so none of your changes are lost. Compare them with the\n"
            "plugin's versions, carry over anything you still want (for example as a\n"
            "skill of your own in .claude/skills/), then delete this folder.\n",
            encoding="utf-8",
        )

    rewrite_claude_settings(brain, marketplace)
    if ".codex/hooks.json" in plan["rewrite"] and rewrite_codex_hooks(brain):
        git(brain, "rm", "-q", "--", ".codex/hooks.json")

    carried: dict[str, int] = {}
    for path in MERGE_FILES:
        if (brain / path).exists():
            extra = founder_sections(brain, path)
            carried[path] = len(extra)
            (brain / path).write_text(brain_instructions(extra), encoding="utf-8")

    arc = brain / ".arc"
    arc.mkdir(exist_ok=True)
    (arc / ".gitignore").write_text("*\n!.gitignore\n!brain.json\n", encoding="utf-8")
    (arc / "brain.json").write_text(json.dumps({
        "schema": 1,
        "plugin": PLUGIN_ID,
        "migrated_from": tag,
    }, indent=2) + "\n", encoding="utf-8")

    git(brain, "add", "-A")
    git(brain, "commit", "-q", "-m", "arc: move the framework into the ARC plugin")
    commit = git(brain, "rev-parse", "HEAD").strip()

    state = arc / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / "migration.json").write_text(json.dumps({
        "tag": tag, "branch": BRANCH, "previous_branch": previous, "commit": commit,
        "runtime_state": plan["runtime_state"], "time": stamp,
    }, indent=2) + "\n", encoding="utf-8")

    print(f"Migrated on branch {BRANCH} (commit {commit[:12]}). Backup tag: {tag}.")
    print(f"Removed {len(plan['remove'])} framework files, preserved {len(plan['preserve'])} "
          f"edited ones in {LEGACY_DIR}/, kept {len(plan['custom'])} of your own.")
    for path, count in sorted(carried.items()):
        print(f"{path}: {count} of your own sections carried over.")

    location = marketplace.get("path") or marketplace.get("repo") or marketplace.get("url", "")
    if marketplace.get("ref"):
        location += f"#{marketplace['ref']}"
    commands = [
        ["claude", "plugin", "install", "arc", "--marketplace", location, "--scope", "project"],
    ]
    if install and shutil.which("claude"):
        for command in commands:
            proc = subprocess.run(command, cwd=brain, capture_output=True, text=True)
            print(("ok: " if proc.returncode == 0 else "failed: ") + " ".join(command))
            if proc.returncode:
                print(proc.stderr.strip() or proc.stdout.strip())
    else:
        print("Install the plugin for this brain:\n  " + " ".join(commands[0]))
    print(f"\nNext: review the branch, then merge it into {previous} (personal mode) "
          "or open a PR (company mode). To undo: migrate.py rollback")
    return 0


def cmd_rollback(brain: Path) -> int:
    record_path = brain / ".arc" / "state" / "migration.json"
    if not record_path.exists():
        raise SystemExit("No migration record found in .arc/state/migration.json.")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    commit, previous, branch = record["commit"], record["previous_branch"], record["branch"]
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, previous], cwd=brain
    ).returncode == 0
    if git(brain, "status", "--porcelain").strip():
        raise SystemExit("The working tree has uncommitted changes. Commit or stash them first.")
    if merged:
        git(brain, "switch", previous)
        git(brain, "revert", "--no-edit", commit)
        print(f"Reverted the migration commit on {previous} with a new commit.")
    else:
        git(brain, "switch", previous)
        git(brain, "branch", "-D", branch)
        print(f"Switched back to {previous} and deleted {branch}. {previous} was never changed.")
    for src, dst in record.get("runtime_state", []):
        if (brain / dst).is_file() and not (brain / src).exists():
            (brain / src).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(brain / dst), str(brain / src))
    record_path.rename(record_path.with_name(f"migration-rolled-back-{record['time']}.json"))
    # The pre-plugin layout doesn't know .arc/. Ignore the whole folder so the
    # old session-end hook (git add -A) never commits what is left in it.
    (brain / ".arc" / ".gitignore").write_text("*\n", encoding="utf-8")
    print(f"The backup tag {record['tag']} stays until you delete it.")
    if shutil.which("claude"):
        print("If the plugin was installed for this brain: claude plugin uninstall arc@arc-starter --scope project")
    return 0


def cmd_manifest(repo: Path, ref: str, out: Path) -> int:
    """Every blob the template ever shipped, per path (framework and instructions)."""
    raw = git(repo, "log", ref, "--format=", "--raw", "--no-abbrev", "--no-renames")
    paths: dict[str, set[str]] = {}
    for line in raw.splitlines():
        if not line.startswith(":"):
            continue
        meta, path = line.split("\t", 1)
        new_blob = meta.split()[3]
        if set(new_blob) != {"0"}:
            paths.setdefault(path, set()).add(new_blob)
    keep = lambda p: (p in FRAMEWORK_FILES or p in MERGE_FILES or p in REWRITE_FILES
                      or p.startswith(FRAMEWORK_PREFIXES))
    data = {
        "generated_from": f"{ref} @ {git(repo, 'rev-parse', ref).strip()}",
        "paths": {p: sorted(b) for p, b in sorted(paths.items()) if keep(p)},
        "section_headings": {
            name: sorted({
                head
                for blob in paths.get(name, ())
                for head in _sections(git(repo, "cat-file", "-p", blob)).keys()
            })
            for name in sorted(MERGE_FILES)
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(data['paths'])} paths")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", nargs="?", default="plan",
                        choices=["plan", "apply", "rollback", "manifest"])
    parser.add_argument("--brain", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--marketplace", default=None,
                        help="Marketplace source: owner/repo or a local path (default kllymx/arc-starter)")
    parser.add_argument("--no-install", action="store_true")
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--ref", default="main")
    parser.add_argument("--out", type=Path, default=MANIFEST)
    args = parser.parse_args(argv)

    if args.command == "manifest":
        if not args.repo:
            parser.error("manifest needs --repo")
        return cmd_manifest(args.repo, args.ref, args.out)

    brain = Path(git(args.brain, "rev-parse", "--show-toplevel").strip())
    if args.command == "plan":
        return cmd_plan(brain, args.json)
    if args.command == "rollback":
        return cmd_rollback(brain)
    marketplace = DEFAULT_MARKETPLACE
    if args.marketplace:
        source = args.marketplace
        if re.match(r"^(https?|ssh)://|^git@", source):
            url, _, ref = source.partition("#")
            marketplace = {"source": "git", "url": url, **({"ref": ref} if ref else {})}
        elif Path(source).expanduser().is_dir():
            marketplace = {"source": "directory", "path": str(Path(source).expanduser().resolve())}
        else:
            repo, _, ref = source.partition("#")
            marketplace = {"source": "github", "repo": repo, **({"ref": ref} if ref else {})}
    return cmd_apply(brain, marketplace, install=not args.no_install)


if __name__ == "__main__":
    raise SystemExit(main())
