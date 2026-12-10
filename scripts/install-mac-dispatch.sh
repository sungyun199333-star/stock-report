#!/bin/bash
# Install (or reinstall) launchd jobs that trigger the report workflows on time.
# Times are in this Mac's local time zone, which must be Asia/Seoul.
# Usage: scripts/install-mac-dispatch.sh            install / update
#        scripts/install-mac-dispatch.sh --uninstall remove all jobs
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
dispatch="$script_dir/mac-dispatch.sh"
agents="$HOME/Library/LaunchAgents"
log_file="$HOME/Library/Logs/stock-report-dispatch.log"
prefix="com.stock-report.dispatch"

# label  workflow  session  "HH:MM[ HH:MM]"  weekdays(launchd: 0/7=Sun)
jobs=(
  "asset-korea  asset-report.yml     korea  15:35        1,2,3,4,5"
  "stock-korea  daily-report.yml     korea  16:00        1,2,3,4,5"
  "asset-us     asset-report.yml     us     05:05,06:05  2,3,4,5,6"
  "stock-us     us-daily-report.yml  us     05:30,06:30  2,3,4,5,6"
)

for plist in "$agents/$prefix".*.plist; do
  [[ -e "$plist" ]] || continue
  launchctl bootout "gui/$(id -u)" "$plist" 2>/dev/null || true
  rm -f "$plist"
done
if [[ "${1:-}" == "--uninstall" ]]; then
  echo "Removed all $prefix jobs."
  exit 0
fi

if [[ "$(readlink /etc/localtime)" != *Asia/Seoul ]]; then
  echo "This Mac's time zone is not Asia/Seoul; job times would be wrong." >&2
  exit 1
fi
chmod +x "$dispatch"
mkdir -p "$agents" "$(dirname "$log_file")"

for job in "${jobs[@]}"; do
  read -r label workflow session times weekdays <<<"$job"
  intervals=""
  for t in ${times//,/ }; do
    for d in ${weekdays//,/ }; do
      intervals+="      <dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>$((10#${t%:*}))</integer><key>Minute</key><integer>$((10#${t#*:}))</integer></dict>
"
    done
  done
  plist="$agents/$prefix.$label.plist"
  cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$prefix.$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$dispatch</string>
    <string>$workflow</string>
    <string>$session</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
$intervals  </array>
  <key>StandardOutPath</key><string>$log_file</string>
  <key>StandardErrorPath</key><string>$log_file</string>
</dict>
</plist>
PLIST
  plutil -lint -s "$plist"
  launchctl bootstrap "gui/$(id -u)" "$plist"
  echo "Installed $prefix.$label ($workflow, $session, $times KST)"
done
echo "Log: $log_file"
