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
[ -f "$MODELS/wakeword/antik_v2.onnx" ] || missing+=("wakeword/antik_v2.onnx (train it in step 4 below)")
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

# 4. Wake word "Antik": record your voice (quiet and with noise), then train the model here.
if [ -f "$MODELS/wakeword/antik_v2.onnx" ]; then
  log "wake-word model is already installed"
elif [ -t 0 ]; then
  echo
  log "The wake word needs a model trained from your own voice. It records about 40-150 takes of you saying \"Antik\""
  log "(some with background noise) and then trains on this Mac. Plan for 15-45 minutes, plus a 3.2 GB public download."
  echo "  1) fast     40 takes, short training      (about 5 min of training on an Intel iMac)"
  echo "  2) normal   70 takes, standard training   (about 10 min)  [recommended]"
  echo "  3) precise  150 takes, long training      (about 20 min; best detection)"
  read -r -p "Choose 1, 2 or 3 [2]: " choice || choice=""
  case "${choice:-2}" in
    1) preset=fast ;;
    3) preset=precise ;;
    *) preset=normal ;;
  esac
  log "training the '$preset' option now. Keep the microphone nearby and follow the prompts."
  uv run --locked python -m antik_voice.wakeword_training guided --preset "$preset" \
    || log "training did not finish; run scripts/install.sh again to continue (the takes are kept)"
else
  log "No wake-word model yet. Train it in Terminal from the project folder:"
  log "  uv run --locked python -m antik_voice.wakeword_training guided --preset normal"
fi

log "done. Check status with: launchctl list | grep com.antik.remote"
log "Brave must be running with port 9222 for playback. If Brave was already open before this install, quit it once."
