#!/bin/bash
# Start ANTIK Remote at login. Installs three user LaunchAgents (no sudo needed):
#   com.antik.remote.api     the HTTP API (antik_api.py)
#   com.antik.remote.llm     the Gemma command service (llm_server)
#   com.antik.remote.voice   the voice service (python -m antik_voice)
# They run in your logged-in session, which the browser and microphone need.
# Usage: scripts/install_autostart.sh           install and start now
#        scripts/install_autostart.sh --remove  stop and remove them
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$ROOT/.antik-remote/logs"
UID_NUM="$(id -u)"
UV="$(command -v uv || true)"
LLM_PY="$HOME/llm-venv/bin/python"

labels=(com.antik.remote.api com.antik.remote.llm com.antik.remote.voice)

if [ "${1:-}" = "--remove" ]; then
  for label in "${labels[@]}"; do
    launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
    rm -f "$AGENTS/$label.plist"
  done
  echo "Removed the ANTIK Remote login items."
  exit 0
fi

[ -n "$UV" ] || { echo "uv not found; install it first (https://docs.astral.sh/uv/)" >&2; exit 1; }
[ -x "$LLM_PY" ] || { echo "$LLM_PY not found; run scripts/setup_voice.sh first" >&2; exit 1; }
mkdir -p "$AGENTS" "$LOGS"

plist() {  # label, program arguments (as XML), log name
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
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$LOGS/$3.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$3.log</string>
</dict>
</plist>
PLIST
  plutil -lint "$AGENTS/$1.plist" >/dev/null
}

arg() { printf '    <string>%s</string>\n' "$1"; }

plist com.antik.remote.api "$(arg "$UV"; arg run; arg --locked; arg "$ROOT/antik_api.py")" api
plist com.antik.remote.llm "$(arg "$LLM_PY"; arg -m; arg antik_voice.llm_server; arg --port; arg 8790)" llm
plist com.antik.remote.voice "$(arg "$UV"; arg run; arg --locked; arg python; arg -m; arg antik_voice)" voice

for label in "${labels[@]}"; do
  launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NUM" "$AGENTS/$label.plist"
done
echo "Installed. Logs are in $LOGS. Status: launchctl list | grep com.antik.remote"
echo "The Brave browser is not started by these items. Start it with --remote-debugging-port=9222 as described in the README."
