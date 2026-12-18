"""
ARC configuration and environment detection.

Reads context/workspace.md to determine which LLM SDK to use,
and provides shared configuration for all scripts.
"""

from __future__ import annotations  # tolerate `str | None` etc. on Python 3.9

import os
import re
from pathlib import Path

# Project root — one level up from scripts/
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Key directories
CONTEXT_DIR = PROJECT_ROOT / "context"
WIKI_DIR = PROJECT_ROOT / "wiki"
CONCEPTS_DIR = WIKI_DIR / "concepts"
CONNECTIONS_DIR = WIKI_DIR / "connections"
DAILY_DIR = PROJECT_ROOT / "daily"
IMPORTS_DIR = PROJECT_ROOT / "imports"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"

# Private tier (company mode) — local-only, never pushed to the shared remote.
# See .gitignore: the whole `private/` tree is excluded from git, so personal
# context stays on the founder's machine and never reaches teammates. It is
# created by /setup (empty) and populated by /upgrade-to-company and /promote.
PRIVATE_DIR = PROJECT_ROOT / "private"
PRIVATE_WIKI_DIR = PRIVATE_DIR / "wiki"
PRIVATE_CONCEPTS_DIR = PRIVATE_WIKI_DIR / "concepts"
PRIVATE_CONNECTIONS_DIR = PRIVATE_WIKI_DIR / "connections"
PRIVATE_QA_DIR = PRIVATE_WIKI_DIR / "qa"
PRIVATE_CONTEXT_DIR = PRIVATE_DIR / "context"
# Company mode: raw session captures (daily logs) stay local too. A daily log is
# a distillation of everything said in a session, so in a shared brain it is
# personal by default, exactly like a new wiki capture. See get_daily_dir().
PRIVATE_DAILY_DIR = PRIVATE_DIR / "daily"

# Key files
WIKI_INDEX = WIKI_DIR / "index.md"
WIKI_LOG = WIKI_DIR / "log.md"
PRIVATE_WIKI_INDEX = PRIVATE_WIKI_DIR / "index.md"
OVERVIEW_FILE = CONTEXT_DIR / "overview.md"
WORKSPACE_FILE = CONTEXT_DIR / "workspace.md"
MEMORY_FILE = CONTEXT_DIR / "memory.md"
# Shared, committed sharing settings (Mode + Sync). Kept separate from the
# per-person workspace.md so the team's shared truth isn't a per-machine file.
SHARING_CONFIG_FILE = CONTEXT_DIR / "sharing.md"
STATE_FILE = SCRIPTS_DIR / "state.json"

# Compilation settings
COMPILE_AFTER_HOUR = 18  # Auto-compile after 6 PM local time
MAX_CONTEXT_CHARS = 20_000  # Max chars to inject at session start
MAX_TRANSCRIPT_CHARS = 15_000  # Max chars to send for summarization
MIN_TURNS_FOR_FLUSH = 3  # Minimum conversation turns before flushing

# LLM settings for background capture (flush). Use model aliases, not dated
# snapshot IDs: Claude Code resolves `sonnet` to the current Sonnet model, so
# capture keeps working when an older snapshot retires (a pinned dated ID stops
# working on its retirement date). Override either one with an env var.
CLAUDE_MODEL = os.environ.get("ARC_CLAUDE_MODEL", "sonnet")
OPENAI_MODEL = os.environ.get("ARC_OPENAI_MODEL", "gpt-6-luna")

# Extra CLI flags for ARC's background Claude calls (capture and compile).
# Safe mode starts Claude Code without the person's own customizations
# (CLAUDE.md files, hooks, plugins, skills, MCP servers) while their login and
# model settings work as usual. Without it, the SDK loads every settings source:
# a capture summary then sees the person's global instructions and can copy
# them into the daily log, and ARC's own hooks fire inside the background call.
CLAUDE_ISOLATION_ARGS: dict[str, str | None] = {"safe-mode": None}

