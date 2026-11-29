#!/bin/bash
# Start ANTIK Remote at login. Installs LaunchAgents (no sudo needed). All of them are named com.antik.remote.*:
#   com.antik.remote.start   one launcher for the HTTP API, the Gemma command service and the voice service
#                            (python -m antik_voice.start). Used unless --no-voice is given.
#   com.antik.remote.api     the HTTP API only (uv run --locked antik_api.py). Used with --no-voice.
#   com.antik.remote.brave   Brave Browser with remote debugging on the port below (default 9222)
# They run in your logged-in session, which the browser and microphone need.
# Usage: scripts/install_autostart.sh               install and start now (API with voice, and Brave)
#        scripts/install_autostart.sh --no-voice    install the API only, without the voice service
#        scripts/install_autostart.sh --no-brave    skip the Brave item (use this when Brave is not the playback browser)
#        scripts/install_autostart.sh --uninstall   stop and remove every com.antik.remote.* item (your data is kept)
#        scripts/install_autostart.sh --remove      same as --uninstall
#        scripts/install_autostart.sh --help
# Set ANTIK_BRAVE_PORT=<port> to use another port (default 9222); the API reads the same variable.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$ROOT/.antik-remote/logs"
UID_NUM="$(id -u)"
BRAVE_PORT="${ANTIK_BRAVE_PORT:-${BRAVE_PORT:-9222}}"

# Earlier versions installed separate api, llm and voice items. Remove them so nothing starts twice.
KNOWN_LABELS=(com.antik.remote.start com.antik.remote.api com.antik.remote.brave
              com.antik.remote.llm com.antik.remote.voice)

NO_VOICE=0
NO_BRAVE=0
UNINSTALL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --no-voice) NO_VOICE=1 ;;
    --no-brave) NO_BRAVE=1 ;;
    --uninstall|--remove) UNINSTALL=1 ;;
    --help|-h)
      sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

remove_all() {
  local label file
  for label in "${KNOWN_LABELS[@]}"; do
    launchctl bootout "gui/$UID_NUM/$label" 2>/dev/null || true
    rm -f "$AGENTS/$label.plist"
  done
  for file in "$AGENTS"/com.antik.remote.*.plist; do
    [ -e "$file" ] || continue
    launchctl bootout "gui/$UID_NUM/$(basename "$file" .plist)" 2>/dev/null || true
    rm -f "$file"
  done
}

if [ "$UNINSTALL" -eq 1 ]; then
  remove_all
  echo "Removed the ANTIK Remote login items. Your data in $ROOT/.antik-remote was kept."
  exit 0
fi

UV="$(command -v uv || true)"
[ -n "$UV" ] || { echo "uv not found; install it first (https://docs.astral.sh/uv/)" >&2; exit 1; }
if [ "$NO_BRAVE" -eq 0 ]; then
  [ -d "/Applications/Brave Browser.app" ] || [ -d "$HOME/Applications/Brave Browser.app" ] \
    || echo "Warning: Brave Browser is not installed in Applications; the Brave login item will fail." >&2
fi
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
ITEMS=()
# The launcher restarts only after a failure (for example, models not copied yet), at most every 5 minutes.
if [ "$NO_VOICE" -eq 0 ]; then
  # The voice service needs the microphone. A login item started by launchd gets silent audio, while Terminal
  # has microphone access, so the item opens a Terminal window that runs scripts/start.sh (Brave, API, voice).
  # Keep that window open while you use voice control; closing it stops the voice service.
  APPLE_SCRIPT="tell application \"Terminal\" to do script \"cd '$ROOT' && scripts/start.sh\""
  APPLE_SCRIPT_XML="${APPLE_SCRIPT//&/&amp;}"  # the plist is XML: "&&" must be written as "&amp;&amp;"
  plist com.antik.remote.start "$(arg /usr/bin/osascript; arg -e; arg "$APPLE_SCRIPT_XML")" start false "  <false/>" 30
  ITEMS+=(com.antik.remote.start)
else
  plist com.antik.remote.api "$(arg "$UV"; arg run; arg --locked; arg antik_api.py)" api true \
    "  <dict><key>SuccessfulExit</key><false/></dict>" 30
  ITEMS+=(com.antik.remote.api)
fi
# `open` hands Brave to macOS and exits, so KeepAlive stays off: Brave is not restarted after you quit it.
if [ "$NO_BRAVE" -eq 0 ] && [ "$NO_VOICE" -eq 1 ]; then
  plist com.antik.remote.brave "$(arg /usr/bin/open; arg -a; arg "Brave Browser"; arg --args; arg "--remote-debugging-port=$BRAVE_PORT")" brave false "  <false/>" 30
  ITEMS+=(com.antik.remote.brave)
fi

for label in "${ITEMS[@]}"; do
  launchctl bootstrap "gui/$UID_NUM" "$AGENTS/$label.plist"
done
echo "Installed. Logs are in $LOGS. Status: launchctl list | grep com.antik.remote"

# Brave ignores the debugging port if it was already running without it. Check the port and say what to do.
if [ "$NO_BRAVE" -eq 0 ] && [ "$NO_VOICE" -eq 1 ]; then
  for _ in $(seq 1 20); do
    curl -s -m 2 "http://127.0.0.1:$BRAVE_PORT/json/version" >/dev/null 2>&1 && break
    sleep 1
  done
  if curl -s -m 2 "http://127.0.0.1:$BRAVE_PORT/json/version" >/dev/null 2>&1; then
    echo "Brave is listening on port $BRAVE_PORT. Playback can connect."
  else
    echo "" >&2
    echo "Brave is not listening on port $BRAVE_PORT yet. This happens when Brave was already open before the install." >&2
    echo "Quit Brave completely (Cmd+Q, or: osascript -e 'quit app \"Brave Browser\"'), then run:" >&2
    echo "  open -a \"Brave Browser\" --args --remote-debugging-port=$BRAVE_PORT" >&2
    echo "The login item will start Brave with the port at every login." >&2
  fi
fi
