#!/bin/bash
# One command for a new iMac (or Mac) after cloning the repo:
#   scripts/install.sh
# It does, in order, and skips anything already done:
#   1. checks uv, Brave Browser and the voice models, and says what is missing
#   2. runs scripts/setup_voice.sh (project environment, Gemma service environment, transcribe-cli)
#   3. installs the login items: the API + voice launcher, and Brave on port 9222 (scripts/install_autostart.sh)
# Everything starts again automatically after a restart. Run it again any time to repair the install.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODELS="$ROOT/.antik-remote/models"
cd "$ROOT"

log() { echo "[install] $*"; }

# 1. Requirements.
if ! command -v uv >/dev/null 2>&1; then
  log "uv is not installed. Install it with: curl -LsSf https://astral.sh/uv/install.sh | sh  (then open a new Terminal)"
  exit 1
fi
if [ ! -d "/Applications/Brave Browser.app" ] && [ ! -d "$HOME/Applications/Brave Browser.app" ]; then
  log "Brave Browser is not installed. Install it from https://brave.com, start it once, then run this again."
  exit 1
fi

mkdir -p "$MODELS"
missing=()
for name in wakeword/antik_v2.onnx; do
  [ -f "$MODELS/$name" ] || missing+=("$name")
done
if ! ls "$MODELS"/canary-1b-v2-sk-F32.gguf "$MODELS"/canary-1b-v2-F16.gguf >/dev/null 2>&1; then
  missing+=("canary-1b-v2-sk-F32.gguf (or canary-1b-v2-F16.gguf)")
fi
if [ ${#missing[@]} -gt 0 ]; then
  log "Voice models are missing from $MODELS:"
  printf '         - %s\n' "${missing[@]}"
  log "Copy them from a working install (they are not published yet). Voice control will not start until they are there."
  log "Continuing: the API and Brave will start at login; the voice service waits for the models."
fi

# 2. Voice environments and tools.
log "setting up the voice environments (first run takes several minutes)"
scripts/setup_voice.sh

# 3. Login items (start at every login, including after a restart).
log "installing login items"
scripts/install_autostart.sh

log "done. Check status with: launchctl list | grep com.antik.remote"
log "Brave must be running with port 9222 for playback. If Brave was already open before this install, quit it once."
