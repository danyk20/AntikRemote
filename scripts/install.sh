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

# Download the public models (Slovak speech model from Hugging Face), checked against their SHA-256.
log "checking voice models (the Slovak speech model is about 3.9 GB on first install)"
uv run --locked python -m antik_voice.models || log "some models failed; see above, then run this again"

missing=()
[ -f "$MODELS/wakeword/antik_v2.onnx" ] || missing+=("wakeword/antik_v2.onnx (not published; copy it from a working install)")
if ! ls "$MODELS"/canary-1b-v2-sk-F32.gguf "$MODELS"/canary-1b-v2-F16.gguf >/dev/null 2>&1; then
  missing+=("a speech model (canary-1b-v2-sk-F32.gguf)")
fi
if [ ${#missing[@]} -gt 0 ]; then
  log "Still missing from $MODELS:"
  printf '         - %s\n' "${missing[@]}"
  log "Voice control will not start until they are there. The API and Brave still start at login."
fi

# 2. Voice environments and tools.
log "setting up the voice environments (first run takes several minutes)"
scripts/setup_voice.sh

# 3. Login items (start at every login, including after a restart).
log "installing login items"
scripts/install_autostart.sh

log "done. Check status with: launchctl list | grep com.antik.remote"
log "Brave must be running with port 9222 for playback. If Brave was already open before this install, quit it once."