# Which backend and model the last llm_summarize call used, for the health
# record (scripts/health.py) that /doctor reports.
LAST_CALL: dict[str, str] = {}

# The public arc-starter template. Most copies start as a clone of it, so
# `origin` may point here until the founder adds their own remote. Framework
# updates come FROM the template (/update-starter); nothing is ever pushed TO it.
# ARC_TEMPLATE_REPO points this at a fork of the starter, if you maintain one.
TEMPLATE_REPO = os.environ.get("ARC_TEMPLATE_REPO", "kllymx/arc-starter")
TEMPLATE_URL = f"https://github.com/{TEMPLATE_REPO}.git"
CODEX_ENV_VARS = {
    "CODEX_CLI",
    "CODEX_THREAD_ID",
    "CODEX_MANAGED_BY_BUN",
    "CODEX_CI",
}


def _normalize_environment_label(value: str) -> str:
    # "Claude desktop app (Code tab)" -> "claude desktop app"
    normalized = re.sub(r"\s*\([^)]*\)", "", value).strip().lower()
    if normalized in {"claude code", "claude-code", "claude code cli"}:
        return "claude-code"
    # The Claude desktop app (its Code tab and Cowork) runs the same Claude
    # backend, so background capture uses the Claude Agent SDK there too.
    if normalized in {
        "claude desktop",
        "claude desktop app",
        "claude app",
        "desktop",
        "cowork",
        "claude cowork",
        "claude code desktop",
    }:
        return "claude-code"
    if normalized == "cursor":
        return "claude-code"
    if normalized == "codex":
        return "codex"
    return "unknown"


def detect_environment() -> str:
    """
    Detect which AI environment the founder is using.
    Returns: 'claude-code', 'codex', or 'unknown'

    Detection order:
    1. Read context/workspace.md for explicit environment setting
    2. Check environment variables
    3. Check for environment-specific markers when unambiguous
    """
    # 1. Check workspace.md
    if WORKSPACE_FILE.exists():
        content = WORKSPACE_FILE.read_text()
        patterns = [
            r"^\s*-\s*Primary environment:\s*(.+?)\s*$",
            r"^\s*-\s*Environment:\s*(.+?)\s*$",
            r"^\s*Primary environment:\s*(.+?)\s*$",
            r"^\s*Environment:\s*(.+?)\s*$",
        ]
        for pattern in patterns:
            match = re.search(pattern, content, re.MULTILINE)
            if match:
                environment = _normalize_environment_label(match.group(1))
                if environment != "unknown":
                    return environment

    # 2. Check environment variables
    if os.environ.get("ARC_ENVIRONMENT"):
        environment = _normalize_environment_label(os.environ["ARC_ENVIRONMENT"])
        if environment != "unknown":
            return environment
    if os.environ.get("CLAUDE_CODE"):
        return "claude-code"
    if any(os.environ.get(key) for key in CODEX_ENV_VARS):
        return "codex"

    # 3. Check for environment markers when only one integration is present.
    # This repo ships with both .claude and .codex, so marker presence alone
    # is not a reliable signal in a fresh clone.
    has_claude = (PROJECT_ROOT / ".claude").exists()
    has_codex = (PROJECT_ROOT / ".codex").exists()
    if has_claude and not has_codex:
        return "claude-code"
    if has_codex and not has_claude:
        return "codex"

    return "unknown"


def get_mode() -> str:
    """Return the ARC sharing mode: 'personal' (default) or 'company'.

    Personal mode: a single founder's brain. Captured knowledge compiles
    straight into the shared `wiki/`.

    Company mode: a shared/team brain. New auto-captured knowledge compiles
    into the local-only `private/wiki/` first and only reaches the shared
    `wiki/` through a deliberate, reviewed step (/promote or the manifest in
    /upgrade-to-company). This keeps the personal-vs-company privacy boundary
    a fail-closed default rather than something the founder must remember.

    Resolution order:
    1. ARC_MODE environment variable ('personal' | 'company')
    2. context/sharing.md  ('- Mode: company')  — the shared, committed setting
    3. context/workspace.md  — back-compat fallback for older workspaces
    4. default 'personal'
    """
    env = os.environ.get("ARC_MODE", "").strip().lower()
    if env in {"personal", "company"}:
        return env

    value = _read_setting("Mode", SHARING_CONFIG_FILE, WORKSPACE_FILE)
    if value in {"personal", "company"}:
        return value
    return "personal"


