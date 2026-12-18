#!/usr/bin/env python3
"""
ARC Wiki Compiler

Reads daily session logs and compiles them into structured wiki articles.
Uses the Claude Agent SDK with full file tools so the agent can directly
read existing articles, create new ones, edit, and update the index.

Can be triggered:
- Automatically by flush.py after each session (with --sync, which commits and
  pushes the result through hooks/git-push.sh)
- Manually via: uv run python scripts/compile.py
- With flags: --all (recompile everything), --file daily/2026-04-11.md (specific file)
"""

from __future__ import annotations

# Recursion prevention: set BEFORE imports that might trigger Claude
import os
os.environ["ARC_HOOK_INVOKED"] = "1"

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import health  # noqa: E402
from scripts.config import (  # noqa: E402
    CLAUDE_ISOLATION_ARGS,
    daily_log_key,
    get_daily_dir,
    get_daily_dirs,
    get_mode,
)

DAILY_DIR = PROJECT_ROOT / "daily"
WIKI_DIR = PROJECT_ROOT / "wiki"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
STATE_FILE = SCRIPTS_DIR / "state.json"
LOG_FILE = SCRIPTS_DIR / "compile.log"

logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [compile] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def file_hash(path: Path) -> str:
    from hashlib import sha256
    return sha256(path.read_bytes()).hexdigest()[:16]


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def list_daily_logs() -> list[Path]:
    """Shared daily logs, plus the local-only private/daily/ logs in company mode."""
    logs: list[Path] = []
    for directory in get_daily_dirs():
        if directory.exists():
            logs.extend(sorted(directory.glob("*.md")))
    return logs


def now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


LOCK_FILE = SCRIPTS_DIR / "compile.lock"
LOCK_TIMEOUT = 300  # 5 minutes — if lock is older, assume stale


def acquire_lock() -> bool:
    """Try to acquire the compile lock. Returns False if another compile is running."""
    import time
    if LOCK_FILE.exists():
        try:
            lock_age = time.time() - LOCK_FILE.stat().st_mtime
            if lock_age < LOCK_TIMEOUT:
                return False  # another compile is running
            # Stale lock — remove it
            logging.info("Removing stale lock (%.0fs old)", lock_age)
        except OSError:
            pass
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_lock():
    """Release the compile lock."""
    LOCK_FILE.unlink(missing_ok=True)


async def compile_daily_log(log_path: Path, state: dict) -> float:
    """Compile a single daily log into knowledge articles.

    The agent gets full file tools and multiple turns to:
    - Read existing wiki articles
    - Create new concept/connection articles
    - Update existing articles with new information
    - Update wiki/index.md
    - Append to wiki/log.md
    - Cross-reference everything with [[wikilinks]]

    Returns the API cost of the compilation.
    """
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        ResultMessage,
        TextBlock,
        query,
    )

    log_content = log_path.read_text(encoding="utf-8")

    mode = get_mode()
    if mode == "company":
        target_wiki = "private/wiki"
        mode_instructions = (
            "## Sharing mode: COMPANY\n\n"
            "This is a shared/company brain. New knowledge is PRIVATE-by-default: it must\n"
            "land in the LOCAL-ONLY `private/wiki/` tier, never directly in the shared\n"
            "`wiki/`. The shared `wiki/` only changes through the founder-reviewed /promote\n"
            "flow, never from automatic compilation.\n\n"
            "- CREATE new concept articles in `private/wiki/concepts/`.\n"
            "- CREATE connection articles in `private/wiki/connections/`.\n"
            "- UPDATE an existing article wherever it already lives (a `private/wiki/`\n"
            "  article if one exists; otherwise create a new `private/wiki/` article —\n"
            "  do NOT edit shared `wiki/` articles during compilation).\n"
            "- Maintain `private/wiki/index.md` and `private/wiki/log.md`.\n"
            "- You MAY read shared `wiki/` articles to avoid duplicates and to cross-link,\n"
            "  but treat them as read-only here.\n\n"
        )
    else:
        target_wiki = "wiki"
        mode_instructions = ""

    prompt = f"""You are a knowledge compiler for an ARC workspace. Your job is to read a daily
conversation log and compile durable knowledge into wiki articles.

{mode_instructions}## Daily Log to Compile

**File:** {log_path.name}

{log_content}

## Your Task

1. Read `{target_wiki}/index.md` to see what articles already exist
2. Read relevant existing articles to understand what's already documented
3. Extract key concepts, decisions, lessons, and connections from the daily log
4. For each piece of durable knowledge:
   - If a relevant article exists: UPDATE it with new information
   - If no article exists: CREATE a new one in `{target_wiki}/concepts/`
   - If the log reveals non-obvious connections between 2+ concepts: CREATE a connection article in `{target_wiki}/connections/`
5. Update `{target_wiki}/index.md` with any new articles
6. Append a timestamped entry to `{target_wiki}/log.md`

## Article Format

Every wiki article must use this format:

```markdown
---
title: [Name]
type: concept | entity | connection | exploration
created: [YYYY-MM-DD]
updated: [YYYY-MM-DD]
source: conversation | setup | import | exploration
tags: [comma-separated]
---

# [Name]

[Content with [[wikilinks]] to related articles]

## Related
- [[Related Article 1]]
- [[Related Article 2]]
```

## Rules
- **NEVER modify files in `daily/` or `private/daily/` — they are immutable inputs. Only write to `{target_wiki}/`.**
- Use [[wikilinks]] throughout — every mention of a concept that has its own article should link to it
- Keep articles atomic — one concept per file
- File names: kebab-case (e.g., `business-model.md`, `sales-process.md`)
- Only compile knowledge worth keeping long-term — skip trivial exchanges
- If the daily log contains nothing NEW worth compiling, just say so and stop
- This daily log may contain sessions that were already compiled earlier today.
  Read existing wiki articles first — if content is already captured, skip it.
  Only compile genuinely new knowledge that isn't already in the wiki.

## Quality Standards
- Every article must link to at least 2 other articles via [[wikilinks]]
- Connection articles must reference 2+ concept articles
- Update the Related section of any article you link TO (bidirectional linking)
"""

    cost = 0.0
    failure = ""
    logging.info("Compiling %s...", log_path.name)

    try:
        async for message in query(
            prompt=prompt,
            options=ClaudeAgentOptions(
                cwd=str(PROJECT_ROOT),
                system_prompt={"type": "preset", "preset": "claude_code"},
                allowed_tools=["Read", "Write", "Edit", "Glob", "Grep"],
                permission_mode="acceptEdits",
                max_turns=30,
                extra_args=dict(CLAUDE_ISOLATION_ARGS),
            ),
        ):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        pass  # agent writes files directly
            elif isinstance(message, ResultMessage):
                cost = message.total_cost_usd or 0.0
                logging.info("Compilation cost: $%.4f", cost)
                if message.is_error:
                    failure = str(message.result or message.subtype)[:300]
    except Exception as e:
        import traceback
        logging.error("Compile error: %s\n%s", e, traceback.format_exc())
        health.record("compile", "error", f"{log_path.name}: {failure or e}")
        return 0.0
    if failure:
        logging.error("Compile error: %s", failure)
        health.record("compile", "error", f"{log_path.name}: {failure}")
        return 0.0

    # Update state
    rel_path = daily_log_key(log_path)
    state.setdefault("ingested", {})[rel_path] = {
        "hash": file_hash(log_path),
        "compiled_at": now_iso(),
        "cost_usd": cost,
    }
    state["total_cost"] = state.get("total_cost", 0.0) + cost
    save_state(state)

    logging.info("Compiled %s successfully.", log_path.name)
    health.record("compile", "ok")
    return cost


