#!/bin/bash
# Start ANTIK Remote at login. Installs two user LaunchAgents (no sudo needed):
#   com.antik.remote.start   one launcher for the HTTP API, the Gemma command service and the voice service
#                            (python -m antik_voice.start)
#   com.antik.remote.brave   Brave Browser with remote debugging on the port below (default 9222)
# They run in your logged-in session, which the browser and microphone need.
# Usage: scripts/install_autostart.sh           install and start now
#        scripts/install_autostart.sh --remove  stop and remove them
# Set ANTIK_BRAVE_PORT=<port> to use another port (default 9222); the API reads the same variable.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$ROOT/.antik-remote/logs"
UID_NUM="$(id -u)"
UV="$(command -v uv || true)"
BRAVE_PORT="${ANTIK_BRAVE_PORT:-${BRAVE_PORT:-9222}}"

# Earlier versions installed separate api, llm and voice items. Remove them so nothing starts twice.
old_labels=(com.antik.remote.api com.antik.remote.llm com.antik.remote.voice)
labels=(com.antik.remote.start com.antik.remote.brave)

remove_all() {
  for label in "${labels[@]}" "${old_labels[@]}"; do
    launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
    rm -f "$AGENTS/$label.plist"
  done
}

if [ "${1:-}" = "--remove" ]; then
  remove_all
  echo "Removed the ANTIK Remote login items."
  exit 0
fi

[ -n "$UV" ] || { echo "uv not found; install it first (https://docs.astral.sh/uv/)" >&2; exit 1; }
[ -d "/Applications/Brave Browser.app" ] || [ -d "$HOME/Applications/Brave Browser.app" ] \
  || echo "Warning: Brave Browser is not installed in Applications; the Brave login item will fail." >&2
mkdir -p "$AGENTS" "$LOGS"

plist() {  # label, program arguments (as XML), log name, keep alive (restart on failure: true/false), keep-alive XML, throttle seconds
  cat > "$AGENTS/$1.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$1</string>
  <key>ProgramArguments</key>
  <array>
$2
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>
$5
  <key>ThrottleInterval</key><integer>$6</integer>
  <key>StandardOutPath</key><string>$LOGS/$3.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$3.log</string>
</dict>
</plist>
PLIST
  plutil -lint "$AGENTS/$1.plist" >/dev/null
}

arg() { printf '    <string>%s</string>\n' "$1"; }

remove_all
# The launcher restarts only after a failure (for example, models not copied yet), at most every 5 minutes.
plist com.antik.remote.start "$(arg "$UV"; arg run; arg --locked; arg python; arg -m; arg antik_voice.start)" start true \
  "  <dict><key>SuccessfulExit</key><false/></dict>" 300
# `open` hands Brave to macOS and exits, so KeepAlive stays off: Brave is not restarted after you quit it.
plist com.antik.remote.brave "$(arg /usr/bin/open; arg -a; arg "Brave Browser"; arg --args; arg "--remote-debugging-port=$BRAVE_PORT")" brave false "  <false/>" 30

for label in "${labels[@]}"; do
  launchctl bootstrap "gui/$UID_NUM" "$AGENTS/$label.plist"
done
echo "Installed. Logs are in $LOGS. Status: launchctl list | grep com.antik.remote"
echo "Brave starts with --remote-debugging-port=$BRAVE_PORT. Brave must not already be running at login for the port to apply."