def get_sync_strategy() -> str:
    """Return the company-mode sync strategy: 'pr' (default) or 'direct'.

    - 'pr': each person works on a personal branch and merges via pull requests.
      The safe default; nobody pushes shared main directly.
    - 'direct': small trusted teams work on main and `/sync` rebases onto
      origin/main, reconciles, and pushes main directly — no branches/PRs.

    Resolution: ARC_SYNC_STRATEGY env, then context/sharing.md ('- Sync: direct'),
    then context/workspace.md (back-compat), then 'pr'.
    """
    env = os.environ.get("ARC_SYNC_STRATEGY", "").strip().lower()
    if env in {"pr", "direct"}:
        return env

    value = _read_setting("Sync", SHARING_CONFIG_FILE, WORKSPACE_FILE)
    if value in {"pr", "direct"}:
        return value
    return "pr"


def get_daily_dir() -> Path:
    """Where new daily logs (session captures) are written.

    Personal mode: the shared `daily/` folder, as before. Company mode: the
    local-only `private/daily/`, so one person's raw session notes never reach
    teammates through the shared repo. Knowledge still reaches the team the
    reviewed way: compile into `private/wiki/`, then `/promote`.
    """
    return PRIVATE_DAILY_DIR if get_mode() == "company" else DAILY_DIR


def get_daily_dirs() -> list[Path]:
    """Every daily-log folder to read from (shared first, then private)."""
    dirs = [DAILY_DIR]
    if get_mode() == "company":
        dirs.append(PRIVATE_DAILY_DIR)
    return dirs


def daily_log_key(path: Path) -> str:
    """State key for a daily log. Shared `daily/` logs keep their bare file name
    (the key older state.json files already use); private logs are prefixed so a
    shared and a private log for the same date never collide."""
    try:
        if path.resolve().parent == PRIVATE_DAILY_DIR.resolve():
            return f"private/daily/{path.name}"
    except OSError:
        pass
    return path.name


def template_repo_from_url(url: str | None) -> str | None:
    """OWNER/REPO for a github.com remote URL (https, ssh, or scp form)."""
    if not url:
        return None
    match = re.search(
        r"github\.com[:/]+([^/:\s]+/[^/:\s]+?)(?:\.git)?/*$", url.strip(), re.IGNORECASE
    )
    return match.group(1) if match else None


def is_template_url(url: str | None) -> bool:
    """True if `url` points at the public arc-starter template on GitHub."""
    repo = template_repo_from_url(url)
    return bool(repo) and repo.lower() == TEMPLATE_REPO.lower()


def _read_setting(key: str, *files: Path) -> str | None:
    """Read a `- <key>: <value>` line from the first file that has one."""
    pattern = re.compile(
        rf"^\s*-?\s*{re.escape(key)}:\s*([A-Za-z][\w-]*)\s*$",
        re.MULTILINE | re.IGNORECASE,
    )
    for path in files:
        if path.exists():
            match = pattern.search(path.read_text())
            if match:
                return match.group(1).lower()
    return None


