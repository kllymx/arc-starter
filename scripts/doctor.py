#!/usr/bin/env python3
"""
/doctor: is ARC healthy on this computer?

Checks, in order:
  hooks     the Claude Code and Codex hook wiring, uv, and when the hooks last ran
  trust     whether Claude Code and Codex trust this folder (hooks only run then)
  capture   the last successful session capture and recent failures
  compile   the last successful wiki compile and recent failures
  model     whether the configured capture model resolves (one tiny live call)
  sync      branch, uncommitted and unpushed work, and the PR in company mode
  remote    origin must be a private repo, never the public template
  env       .env must be gitignored and never tracked
  version   this copy's starter version against the template

Usage:
    uv run python scripts/doctor.py            # full check (uses the network)
    uv run python scripts/doctor.py --offline  # no fetch, no gh, no model call
    uv run python scripts/doctor.py --json

Exit code 1 when any check fails. Stdlib + git/gh/uv subprocesses; runs under
plain python3 too (the model check then goes through `uv run`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import health  # noqa: E402
from scripts import config  # noqa: E402

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
LABELS = {OK: "ok  ", WARN: "warn", FAIL: "FAIL", INFO: "info"}
PINNED_MODEL = re.compile(r"\d{8}$")
CHANGELOG_HEADING = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\] (.+?)\s*$", re.MULTILINE)
LOG_ERROR = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ERROR \[[^\]]+\] (.*)$")
ENV_FILE = re.compile(r"(^|/)\.env(\.[^/]*)?$")

CLAUDE_HOOKS = {
    "SessionStart": ("hooks/git-pull.sh", "hooks/session-start.sh"),
    "SessionEnd": ("hooks/session-end-wrapper.sh", "hooks/git-push.sh"),
    "PreCompact": ("hooks/pre-compact-wrapper.sh",),
}
CODEX_HOOKS = {
    "SessionStart": ("hooks/git-pull.sh", "hooks/session-start.sh"),
    "SessionEnd": ("hooks/session-end-wrapper.sh",),
    "PreCompact": ("hooks/pre-compact-wrapper.sh",),
}


@dataclass
class Check:
    name: str
    status: str
    summary: str
    fix: str = ""
    details: list[str] = field(default_factory=list)


def _run(args: list[str], root: Path, timeout: int = 20) -> tuple[int, str]:
    try:
        out = subprocess.run(args, cwd=str(root), capture_output=True, text=True,
                             timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return out.returncode, out.stdout.strip()


def _git(root: Path, *args: str, timeout: int = 20) -> tuple[int, str]:
    return _run(["git", *args], root, timeout)


def _ago(when: datetime | None) -> str:
    return health._ago(when, health._now()) if when else "never"


def _hook_commands(settings: dict) -> dict[str, str]:
    joined: dict[str, str] = {}
    for event, entries in (settings.get("hooks") or {}).items():
        commands = [h.get("command", "") for e in entries or [] for h in e.get("hooks", [])]
        joined[event] = "\n".join(commands)
    return joined


def _missing_hooks(path: Path, wanted: dict[str, tuple[str, ...]]) -> list[str] | None:
    """Hook scripts the config doesn't run, or None if the file is missing or broken."""
    try:
        commands = _hook_commands(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return None
    return [f"{event}: {script}" for event, scripts in wanted.items()
            for script in scripts if script not in commands.get(event, "")]


# --- checks -------------------------------------------------------------------


def check_hooks(root: Path, data: dict) -> Check:
    problems: list[str] = []
    claude = _missing_hooks(root / ".claude" / "settings.json", CLAUDE_HOOKS)
    if claude is None:
        problems.append(".claude/settings.json is missing or not valid JSON")
    elif claude:
        problems.append("Claude Code hooks missing: " + ", ".join(claude))
    codex = _missing_hooks(root / ".codex" / "hooks.json", CODEX_HOOKS)
    if codex is None:
        problems.append(".codex/hooks.json is missing or not valid JSON")
    elif codex:
        problems.append("Codex hooks missing: " + ", ".join(codex))
    codex_cfg = root / ".codex" / "config.toml"
    if codex_cfg.exists() and re.search(r"^\s*hooks\s*=\s*false", codex_cfg.read_text(), re.M):
        problems.append(".codex/config.toml turns hooks off")
    scripts = {s for group in (CLAUDE_HOOKS, CODEX_HOOKS) for v in group.values() for s in v}
    problems += [f"{s} is missing" for s in sorted(scripts) if not (root / s).exists()]

    details = []
    start = (data.get("session_start") or {})
    end = (data.get("session_end") or {})
    if start.get("last"):
        details.append(f"SessionStart hook last ran {_ago(health._parse(start['last']))}"
                       f" ({start.get('harness', 'unknown')})")
    if end.get("last"):
        details.append(f"SessionEnd hook last ran {_ago(health._parse(end['last']))}"
                       f" ({end.get('harness', 'unknown')})")
    if not shutil.which("uv"):
        problems.append("uv is not installed, so session capture is switched off")
    elif not (root / ".venv").exists():
        problems.append("the Python environment isn't installed (.venv is missing)")

    if problems:
        return Check("hooks", FAIL, problems[0],
                     "Run `bash setup.sh` (or setup.ps1 on Windows); if a hook file is "
                     "missing, say \"update arc-starter\" to restore it.",
                     problems[1:] + details)
    if not start.get("last"):
        return Check("hooks", INFO, "Hooks are installed; none has reported running yet",
                     "Start a new session in this folder, then check again.", details)
    return Check("hooks", OK, "Claude Code and Codex hooks are installed", details=details)


def _claude_trust(root: Path) -> bool | None:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    path = Path(base) / ".claude.json" if base else Path.home() / ".claude.json"
    try:
        projects = json.loads(path.read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        return None
    for folder in (root, *root.parents):
        entry = projects.get(str(folder))
        if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted"):
            return True
    return False


def _codex_trust(root: Path) -> tuple[bool | None, int]:
    """(project trusted, number of reviewed ARC hooks); None when Codex isn't set up."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    path = home / "config.toml"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None, 0
    try:
        import tomllib

        cfg = tomllib.loads(text)
        projects = cfg.get("projects") or {}
        trusted = any((projects.get(str(f)) or {}).get("trust_level") == "trusted"
                      for f in (root, *root.parents))
        states = (cfg.get("hooks") or {}).get("state") or {}
        hooks_file = str(root / ".codex" / "hooks.json")
        reviewed = sum(1 for key, value in states.items()
                       if key.startswith(hooks_file + ":") and isinstance(value, dict)
                       and value.get("trusted_hash"))
        return trusted, reviewed
    except Exception:  # noqa: BLE001 - tomllib missing (Python < 3.11) or bad TOML
        trusted = any(re.search(r'\[projects\."' + re.escape(str(f)) +
                                r'"\]\s*\n\s*trust_level\s*=\s*"trusted"', text)
                      for f in (root, *root.parents))
        reviewed = text.count(f'"{root / ".codex" / "hooks.json"}:')
        return trusted, reviewed


def check_trust(root: Path, data: dict) -> Check:
    start = data.get("session_start") or {}
    ran = {start.get("harness")} if start.get("last") else set()
    details: list[str] = []
    status, summary, fix = OK, "", ""

    claude = _claude_trust(root)
    if claude:
        details.append("Claude Code: this folder is trusted")
    elif "claude-code" in ran:
        details.append("Claude Code: hooks have run here, so the folder is trusted")
    elif claude is False:
        status, summary = WARN, "Claude Code hasn't recorded trust for this folder"
        fix = ("Open the folder in Claude Code (or a local session in the desktop app's Code "
               "tab) and accept the trust prompt; hooks don't run until you do.")
    else:
        details.append("Claude Code: no settings found on this computer")

    codex, reviewed = _codex_trust(root)
    if codex is None:
        details.append("Codex: not set up on this computer")
    elif not codex and "codex" not in ran:
        details.append("Codex: this folder isn't trusted (only matters if you use Codex)")
    elif reviewed == 0 and "codex" not in ran:
        details.append("Codex: the ARC hooks haven't been reviewed; open /hooks in Codex and trust them")
        if status == OK:
            status, summary = WARN, "Codex hasn't been told to trust the ARC hooks"
            fix = "In Codex, open /hooks and trust the ARC hooks."
    else:
        details.append(f"Codex: folder trusted, {reviewed} ARC hook(s) reviewed")

    return Check("trust", status, summary or "The folder is trusted", fix, details)


def _log_errors(path: Path, days: int = 14) -> list[tuple[datetime, str]]:
    cutoff = datetime.now() - timedelta(days=days)
    found = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines[-2000:]:
        match = LOG_ERROR.match(line)
        if not match:
            continue
        try:
            when = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if when >= cutoff:
            found.append((when.astimezone(), match.group(2)[:200]))
    return found


def _step_check(name: str, step: str, log: Path, data: dict, root: Path) -> Check:
    entry = data.get(step) or {}
    last_ok = health._parse(entry.get("last_ok"))
    errors = _log_errors(log)
    details = [f"last success: {_ago(last_ok)}"]
    if entry.get("model"):
        details.append(f"model used: {entry['model']} ({entry.get('backend', 'claude')})")
    if errors:
        when, text = errors[-1]
        details.append(f"{len(errors)} error line(s) in {log.relative_to(root)} in 14 days; "
                       f"latest {_ago(when)}: {text}")
    label = "Session capture" if step == "capture" else "The wiki compile"
    found = health.problems(data, last_log=health.last_daily_log(root))
    mine = [p for p in found if p.startswith(label)
            or (step == "capture" and p.startswith("Nothing has been captured"))]
    fix = ("An expired login: run `claude auth login`. A model error: see the model check "
           "below. Details are in scripts/flush.log." if step == "capture" else
           "See scripts/compile.log, then rerun with `uv run python scripts/compile.py`.")
    if mine:
        status = WARN if mine[0].startswith("Nothing has been captured") else FAIL
        return Check(name, status, mine[0], fix, details)
    if not last_ok:
        if step == "capture" and health.last_daily_log(root):
            return Check(name, OK, "Daily logs exist; no capture recorded since the health "
                         "check was added", details=details)
        return Check(name, INFO, f"No {name} recorded yet", details=details)
    return Check(name, OK, f"Last successful {name} {_ago(last_ok)}", details=details)


def check_capture(root: Path, data: dict) -> Check:
    return _step_check("capture", "capture", root / "scripts" / "flush.log", data, root)


def check_compile(root: Path, data: dict) -> Check:
    return _step_check("compile", "compile", root / "scripts" / "compile.log", data, root)


async def _probe_claude(model: str) -> dict:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, query

    result: dict = {"ok": False, "model": None, "error": None}
    try:
        async for msg in query(
            prompt="Reply with the single word OK.",
            options=ClaudeAgentOptions(model=model, tools=[], max_turns=1,
                                       cwd=tempfile.gettempdir(),
                                       extra_args=dict(config.CLAUDE_ISOLATION_ARGS)),
        ):
            if isinstance(msg, AssistantMessage):
                if getattr(msg, "error", None):
                    text = " ".join(getattr(b, "text", "") for b in msg.content)
                    result["error"] = f"{msg.error}: {text[:200]}"
                else:
                    result.update(ok=True, model=msg.model)
            elif isinstance(msg, ResultMessage) and msg.is_error and not result["error"]:
                result["error"] = str(msg.result or msg.subtype)[:200]
    except Exception as e:  # noqa: BLE001
        result["error"] = result["error"] or f"{type(e).__name__}: {str(e)[:200]}"
    if result["error"]:
        result["ok"] = False
    return result


def probe_claude(model: str, root: Path) -> dict:
    try:
        import claude_agent_sdk  # noqa: F401
    except ImportError:
        if not shutil.which("uv"):
            return {"ok": False, "error": "uv is not installed"}
        _, out = _run(["uv", "run", "--directory", str(root), "python",
                          str(root / "scripts" / "doctor.py"), "--probe-model", model], root, 120)
        try:
            return json.loads(out.splitlines()[-1])
        except (ValueError, IndexError):
            return {"ok": False, "error": "the model check could not start (run bash setup.sh)"}
    try:
        return asyncio.run(asyncio.wait_for(_probe_claude(model), 90))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def probe_openai(model: str) -> str:
    try:
        from openai import OpenAI

        OpenAI(timeout=15).models.retrieve(model)
        return "available"
    except Exception as e:  # noqa: BLE001
        return f"not available ({type(e).__name__}: {str(e)[:120]})"


def check_model(root: Path, offline: bool) -> Check:
    backend = config.get_llm_backend()
    model = config.CLAUDE_MODEL
    details = [f"environment: {config.detect_environment()}, capture backend: {backend['type']}"]
    if backend["type"] == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            details.append("OPENAI_API_KEY isn't set, so capture falls back to Claude "
                           f"(`{model}`), which needs a Claude login on this computer")
        elif offline:
            details.append(f"OpenAI model: {config.OPENAI_MODEL} (not checked offline)")
        else:
            details.append(f"OpenAI model {config.OPENAI_MODEL}: {probe_openai(config.OPENAI_MODEL)}")
    if PINNED_MODEL.search(model):
        return Check("model", WARN, f"ARC_CLAUDE_MODEL pins a dated model ({model})",
                     "Dated model IDs stop working when they retire. Remove ARC_CLAUDE_MODEL "
                     "or set it to an alias such as sonnet.", details)
    if offline:
        return Check("model", INFO, f"Capture model `{model}` (not checked offline)",
                     details=details)
    probe = probe_claude(model, root)
    if probe.get("ok"):
        return Check("model", OK, f"`{model}` resolves to {probe.get('model')}", details=details)
    return Check("model", FAIL, f"`{model}` didn't answer: {probe.get('error')}",
                 "If it's a login error, run `claude auth login`. If the model is unknown, "
                 "remove ARC_CLAUDE_MODEL or say \"update arc-starter\".", details)


def _origin_repo(url: str) -> str | None:
    return config.template_repo_from_url(url)


def _gh(root: Path, *args: str) -> tuple[int, str]:
    if not shutil.which("gh"):
        return 127, ""
    return _run(["gh", *args], root, 20)


def check_sync(root: Path, offline: bool) -> Check:
    branch = _git(root, "symbolic-ref", "--short", "HEAD")[1]
    if _git(root, "rev-parse", "--git-dir")[0] != 0:
        return Check("sync", WARN, "This folder isn't a git repository",
                     "Say \"sync\" to set up a private GitHub backup.")
    mode, strategy = config.get_mode(), config.get_sync_strategy()
    details = [f"mode: {mode}" + (f", sync strategy: {strategy}" if mode == "company" else "")]
    details.append(f"branch: {branch or '(detached HEAD)'}")
    dirty = [line for line in _git(root, "status", "--porcelain")[1].splitlines() if line]
    if dirty:
        details.append(f"{len(dirty)} uncommitted change(s) (committed when the session ends)")
    origin_code, origin = _git(root, "remote", "get-url", "origin")
    if origin_code != 0:
        return Check("sync", WARN, "No origin remote, so nothing is backed up",
                     "Say \"sync\" to create a private GitHub repo for this brain.", details)
    if not offline and not config.is_template_url(origin):
        _git(root, "fetch", "--quiet", "origin", timeout=30)
    last_issue = ""
    try:
        for line in (root / ".claude" / "last-sync.log").read_text().splitlines():
            if line.startswith(("[arc]", "[company-mode]")):
                last_issue = line
            elif line.startswith("--- ") and "git-push.sh" in line:
                last_issue = ""
    except OSError:
        pass
    if last_issue:
        details.append(f"last push note: {last_issue}")

    status, summary, fix = OK, "In sync with origin", ""
    ahead = behind = 0
    if branch and _git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}")[0] == 0:
        counts = _git(root, "rev-list", "--left-right", "--count", f"HEAD...origin/{branch}")[1].split()
        if len(counts) == 2:
            ahead, behind = int(counts[0]), int(counts[1])
    elif branch:
        ahead = len(_git(root, "rev-list", "HEAD", "--not", "--remotes=origin")[1].splitlines())
        details.append(f"origin has no '{branch}' branch yet")
    if ahead:
        status, summary = WARN, f"{ahead} commit(s) on {branch} not pushed to origin"
        fix = "Say \"sync\" to push them."
    if behind:
        details.append(f"origin/{branch} has {behind} commit(s) you don't have")
    if mode == "company":
        if strategy == "pr" and branch in ("main", "master"):
            status, summary = WARN, f"You're on shared {branch}; company work goes on {config.get_user_branch()}"
            fix = "Say \"sync\" to move your work to your branch and open a PR."
        elif not offline and branch:
            repo = _origin_repo(origin)
            args = ["pr", "list", "--head", branch, "--state", "open",
                    "--json", "number,url,isDraft,reviewDecision"]
            rc, out = _gh(root, *args, *(["-R", repo] if repo else []))
            if rc == 0:
                prs = json.loads(out or "[]")
                details.append(f"open PR: #{prs[0]['number']} {prs[0]['url']}" if prs
                               else "no open PR for this branch")
            else:
                details.append("PR status unknown (gh missing or not signed in)")
    return Check("sync", status, summary, fix, details)


def check_remote(root: Path, offline: bool) -> Check:
    code, origin = _git(root, "remote", "get-url", "origin")
    if code != 0:
        return Check("remote", WARN, "No origin remote (nothing to check)",
                     "Say \"sync\" to create a private GitHub repo.")
    if config.is_template_url(origin):
        return Check("remote", WARN, "origin is the public arc-starter template",
                     "ARC never pushes there, so your notes live only on this computer. Say "
                     "\"sync\" to move the template to upstream and create your own private repo.")
    repo = _origin_repo(origin)
    if not repo:
        return Check("remote", INFO, "origin isn't a GitHub repo, so its visibility can't be checked",
                     details=[f"origin: {origin}"])
    if offline:
        return Check("remote", INFO, f"origin is {repo} (visibility not checked offline)")
    rc, vis = _gh(root, "repo", "view", repo, "--json", "visibility", "-q", ".visibility")
    if rc != 0 or not vis:
        return Check("remote", WARN, f"Couldn't check whether {repo} is private",
                     "Install the GitHub CLI and run `gh auth login`, then check again.")
    if vis.upper() in ("PRIVATE", "INTERNAL"):
        return Check("remote", OK, f"origin {repo} is {vis.lower()}")
    return Check("remote", FAIL, f"origin {repo} is PUBLIC",
                 f"Make it private: `gh repo edit {repo} --visibility private "
                 "--accept-visibility-change-consequences`. ARC won't push until you do.")


def check_env(root: Path) -> Check:
    if _git(root, "rev-parse", "--git-dir")[0] != 0:
        return Check("env", INFO, "Not a git repository")
    tracked = [p for p in _git(root, "ls-files")[1].splitlines()
               if ENV_FILE.search(p) and not p.endswith(".env.example")]
    if tracked:
        return Check("env", FAIL, f"Secrets file tracked by git: {', '.join(tracked)}",
                     "Run `git rm --cached " + " ".join(tracked) + "`, commit, and rotate any "
                     "keys in it if the repo was ever shared or public.")
    if _git(root, "check-ignore", "-q", "--no-index", ".env")[0] != 0:
        return Check("env", FAIL, ".env isn't gitignored",
                     "Say \"update arc-starter\" (it adds the rule), or add .env to .gitignore.")
    return Check("env", OK, ".env is gitignored and not tracked")


def changelog_entries(text: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in CHANGELOG_HEADING.finditer(text or "")]


def compare_versions(local: str, upstream: str) -> list[tuple[str, str]]:
    """Template CHANGELOG entries this copy doesn't have yet, newest first."""
    have = set(changelog_entries(local))
    return [e for e in changelog_entries(upstream) if e not in have]


def _upstream_changelog(root: Path, offline: bool) -> tuple[str, str]:
    if not offline:
        url = f"https://raw.githubusercontent.com/{config.TEMPLATE_REPO}/main/CHANGELOG.md"
        try:
            with urllib.request.urlopen(url, timeout=8) as resp:  # noqa: S310
                return resp.read().decode("utf-8", errors="replace"), "the template on GitHub"
        except Exception:  # noqa: BLE001
            pass
    for line in _git(root, "remote", "-v")[1].splitlines():
        parts = line.split()
        if len(parts) >= 2 and config.is_template_url(parts[1]):
            code, text = _git(root, "show", f"{parts[0]}/main:CHANGELOG.md")
            if code == 0:
                return text, f"{parts[0]}/main (as of the last fetch)"
    return "", ""


def check_version(root: Path, offline: bool) -> Check:
    try:
        local = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        local = ""
    entries = changelog_entries(local)
    current = f"[{entries[0][0]}] {entries[0][1]}" if entries else "unknown"
    upstream, source = _upstream_changelog(root, offline)
    if not upstream:
        return Check("version", INFO, f"This copy: {current} (template not reachable)")
    missing = compare_versions(local, upstream)
    if not missing:
        return Check("version", OK, f"Up to date with {source}", details=[f"latest: {current}"])
    return Check("version", WARN, f"{len(missing)} template update(s) available",
                 "Say \"update arc-starter\" (/update-starter). It never touches your notes.",
                 [f"[{d}] {t}" for d, t in missing[:5]] + [f"this copy: {current}"])


def run_checks(root: Path = PROJECT_ROOT, offline: bool = False) -> list[Check]:
    data = health.load(root / "scripts" / "health.json")
    return [
        check_hooks(root, data),
        check_trust(root, data),
        check_capture(root, data),
        check_compile(root, data),
        check_model(root, offline),
        check_sync(root, offline),
        check_remote(root, offline),
        check_env(root),
        check_version(root, offline),
    ]


def render(checks: list[Check]) -> str:
    lines = ["ARC health check", ""]
    for c in checks:
        lines.append(f"[{LABELS[c.status]}] {c.name:<8} {c.summary}")
        for d in c.details:
            lines.append(f"{'':16}{d}")
        if c.fix and c.status in (WARN, FAIL):
            lines.append(f"{'':16}Fix: {c.fix}")
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    lines += ["", "ARC is healthy." if not fails and not warns else
              f"{fails} problem(s), {warns} warning(s)."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that ARC is healthy.")
    parser.add_argument("--offline", action="store_true", help="skip network checks")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--probe-model", metavar="MODEL", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.probe_model:
        print(json.dumps(probe_claude(args.probe_model, PROJECT_ROOT)))
        return 0
    checks = run_checks(PROJECT_ROOT, offline=args.offline)
    if args.json:
        print(json.dumps([asdict(c) for c in checks], indent=2))
    else:
        print(render(checks))
    return 1 if any(c.status == FAIL for c in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