def main():
    parser = argparse.ArgumentParser(description="ARC Wiki Compiler")
    parser.add_argument("--all", action="store_true", help="Force recompile all logs")
    parser.add_argument("--file", type=str, help="Compile a specific daily log file")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be compiled")
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Afterwards, commit and push through hooks/git-push.sh (used by the "
        "background capture, which finishes after the session-end push)",
    )
    args = parser.parse_args()
    try:
        run(args)
    finally:
        if args.sync and not args.dry_run:
            sync_after_compile()


def sync_after_compile() -> None:
    """Commit and push the new daily log and wiki pages.

    The session-end hook commits and pushes as the session closes, but capture
    and compile finish later in the background, so their output would wait for
    the next session to end. Running the same hook here keeps all of its guards
    (never the public template, never a PUBLIC origin, company-mode branch rules,
    no .env files)."""
    import subprocess

    hook = PROJECT_ROOT / "hooks" / "git-push.sh"
    if not hook.exists():
        return
    try:
        subprocess.run(
            ["bash", str(hook)],
            cwd=str(PROJECT_ROOT),
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(PROJECT_ROOT)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
        logging.info("Ran git-push.sh after compiling.")
    except (OSError, subprocess.SubprocessError) as e:
        logging.error("git-push.sh after compile failed: %s", e)


def run(args: argparse.Namespace) -> None:
    state = load_state()

    # Determine which files to compile
    if args.file:
        target = Path(args.file)
        if not target.is_absolute():
            target = DAILY_DIR / target.name
        if not target.exists():
            target = get_daily_dir() / Path(args.file).name
        if not target.exists():
            target = PROJECT_ROOT / args.file
        if not target.exists():
            print(f"Error: {args.file} not found")
            sys.exit(1)
        to_compile = [target]
    else:
        all_logs = list_daily_logs()
        if args.all:
            to_compile = all_logs
        else:
            to_compile = []
            for log_path in all_logs:
                rel = daily_log_key(log_path)
                prev = state.get("ingested", {}).get(rel, {})
                if not prev or prev.get("hash") != file_hash(log_path):
                    to_compile.append(log_path)

    if not to_compile:
        logging.info("Nothing to compile — all daily logs are up to date.")
        print("Nothing to compile - all daily logs are up to date.")
        return

    if args.dry_run:
        print(f"[DRY RUN] Files to compile ({len(to_compile)}):")
        for f in to_compile:
            print(f"  - {f.name}")
        return

    # Acquire lock to prevent concurrent compilations
    if not acquire_lock():
        logging.info("Another compilation is running — skipping.")
        print("Another compilation is running — skipping.")
        return

    try:
        logging.info("Compiling %d daily log(s)...", len(to_compile))
        health.record("compile", "started")

        total_cost = 0.0
        for i, log_path in enumerate(to_compile, 1):
            print(f"[{i}/{len(to_compile)}] Compiling {log_path.name}...")
            cost = asyncio.run(compile_daily_log(log_path, state))
            total_cost += cost

        logging.info("Compilation complete. Total cost: $%.2f", total_cost)
        print(f"\nCompilation complete. Total cost: ${total_cost:.2f}")
    finally:
        release_lock()


if __name__ == "__main__":
    main()
