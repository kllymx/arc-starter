#!/bin/bash
# ARC Session Start Hook
#
# Injects lean session context: overview + memory + index navigation +
# recent daily heads. Runs hooks/session-start.py (stdlib only, the same
# selection logic the scripts use) when python3 works; the pure-bash version
# below is the fallback for machines without python3.
# ARC_SESSION_START_IMPL=bash forces the fallback (used by the tests).

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

if [ "${ARC_SESSION_START_IMPL:-python}" != "bash" ] && command -v python3 >/dev/null 2>&1; then
  if py_out="$(python3 "$SCRIPT_DIR/session-start.py" 2>/dev/null)"; then
    [ -n "$py_out" ] && printf '%s\n' "$py_out"
    exit 0
  fi
fi

# Lane-local caps (aligned with scripts/context_select.py)
OVERVIEW_MAX=2000
MEMORY_MAX=2000
INDEX_NAV_MAX=2500
DAILY_LOOKBACK=2
DAILY_EXCERPT_MAX=800
DAILY_ACTIVITY_MAX=1500
INJECT_BUDGET=7000
TRUNCATION_MARKER=$'\n\n[...truncated]'

parts=""

truncate_text() {
  local content="$1"
  local max_chars="$2"
  if [ "${#content}" -le "$max_chars" ]; then
    printf '%s' "$content"
    return
  fi
  printf '%s' "${content:0:$max_chars}"
  printf '\n[...truncated]'
}

is_placeholder_context() {
  local content="$1"
  local kind="$2"

  if [ -z "$(printf '%s' "$content" | tr -d '[:space:]')" ]; then
    return 0
  fi

  if [ "$kind" = "overview" ]; then
    if printf '%s' "$content" | grep -Fqi "Fast one-page summary of the business" \
      && printf '%s' "$content" | grep -Fqi "This file is created during /setup"; then
      return 0
    fi
  fi

  if [ "$kind" = "memory" ]; then
    if printf '%s' "$content" | grep -Fqi "Lightweight preferences, corrections, and facts learned during conversations." \
      && printf '%s' "$content" | grep -Fqi "This file stores two types of information:"; then
      return 0
    fi
  fi

  return 1
}

index_navigation() {
  local index_file="$1"
  local nav=""
  local in_footer=0

  if [ ! -f "$index_file" ]; then
    return
  fi

  if grep -q "No articles yet" "$index_file"; then
    return
  fi

  while IFS= read -r line || [ -n "$line" ]; do
    if printf '%s' "$line" | grep -q '^> \*\*Last updated'; then
      in_footer=1
    fi
    if [ "$in_footer" -eq 1 ]; then
      continue
    fi
    if printf '%s' "$line" | grep -q '^# Wiki Index'; then
      continue
    fi
    if printf '%s' "$line" | grep -q '^>'; then
      continue
    fi
    if printf '%s' "$line" | grep -q '^---'; then
      continue
    fi
    if printf '%s' "$line" | grep -q '^## How to Read'; then
      continue
    fi
    if printf '%s' "$line" | grep -qi '_No articles yet'; then
      continue
    fi
    if printf '%s' "$line" | grep -q '^## \|^\[\[' || printf '%s' "$line" | grep -q '\[\['; then
      nav="${nav}${line}"$'\n'
    fi
  done < "$index_file"

  nav="$(truncate_text "$(printf '%s' "$nav" | sed '/^$/d')" "$INDEX_NAV_MAX")"
  if [ -n "$nav" ]; then
    if [ -f "$PROJECT_ROOT/scripts/wiki_query.py" ]; then
      nav="${nav}"$'\n\n'"Use \`uv run python scripts/wiki_query.py\` to search the wiki and retrieve relevant article excerpts on demand."
    else
      nav="${nav}"$'\n\n'"Read full wiki articles from \`wiki/\` on demand when a topic needs depth — this injection is navigation only."
    fi
    printf '%s' "$nav"
  fi
}

daily_head_excerpt() {
  local file="$1"
  local excerpt=""
  local line
  local started=0

  while IFS= read -r line || [ -n "$line" ]; do
    if [ "$started" -eq 1 ] && printf '%s' "$line" | grep -q '^## '; then
      break
    fi
    if [ -n "$line" ]; then
      started=1
    fi
    excerpt="${excerpt}${line}"$'\n'
    if [ "${#excerpt}" -ge "$DAILY_EXCERPT_MAX" ]; then
      break
    fi
  done < "$file"

  truncate_text "$(printf '%s' "$excerpt" | sed '/^$/d')" "$DAILY_EXCERPT_MAX"
}

