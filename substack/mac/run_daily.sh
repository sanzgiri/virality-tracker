#!/bin/bash
# Why It Spread — Mac publisher.
#
# Runs the full daily pipeline from this Mac (home IP), because Substack's
# Cloudflare layer blocks publish calls from GitHub datacenter IPs
# (HTTP 403 "Just a moment...", verified twice on 2026-12-07).
#
# Steps: git pull (gets today's tracker digest, committed by the Daily
# virality digest Action) -> generate.py (one Gemini free-tier call,
# template fallback) -> publish.py (Substack cookie auth, deduped via
# substack/published.json) -> commit the post + ledger back and push.
#
# Secrets come from ~/.whyitspread.env (chmod 600, never committed):
#   GEMINI_API_KEY=...
#   SUBSTACK_COOKIE=...   (full Cookie header value containing substack.sid=;
#                          expires ~2027-03-08, refresh from the browser)
#
# Scheduled by ~/Library/LaunchAgents/com.sanzgiri.whyitspread.plist
# (weekdays 12:00 local). Log: ~/.whyitspread.log

set -uo pipefail
export TZ=America/Los_Angeles

# --generate-only: pull + generate + commit the post file, but do NOT
# publish. The 09:00 launchd job runs in this mode so the day's post is
# sitting in the repo (readable/editable on GitHub) hours before the
# 12:00 job publishes whatever the file contains then. Deleting the
# file before noon vetoes that day's post.
GEN_ONLY=0
if [ "${1:-}" = "--generate-only" ]; then
  GEN_ONLY=1
fi

LOG="$HOME/.whyitspread.log"
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] $*" >>"$LOG"; }

TODAY="$(date +%F)"
DOW="$(date +%u)" # 1=Mon .. 7=Sun
if [ "$DOW" -ge 6 ]; then
  log "Weekend — Why It Spread publishes weekdays only; skipping."
  exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT" || { log "ERROR: cannot cd to $REPO_ROOT"; exit 1; }

if [ -f "$HOME/.whyitspread.env" ]; then
  # Parse KEY=VALUE lines literally — never source the file. A pasted
  # cookie header contains ';' and '$', which would execute/expand if
  # sourced (that exact failure killed the first manual run, 2026-12-07).
  while IFS='=' read -r _k _v; do
    case "$_k" in
      GEMINI_API_KEY|SUBSTACK_COOKIE) export "$_k=$_v" ;;
    esac
  done < "$HOME/.whyitspread.env"
  unset _k _v
else
  log "WARN: ~/.whyitspread.env not found — generation/publishing will skip."
fi

log "=== Run for $TODAY starting in $REPO_ROOT ==="

if ! git pull --rebase >>"$LOG" 2>&1; then
  log "WARN: git pull failed — continuing with local state."
fi

python3 substack/generate.py >>"$LOG" 2>&1
GEN_RC=$?
if [ "$GEN_RC" -ne 0 ]; then
  log "ERROR: generate.py exited $GEN_RC"
fi

POST="substack/posts/$TODAY.md"
PUB_RC=0
if [ "$GEN_ONLY" -eq 1 ]; then
  log "Generate-only mode — $POST committed for review, not published."
elif [ -f "$POST" ]; then
  python3 substack/publish.py "$POST" >>"$LOG" 2>&1
  PUB_RC=$?
  if [ "$PUB_RC" -ne 0 ]; then
    log "ERROR: publish.py exited $PUB_RC (post NOT published; will retry next run — dedupe ledger protects against double-posting)."
  fi
else
  log "No post file for today ($POST) — nothing to publish."
fi

# Commit the generated post + dedupe ledger back so the repo stays the
# single source of truth, whichever machine ran the pipeline.
git add substack/posts substack/published.json >>"$LOG" 2>&1
if ! git diff --cached --quiet; then
  git config user.email >/dev/null 2>&1 || git config user.email "sanzgiri@gmail.com"
  git config user.name >/dev/null 2>&1 || git config user.name "Ashutosh Sanzgiri"
  if git commit -m "Why It Spread: $TODAY post (Mac publisher)" >>"$LOG" 2>&1; then
    git push >>"$LOG" 2>&1 || log "WARN: git push failed — commit is local, next run will push."
  else
    log "WARN: git commit failed."
  fi
fi

log "=== Run for $TODAY done (generate rc=$GEN_RC, publish rc=$PUB_RC) ==="
exit 0
