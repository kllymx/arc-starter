#!/usr/bin/env bash
# ARC git auto-pull (plugin SessionStart)
#
# Quietly brings the current branch up to date if everything looks safe.
# Exits 0 silently in any failure case and never blocks the session.
#
# Skipped if:
#   - this isn't a git repo, or there's no origin remote
#   - origin is the public arc-starter template (framework updates arrive
#     through /update-starter, which never touches your wiki; a silent rebase
#     onto the template could conflict with your own edits)
#   - the working tree is dirty (don't risk the founder's work in progress)
#   - HEAD is detached
#   - any git command fails (auth, network, etc.)
#
# Never leaves the repo mid-rebase: a pull that conflicts is aborted, your
# branch stays exactly as it was, and /sync reconciles under supervision.

set +e

# Hooks have no terminal: fail fast instead of waiting on a credential prompt
# until the hook times out.
export GIT_TERMINAL_PROMPT=0

# Plugin layout: this script ships in the plugin; the brain is ARC_BRAIN, which
# the hook dispatcher and the end-of-session worker always set.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
PROJECT_DIR="${ARC_BRAIN:-}"
[ -n "$PROJECT_DIR" ] || exit 0
cd "$PROJECT_DIR" 2>/dev/null || exit 0

# Not a git repo? skip silently
git rev-parse --git-dir >/dev/null 2>&1 || exit 0

# No origin remote? skip silently (founder hasn't connected GitHub)
ORIGIN_URL="$(git remote get-url origin 2>/dev/null)"
[ -n "$ORIGIN_URL" ] || exit 0

LOG_DIR="$PROJECT_DIR/.arc/logs"
mkdir -p "$LOG_DIR" 2>/dev/null
LOG="$LOG_DIR/sync.log"

# True if the URL is the public arc-starter template: the Python config says
# so (it honors ARC_TEMPLATE_REPO), or the URL is the canonical template. Either
# one is enough, so a missing python3 or an older config_get.py fails safe.
arc_is_template() {
  python3 "$SCRIPT_DIR/config_get.py" is-template "$1" >/dev/null 2>&1 && return 0
  printf '%s' "$1" | grep -qiE 'github\.com[:/]+kllymx/arc-starter(\.git)?/*$'
}

if arc_is_template "$ORIGIN_URL"; then
  echo "--- $(date -u +%Y-%m-%dT%H:%M:%SZ) git-pull.sh: origin is the public arc-starter template; not auto-pulling (the plugin updates itself) ---" >>"$LOG" 2>&1
  exit 0
fi

# Company mode? Only FETCH the shared main and never auto-rebase here. The
# SessionStart reminder tells the founder, and /sync does the integrate +
# LLM-assisted /reconcile under human supervision.
# Resolve mode via the Python config (single source of truth), grep fallback.
MODE="$(python3 "$SCRIPT_DIR/config_get.py" mode 2>/dev/null)"
if [ -z "$MODE" ] && grep -Eqi '^\s*-?\s*Mode:\s*company\b' \
    "$PROJECT_DIR/context/sharing.md" "$PROJECT_DIR/context/workspace.md" 2>/dev/null; then
  MODE="company"
fi
if [ "$MODE" = "company" ]; then
  git fetch origin main >>"$LOG" 2>&1 || \
    git fetch origin master >>"$LOG" 2>&1 || true
  exit 0
fi

# Personal mode: safe to fast-forward the current branch.
# Working tree dirty? skip and don't risk in-progress work.
if [ -n "$(git status --porcelain 2>/dev/null)" ]; then
  exit 0
fi

BRANCH="$(git symbolic-ref --short HEAD 2>/dev/null)"
[ -n "$BRANCH" ] || exit 0

if ! git pull --rebase --autostash origin "$BRANCH" >>"$LOG" 2>&1; then
  if [ -d "$(git rev-parse --git-path rebase-merge 2>/dev/null)" ] || \
     [ -d "$(git rev-parse --git-path rebase-apply 2>/dev/null)" ]; then
    git rebase --abort >>"$LOG" 2>&1
    echo "[arc] pull of '$BRANCH' conflicted; rebase aborted, branch left as it was. Run /arc:sync to reconcile." >>"$LOG" 2>&1
  fi
fi

exit 0