recent_activity() {
  local activity=""
  local total=0
  local count=0

  while IFS= read -r file; do
    [ -n "$file" ] || continue
    count=$((count + 1))
    if [ "$count" -gt "$DAILY_LOOKBACK" ]; then
      break
    fi
    basename="$(basename "$file" .md)"
    excerpt="$(daily_head_excerpt "$file")"
    block="--- ${basename} ---"$'\n'"${excerpt}"
    block_len="${#block}"
    if [ $((total + block_len)) -gt "$DAILY_ACTIVITY_MAX" ]; then
      break
    fi
    if [ -n "$activity" ]; then
      activity="${activity}"$'\n\n'
    fi
    activity="${activity}${block}"
    total=$((total + block_len + 2))
  done < <(for dir in "$@"; do ls -1 "$dir"/*.md 2>/dev/null; done \
    | awk -F/ '{print $NF "\t" $0}' | sort -r | cut -f2-)

  printf '%s' "$activity"
}

apply_total_budget() {
  local content="$1"
  local budget="$2"
  if [ "${#content}" -le "$budget" ]; then
    printf '%s' "$content"
    return
  fi
  local marker_len=${#TRUNCATION_MARKER}
  local cut_at=$((budget - marker_len))
  if [ "$cut_at" -lt 0 ]; then
    cut_at=0
  fi
  printf '%s' "${content:0:$cut_at}"
  printf '%s' "$TRUNCATION_MARKER"
}

# 1. Overview
overview_file="$PROJECT_ROOT/context/overview.md"
if [ -f "$overview_file" ]; then
  content="$(cat "$overview_file")"
  if ! is_placeholder_context "$content" "overview"; then
    content="$(truncate_text "$content" "$OVERVIEW_MAX")"
    parts="${parts}## Business Overview\n\n${content}\n\n---\n\n"
  fi
fi

# 2. Memory
memory_file="$PROJECT_ROOT/context/memory.md"
if [ -f "$memory_file" ]; then
  content="$(cat "$memory_file")"
  if ! is_placeholder_context "$content" "memory"; then
    content="$(truncate_text "$content" "$MEMORY_MAX")"
    parts="${parts}## Memory\n\n${content}\n\n---\n\n"
  fi
fi

# 3. Wiki index navigation
index_file="$PROJECT_ROOT/wiki/index.md"
nav="$(index_navigation "$index_file")"
if [ -n "$nav" ]; then
  parts="${parts}## Wiki Index\n\n${nav}\n\n---\n\n"
fi

# 4. Recent daily heads (company mode also keeps logs in the local private/daily/)
daily_dirs=("$PROJECT_ROOT/daily")
if grep -Eqi '^\s*-?\s*Mode:\s*company\b' \
    "$PROJECT_ROOT/context/sharing.md" "$PROJECT_ROOT/context/workspace.md" 2>/dev/null; then
  daily_dirs+=("$PROJECT_ROOT/private/daily")
fi
activity="$(recent_activity "${daily_dirs[@]}")"
if [ -n "$activity" ]; then
  parts="${parts}## Recent Session Logs\n\n${activity}"
fi

# Apply the wiki/context budget BEFORE appending the sync reminder, so the
# reminder is never truncated away.
if [ -n "$parts" ]; then
  parts="$(apply_total_budget "$parts" "$INJECT_BUDGET")"
fi

# 5. Company-mode sync reminder (stdlib python, no deps; empty unless company mode)
sync_status="$(python3 "$PROJECT_ROOT/scripts/sync_status.py" 2>/dev/null)"
if [ -n "$sync_status" ]; then
  if [ -n "$parts" ]; then
    parts="${parts}\n\n---\n\n${sync_status}"
  else
    parts="${sync_status}"
  fi
fi

# Normalize the hardcoded `\n` section separators (literal backslash-n in bash
# double quotes) into real newlines so the injected context renders correctly.
parts="${parts//\\n/$'\n'}"

# Output as JSON if we have anything to inject
if [ -n "$parts" ]; then
  escaped=$(printf '%s' "$parts" | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read()))' 2>/dev/null || printf '%s' "$parts" | sed 's/\\/\\\\/g; s/"/\\"/g; s/\t/\\t/g' | tr '\n' ' ')
  echo "{\"hookSpecificOutput\": {\"hookEventName\": \"SessionStart\", \"additionalContext\": ${escaped}}}"
fi
