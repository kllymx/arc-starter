#!/usr/bin/env python3
"""
GitHub preflight for the company-brain setup.

Gives the agent a clean, deterministic read of what it can automate via `gh`
before it guides the founder through creating the shared repo. Crucially:
`gh` CANNOT create an organization (there is no `gh org create`, and org
creation is not in the public API for normal accounts) — that one step is a
browser action. Everything after (repo create, invites, remote, push, PR) is
scriptable, so this report tells the agent which path and fallback to take.

It also reports how the copy relates to the public arc-starter template. Most
founders cloned the template, so `origin` often IS the template. Three small,
explicit actions handle that safely (local git config only, no network):

    --template-remote          print the remote to fetch framework updates from,
                               adding a fetch-only `upstream` if none exists
    --free-origin              free the `origin` name before creating your own
                               private repo (personal backup or company brain):
                               a template origin becomes `upstream`
                               (fetch-only), so /update-starter keeps working
                               and nothing can be pushed to the template
    --snapshot-main            replace local `main` with a single commit of the
                               current shareable tree, so the company repo never
                               receives personal-mode history; the old history
                               stays on a local-only archive branch

Stdlib + gh/git subprocess only. The report never throws: any probe failure
becomes a False/None field. Run: `uv run python scripts/github_status.py`
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.config import TEMPLATE_REPO, TEMPLATE_URL, is_template_url  # noqa: E402

ORG_CREATE_URL = "https://github.com/account/organizations/new"
# Push URL given to the template remote so `git push upstream` fails locally
# with a readable message instead of ever reaching the public template.
NO_PUSH_URL = "no-push-arc-starter-template-is-read-only"
SNAPSHOT_MESSAGE = "Company brain: shared starting point"


def _run(args: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        out = subprocess.run(
            args, capture_output=True, text=True, timeout=15, cwd=str(cwd or PROJECT_ROOT)
        )
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return out.returncode, out.stdout


def _git(*args: str) -> tuple[int, str]:
    return _run(["git", *args])


def _remotes() -> dict[str, dict[str, str]]:
    """{name: {"fetch": url, "push": url}} from `git remote -v`."""
    code, out = _git("remote", "-v")
    remotes: dict[str, dict[str, str]] = {}
    if code != 0:
        return remotes
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] in ("(fetch)", "(push)"):
            remotes.setdefault(parts[0], {})[parts[2].strip("()")] = parts[1]
    return remotes


def _template_remote_name(remotes: dict[str, dict[str, str]]) -> str | None:
    """The remote that points at the template, preferring `upstream`."""
    names = sorted(remotes, key=lambda n: (n != "upstream", n != "origin", n))
    for name in names:
        if is_template_url(remotes[name].get("fetch")):
            return name
    return None


def _user_and_scopes() -> tuple[str | None, list[str]]:
    """Return (login, oauth_scopes, scopes_known) from one authenticated call.

    `scopes_known` is False when no `x-oauth-scopes` header was present — which is
    the case for fine-grained PATs and GitHub App tokens. Those don't expose
    scopes, so an empty list must NOT be read as "no permissions".
    """
    code, out = _run(["gh", "api", "-i", "user"])
    if code != 0 or not out:
        return None, [], False

    # Split headers from JSON body.
    sep = "\r\n\r\n" if "\r\n\r\n" in out else "\n\n"
    head, _, body = out.partition(sep)

    scopes: list[str] = []
    scopes_known = False
    for line in head.splitlines():
        if line.lower().startswith("x-oauth-scopes:"):
            scopes_known = True
            raw = line.split(":", 1)[1]
            scopes = [s.strip() for s in raw.split(",") if s.strip()]
            break

    login = None
    try:
        login = json.loads(body).get("login")
    except (json.JSONDecodeError, AttributeError):
        pass
    return login, scopes, scopes_known


def _orgs() -> list[str]:
    code, out = _run(["gh", "api", "user/orgs", "--jq", ".[].login"])
    if code != 0:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def _origin() -> str | None:
    return _remotes().get("origin", {}).get("fetch")


def _origin_owner_repo() -> str | None:
    """Parse OWNER/REPO from the origin URL (https or ssh form)."""
    url = _origin()
    if not url:
        return None
    match = re.search(r"[:/]([^/:]+/[^/:]+?)(?:\.git)?/?$", url)
    return match.group(1) if match else None


def _origin_visibility() -> str | None:
    # Pin the check to ORIGIN's owner/repo. `gh repo view` with no arg uses gh's
    # default repo, which in a fork setup (origin = company repo, upstream =
    # public arc-starter) can resolve to the wrong, public repo.
    target = _origin_owner_repo()
    args = ["gh", "repo", "view"]
    if target:
        args.append(target)
    args += ["--json", "visibility", "--jq", ".visibility"]
    code, out = _run(args)
    return out.strip() if code == 0 and out.strip() else None


def _template_status() -> dict:
    remotes = _remotes()
    template = _template_remote_name(remotes)
    origin = remotes.get("origin", {}).get("fetch")
    return {
        "remotes": remotes,
        "origin_is_template": is_template_url(origin),
        "template_repo": TEMPLATE_REPO,
        "template_remote": template,
        "template_push_disabled": bool(template)
        and remotes[template].get("push") == NO_PUSH_URL,
    }


def collect() -> dict:
    installed = shutil.which("gh") is not None
    if not installed:
        return {
            "gh_installed": False,
            "authenticated": False,
            "login": None,
            "scopes": [],
            "scopes_known": False,
            "can_create_repo": False,
            "can_admin_org": False,
            "orgs": [],
            "origin": _origin(),
            "origin_visibility": None,
            **_template_status(),
        }

    code, _ = _run(["gh", "auth", "status"])
    authenticated = code == 0
    login, scopes, scopes_known = (
        _user_and_scopes() if authenticated else (None, [], False)
    )

    # When scopes are known (classic OAuth), report capability precisely. When
    # they aren't (fine-grained PAT / GitHub App), report None = "unknown" rather
    # than False, so the upgrade flow attempts the action instead of wrongly
    # telling the user they can't.
    can_create_repo = ("repo" in scopes) if scopes_known else (None if authenticated else False)
    can_admin_org = ("admin:org" in scopes) if scopes_known else (None if authenticated else False)

    return {
        "gh_installed": True,
        "authenticated": authenticated,
        "login": login,
        "scopes": scopes,
        "scopes_known": scopes_known,
        "can_create_repo": can_create_repo,
        "can_admin_org": can_admin_org,
        "orgs": _orgs() if authenticated else [],
        "origin": _origin(),
        "origin_visibility": _origin_visibility(),
        **_template_status(),
    }


def _template_lines(status: dict) -> list[str]:
    lines: list[str] = []
    template = status.get("template_remote")
    if status.get("origin_is_template"):
        lines.append(
            f"- `origin` is the public template {status.get('template_repo')} (read-only "
            "for you). Before creating your own private repo, run "
            "`uv run python scripts/github_status.py --free-origin`: it keeps the "
            "template as a fetch-only `upstream` for /update-starter and frees the "
            "`origin` name. Never push the brain to the template."
        )
    elif template:
        disabled = "yes" if status.get("template_push_disabled") else "no"
        lines.append(
            f"- Template remote for /update-starter: `{template}` "
            f"(pushes disabled: {disabled})."
        )
    else:
        lines.append(
            "- No template remote yet. /update-starter adds a fetch-only `upstream` "
            "the first time it runs."
        )
    return lines


def render(status: dict) -> str:
    lines = ["# GitHub preflight", ""]
    if not status["gh_installed"]:
        lines.append("- `gh` CLI: NOT installed. Install it (https://cli.github.com) or")
        lines.append("  fall back to manual git remote setup in the browser.")
        if status["origin"]:
            lines.append(f"- origin: `{status['origin']}`")
        lines.extend(_template_lines(status))
        return "\n".join(lines)

    if not status["authenticated"]:
        lines.append("- `gh` installed but NOT authenticated. Run `gh auth login` first.")
        lines.extend(_template_lines(status))
        return "\n".join(lines)

    lines.append(f"- Authenticated as **{status['login']}**.")
    if not status.get("scopes_known", True):
        lines.append(
            "- Token scopes unavailable (fine-grained PAT or GitHub App) — I'll "
            "attempt repo creation and org invites and fall back (repo "
            "collaborators / web UI) only if GitHub actually refuses."
        )
    else:
        lines.append(
            f"- Can create repos (repo scope): {'yes' if status['can_create_repo'] else 'no'}."
        )
        lines.append(
            "- Can invite ORG members via API (admin:org scope): "
            + ("yes" if status["can_admin_org"] else "no — use repo collaborators, the "
               "web UI, or `gh auth refresh -s admin:org`.")
        )
    if status["orgs"]:
        lines.append(f"- Existing orgs you belong to: {', '.join(status['orgs'])}.")
    else:
        lines.append(
            "- No orgs found. Creating one is a browser step (gh cannot): "
            + ORG_CREATE_URL
        )
    if status["origin"]:
        vis = status["origin_visibility"] or "unknown"
        lines.append(f"- Current origin: `{status['origin']}` (visibility: {vis}).")
    else:
        lines.append("- No `origin` remote yet.")
    lines.extend(_template_lines(status))
    return "\n".join(lines)


def _disable_push(name: str) -> None:
    _git("remote", "set-url", "--push", name, NO_PUSH_URL)


def ensure_template_remote() -> dict:
    """Return the remote to fetch framework updates from, creating `upstream`
    (fetch-only) when no remote points at the template. A template remote named
    `upstream` always gets pushes disabled. An `origin` that is the template is
    reported as-is (the hooks already refuse to push or pull it)."""
    if _git("rev-parse", "--git-dir")[0] != 0:
        return {"ok": False, "error": "not a git repository"}
    remotes = _remotes()
    name = _template_remote_name(remotes)
    actions: list[str] = []
    if name is None:
        if "upstream" in remotes:
            return {
                "ok": False,
                "error": (
                    f"a remote named `upstream` exists but points at "
                    f"{remotes['upstream'].get('fetch')}, not {TEMPLATE_REPO}. "
                    "Rename it, then rerun."
                ),
            }
        code, _ = _git("remote", "add", "upstream", TEMPLATE_URL)
        if code != 0:
            return {"ok": False, "error": "git remote add upstream failed"}
        actions.append(f"added fetch-only remote `upstream` -> {TEMPLATE_URL}")
        name = "upstream"
    if name == "upstream" and _remotes()["upstream"].get("push") != NO_PUSH_URL:
        _disable_push("upstream")
        actions.append("disabled pushes to `upstream`")
    return {"ok": True, "remote": name, "actions": actions}


def free_origin(rename_origin_to: str | None = None) -> dict:
    """Free the `origin` name for a new private repo (personal or company).

    - origin is the template: rename it to `upstream` (or drop it when an
      `upstream` template remote already exists).
    - origin is something else (an old personal backup repo): rename it only when
      the caller says so with `rename_origin_to`; otherwise report and stop.
    - Always leave a fetch-only `upstream` template remote with pushes disabled.
    """
    if _git("rev-parse", "--git-dir")[0] != 0:
        return {"ok": False, "error": "not a git repository"}
    remotes = _remotes()
    actions: list[str] = []
    origin = remotes.get("origin", {}).get("fetch")
    if origin and is_template_url(origin):
        upstream = remotes.get("upstream", {}).get("fetch")
        if upstream and is_template_url(upstream):
            _git("remote", "remove", "origin")
            actions.append("removed `origin` (it duplicated the `upstream` template remote)")
        elif upstream:
            return {
                "ok": False,
                "error": (
                    f"`upstream` already points at {upstream}, so the template origin "
                    "can't be renamed to it. Rename that remote first, then rerun."
                ),
            }
        else:
            code, _ = _git("remote", "rename", "origin", "upstream")
            if code != 0:
                return {"ok": False, "error": "git remote rename origin upstream failed"}
            actions.append("renamed `origin` (the public template) to `upstream`")
    elif origin:
        if not rename_origin_to:
            return {
                "ok": False,
                "error": (
                    f"`origin` points at {origin}, which is not the template. If it is "
                    "your old personal backup repo, rerun with --rename-origin-to personal. "
                    "If it is already the new company repo, there is nothing to do."
                ),
            }
        if rename_origin_to in remotes:
            return {"ok": False, "error": f"a remote named `{rename_origin_to}` already exists"}
        code, _ = _git("remote", "rename", "origin", rename_origin_to)
        if code != 0:
            return {"ok": False, "error": f"git remote rename origin {rename_origin_to} failed"}
        actions.append(f"renamed `origin` to `{rename_origin_to}` (kept, never pushed by ARC)")
    ensured = ensure_template_remote()
    if not ensured.get("ok"):
        return ensured
    actions.extend(ensured["actions"])
    return {"ok": True, "actions": actions, "remotes": _remotes()}


def _is_secret_path(path: str) -> bool:
    name = Path(path).name
    return (name == ".env" or name.startswith(".env.")) and name != ".env.example"


def snapshot_main() -> dict:
    """Replace local `main` with ONE commit of the current shareable tree.

    Personal mode auto-commits every session, so the personal history holds old
    copies of notes that the upgrade classification later moves into private/.
    Pushing that history would publish them. The company repo therefore starts
    from a single snapshot commit. The previous history is kept on a local-only
    branch `arc-personal-history-<date>` that ARC never pushes.
    """
    if _git("rev-parse", "--git-dir")[0] != 0:
        return {"ok": False, "error": "not a git repository"}
    code, branch = _git("symbolic-ref", "--short", "HEAD")
    branch = branch.strip()
    if code != 0 or branch not in ("main", "master"):
        return {"ok": False, "error": f"switch to main first (current: {branch or 'detached HEAD'})"}
    if _git("ls-files", "--", "private")[1].strip():
        return {
            "ok": False,
            "error": "files under private/ are tracked. Run `git rm -r --cached private` first.",
        }
    probe = PROJECT_ROOT / "private" / ".arc-ignore-probe"
    if _git("check-ignore", "-q", "--no-index", str(probe.relative_to(PROJECT_ROOT)))[0] != 0:
        return {"ok": False, "error": "private/ is not gitignored. Add `private/` to .gitignore first."}

    archive = f"arc-personal-history-{date.today():%Y%m%d}"
    if _git("rev-parse", "--verify", "--quiet", f"refs/heads/{archive}")[0] == 0:
        return {"ok": False, "error": f"branch {archive} already exists; snapshot already taken today?"}
    temp = "arc-company-snapshot"
    if _git("checkout", "--orphan", temp)[0] != 0:
        return {"ok": False, "error": "git checkout --orphan failed"}
    _git("add", "-A")

    def _rollback(error: str, **extra) -> dict:
        _git("symbolic-ref", "HEAD", f"refs/heads/{branch}")
        _git("reset", "-q")
        return {"ok": False, "error": error, **extra}

    staged = _git("diff", "--cached", "--name-only")[1].splitlines()
    blocked_private = [p for p in staged if p.startswith("private/")]
    blocked_secrets = [p for p in staged if _is_secret_path(p)]
    if blocked_private or blocked_secrets:
        return _rollback(
            "refusing to snapshot private or secret files; nothing changed",
            tracked_private_files=blocked_private,
            tracked_secret_files=blocked_secrets,
        )
    if _git("commit", "-q", "-m", SNAPSHOT_MESSAGE)[0] != 0:
        return _rollback("commit failed (is git user.name/user.email set?); nothing changed")
    _git("branch", "-m", branch, archive)
    _git("branch", "--unset-upstream", archive)
    _git("branch", "-m", temp, branch)
    count = _git("rev-list", "--count", "HEAD")[1].strip()
    tracked = _git("ls-tree", "-r", "--name-only", "HEAD")[1].splitlines()
    tracked_private = [p for p in tracked if p.startswith("private/")]
    tracked_secrets = [p for p in tracked if _is_secret_path(p)]
    return {
        "ok": count == "1" and not tracked_private and not tracked_secrets,
        "branch": branch,
        "commits_on_branch": count,
        "archive_branch": archive,
        "tracked_private_files": tracked_private,
        "tracked_secret_files": tracked_secrets,
    }


def _print_result(result: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(result, indent=2))
    elif result.get("ok"):
        for action in result.get("actions", []):
            print(f"- {action}")
        for key in ("remote", "branch", "commits_on_branch", "archive_branch"):
            if key in result:
                print(f"{key}: {result[key]}")
        if not result.get("actions") and "remote" not in result and "branch" not in result:
            print("Nothing to change.")
    else:
        print(f"ERROR: {result.get('error', 'check failed')}", file=sys.stderr)
        for key in ("tracked_private_files", "tracked_secret_files"):
            if result.get(key):
                print(f"{key}: {result[key]}", file=sys.stderr)
    return 0 if result.get("ok") else 1


def main() -> int:
    args = sys.argv[1:]
    as_json = "--json" in args
    if "--template-remote" in args:
        result = ensure_template_remote()
        if result.get("ok") and not as_json:
            for action in result["actions"]:
                print(f"# {action}", file=sys.stderr)
            print(result["remote"])
            return 0
        return _print_result(result, as_json)
    if "--free-origin" in args:
        rename_to = None
        if "--rename-origin-to" in args:
            idx = args.index("--rename-origin-to")
            rename_to = args[idx + 1] if idx + 1 < len(args) else None
        return _print_result(free_origin(rename_to), as_json)
    if "--snapshot-main" in args:
        return _print_result(snapshot_main(), as_json)

    status = collect()
    if as_json:
        print(json.dumps(status, indent=2))
    else:
        print(render(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