def get_user_slug() -> str:
    """Return a filesystem/branch-safe slug identifying this person, used to
    name their personal company-mode branch (`arc/<slug>`).

    Derived from git config: the local-part of user.email, else user.name,
    else 'local'. Lowercased; only [a-z0-9._-] kept. Must stay in lockstep
    with the bash equivalent in hooks/git-push.sh.
    """
    import subprocess

    def _git_config(key: str) -> str:
        try:
            out = subprocess.run(
                ["git", "config", key],
                capture_output=True,
                text=True,
                cwd=str(PROJECT_ROOT),
                timeout=5,
            )
            return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    email = _git_config("user.email")
    # GitHub noreply addresses look like `12345+username@users.noreply.github.com`
    # (or `username@users.noreply.github.com`) — prefer the username. Only special-
    # case noreply so ordinary plus-addressed emails (user+tag@x.com) aren't mangled.
    noreply = re.search(
        r"(?:\d+\+)?([^@+]+)@users\.noreply\.github\.com$", email, re.IGNORECASE
    )
    if noreply:
        raw = noreply.group(1)
    elif "@" in email:
        raw = email.split("@", 1)[0]
    else:
        raw = email
    if not raw:
        raw = _git_config("user.name")

    slug = re.sub(r"[^a-z0-9._-]", "", raw.lower().replace(" ", "-"))
    return slug or "local"


def get_user_branch() -> str:
    """The personal branch this person works on in company mode."""
    return f"arc/{get_user_slug()}"


def get_llm_backend():
    """
    Returns the appropriate LLM backend based on detected environment.

    Returns a dict with:
    - 'type': 'claude' or 'openai'
    - 'model': model identifier string
    """
    env = detect_environment()

    if env == "codex":
        return {"type": "openai", "model": OPENAI_MODEL}
    if env == "claude-code":
        return {"type": "claude", "model": CLAUDE_MODEL}

    # Conservative fallback for local debugging and direct script runs.
    return {"type": "claude", "model": CLAUDE_MODEL}


async def llm_summarize(text: str, system_prompt: str) -> str:
    """
    Send text to the appropriate LLM for summarization.
    Routes to Claude Agent SDK or OpenAI based on environment.
    Falls back to Claude Agent SDK if OpenAI is unavailable.
    """
    backend = get_llm_backend()

    if backend["type"] == "openai":
        try:
            return await _openai_summarize(text, system_prompt, backend["model"])
        except Exception as e:
            # Fallback to Claude Agent SDK if OpenAI API key isn't set
            import logging

            logging.warning("OpenAI capture unavailable (%s); using Claude instead", e)
            return await _claude_summarize(text, system_prompt, CLAUDE_MODEL)
    else:
        return await _claude_summarize(text, system_prompt, backend["model"])


async def _claude_summarize(text: str, system_prompt: str, model: str) -> str:
    """Summarize using Claude Agent SDK."""
    import tempfile
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        ResultMessage,
        TextBlock,
        query,
    )

    messages: list[str] = []
    error = ""
    try:
        async for msg in query(
            prompt=f"{system_prompt}\n\n---\n\n{text}",
            options=ClaudeAgentOptions(
                model=model,
                tools=[],
                max_turns=1,
                cwd=tempfile.gettempdir(),
                extra_args=dict(CLAUDE_ISOLATION_ARGS),
            ),
        ):
            if isinstance(msg, AssistantMessage):
                texts = [b.text for b in msg.content if isinstance(b, TextBlock)]
                # A failed call (expired login, retired model) comes back as an
                # assistant message carrying an error. It must fail the capture,
                # never be saved as a summary.
                if getattr(msg, "error", None):
                    error = error or f"{msg.error}: {' '.join(texts)[:300]}"
                    continue
                messages.extend(texts)
                LAST_CALL.update(backend="claude", model=str(msg.model))
            elif isinstance(msg, ResultMessage) and msg.is_error:
                error = error or str(msg.result or msg.subtype)[:300]
    except Exception:
        if not error:
            raise
    if error:
        raise RuntimeError(error)
    return "\n".join(messages)


async def _openai_summarize(text: str, system_prompt: str, model: str) -> str:
    """Summarize using OpenAI SDK."""
    from openai import AsyncOpenAI

    client = AsyncOpenAI()  # Uses OPENAI_API_KEY env var
    response = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        max_completion_tokens=4096,
    )
    LAST_CALL.update(backend="openai", model=str(response.model or model))
    return response.choices[0].message.content
