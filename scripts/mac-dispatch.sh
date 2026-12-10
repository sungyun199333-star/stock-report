#!/bin/bash
# Trigger a report workflow via GitHub workflow_dispatch, right after market close.
# Run by launchd (see install-mac-dispatch.sh). Usage: mac-dispatch.sh <workflow.yml> <korea|us>
#
# launchd fires U.S. jobs at both possible Korea times (daylight / standard time);
# this script only dispatches when it is within an hour after the close in the
# market's own time zone, so exactly one of them goes through.
set -uo pipefail

workflow="$1"
session="$2"
repo="sungyun199333-star/stock-report"
keychain_service="stock-report-dispatch"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [$workflow $session] $*"; }

case "$session" in
  korea) tz="Asia/Seoul";       close_min=$((15 * 60 + 30)) ;;
  us)    tz="America/New_York"; close_min=$((16 * 60)) ;;
  *)     log "unknown session"; exit 2 ;;
esac

weekday=$(TZ="$tz" date +%u)  # 1=Mon ... 7=Sun
now_min=$((10#$(TZ="$tz" date +%H) * 60 + 10#$(TZ="$tz" date +%M)))
elapsed=$((now_min - close_min))
if (( weekday > 5 || elapsed < 0 || elapsed > 59 )); then
  log "skip: $(TZ="$tz" date '+%a %H:%M %Z') is not within an hour after the close"
  exit 0
fi

token=$(security find-generic-password -s "$keychain_service" -w 2>/dev/null) || {
  log "error: GitHub token not found in Keychain (service: $keychain_service)"
  exit 1
}

url="https://api.github.com/repos/$repo/actions/workflows/$workflow/dispatches"
body="{\"ref\":\"main\",\"inputs\":{\"session\":\"$session\"}}"
for attempt in 1 2 3; do
  # Header is passed via stdin-like fd so the token does not appear in `ps`.
  status=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 30 -X POST \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    -H "Accept: application/vnd.github+json" \
    -H "Content-Type: application/json" \
    -d "$body" "$url" 2>&1)
  if [[ "$status" == "204" ]]; then
    log "dispatched"
    exit 0
  fi
  log "attempt $attempt failed: HTTP $status"
  sleep 60
done
exit 1
