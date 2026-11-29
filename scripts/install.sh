#!/bin/bash
# One command for a new Mac (Intel or Apple Silicon, macOS 12 or newer) after cloning the repo:
#   scripts/install.sh                   asks a few questions, then installs
#   scripts/install.sh --yes             accepts the defaults without asking
#   scripts/install.sh --no-voice        API and browser only: no voice tools, models or wake word
#   scripts/install.sh --browser NAME    playback browser: default safari chrome edge firefox chromium brave opera vivaldi
#   scripts/install.sh --help
# It does, in order, and skips anything already done:
#   1. checks macOS, the CPU, uv and, with voice, Xcode command line tools, git and 10 GB of free disk space
#   2. saves the playback browser choice
#   3. with voice: checks the voice models and runs scripts/setup_voice.sh
#   4. installs the login items (scripts/install_autostart.sh)
#   5. with voice: offers to train the wake word
# Everything starts again automatically after a restart. Run it again any time to repair the install.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODELS="$ROOT/.antik-remote/models"
BROWSERS="default safari chrome edge firefox chromium brave opera vivaldi"
MIN_MACOS_MAJOR=12
MIN_FREE_KB=$((10 * 1024 * 1024))   # 10 GB, in 1 KB blocks as reported by df -k
cd "$ROOT"

log() { echo "[install] $*"; }
die() { echo "[install] ERROR: $*" >&2; exit 1; }

usage() {
  cat <<USAGE
Usage: scripts/install.sh [options]

  --no-voice         skip voice control: no voice environments, models or wake word.
                     Only the API and the browser login items are installed.
  --browser NAME     playback browser: one of $BROWSERS
  --yes              non-interactive: accept the defaults (voice on, browser brave if installed, else default)
  --help             show this text
USAGE
}

NO_VOICE=0
BROWSER=""
ASSUME_YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --no-voice) NO_VOICE=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --browser)
      [ $# -ge 2 ] || die "--browser needs a name (one of: $BROWSERS)"
      BROWSER="$2"
      shift ;;
    --browser=*) BROWSER="${1#--browser=}" ;;
    --help|-h) usage; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
  shift
done

valid_browser() { case " $BROWSERS " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
brave_installed() { [ -d "/Applications/Brave Browser.app" ] || [ -d "$HOME/Applications/Brave Browser.app" ]; }

if [ -n "$BROWSER" ] && ! valid_browser "$BROWSER"; then
  die "unknown browser '$BROWSER'. Choose one of: $BROWSERS"
fi

# Questions: only in an interactive terminal without --yes. Otherwise the defaults apply.
DEFAULT_BROWSER=default
brave_installed && DEFAULT_BROWSER=brave
if [ -t 0 ] && [ "$ASSUME_YES" -eq 0 ]; then
  if [ "$NO_VOICE" -eq 0 ]; then
    read -r -p "Install voice control? [Y/n]: " answer || answer=""
    case "${answer:-y}" in n|N|no|NO) NO_VOICE=1 ;; esac
  fi
  if [ -z "$BROWSER" ]; then
    read -r -p "Playback browser ($BROWSERS) [$DEFAULT_BROWSER]: " answer || answer=""
    BROWSER="${answer:-$DEFAULT_BROWSER}"
    valid_browser "$BROWSER" || die "unknown browser '$BROWSER'. Choose one of: $BROWSERS"
  fi
fi
BROWSER="${BROWSER:-$DEFAULT_BROWSER}"

# 1. Preflight: fail early, before anything is installed.
preflight() {
  local version major arch free_kb
  version="$(sw_vers -productVersion 2>/dev/null || echo 0)"
  major="${version%%.*}"
  if ! [ "$major" -ge "$MIN_MACOS_MAJOR" ] 2>/dev/null; then
    die "macOS $MIN_MACOS_MAJOR or newer is required; this Mac runs macOS $version."
  fi
  arch="$(uname -m)"
  case "$arch" in
    x86_64|arm64) ;;
    *) die "unsupported CPU '$arch'. Use an Intel (x86_64) or Apple Silicon (arm64) Mac." ;;
  esac
  log "macOS $version, CPU $arch"

  # The uv installer puts uv in ~/.local/bin and adds that to your shell profile only for new Terminal windows.
  if ! command -v uv >/dev/null 2>&1 && [ -x "$HOME/.local/bin/uv" ]; then
    export PATH="$HOME/.local/bin:$PATH"
    log "found uv in $HOME/.local/bin (not on PATH in this window); using it for this install"
  fi
  if ! command -v uv >/dev/null 2>&1; then
    die "uv is not installed. Install it with: curl -LsSf https://astral.sh/uv/install.sh | sh  (then open a new Terminal)"
  fi
  if [ "$NO_VOICE" -eq 0 ]; then
    xcode-select -p >/dev/null 2>&1 \
      || die "Xcode command line tools are missing. Install them with: xcode-select --install  (then run this again)"
    command -v git >/dev/null 2>&1 || die "git is not available. Install it with: xcode-select --install  (then run this again)"
    free_kb="$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')"
    if [ "$free_kb" -lt "$MIN_FREE_KB" ]; then
      die "voice control needs at least 10 GB free on the volume holding $ROOT; about $((free_kb / 1048576)) GB is free."
    fi
  fi
  if [ "$BROWSER" = brave ] && ! brave_installed; then
    die "Brave Browser is not installed. Install it from https://brave.com and start it once, or pick another browser with --browser."
  fi
}
preflight

log "voice control: $([ "$NO_VOICE" -eq 0 ] && echo yes || echo no), playback browser: $BROWSER"

# 2. Save the browser choice where the API reads it (state.sqlite3 in the data folder).
uv run --locked python -c '
import sys
from antik_remote.browser_choice import save_selection
from antik_remote.paths import DATA_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
save_selection(DATA_DIR / "state.sqlite3", sys.argv[1])
' "$BROWSER"
log "saved the playback browser: $BROWSER"

if [ "$NO_VOICE" -eq 0 ]; then
  mkdir -p "$MODELS"

  # 3a. Public models (Slovak speech model from Hugging Face), checked against their SHA-256.
  log "checking voice models (the Slovak speech model is about 3.9 GB on first install)"
  uv run --locked python -m antik_voice.models || log "some models failed; see above, then run this again"

  missing=()
  [ -f "$MODELS/wakeword/antik_v2.onnx" ] || missing+=("wakeword/antik_v2.onnx (train it in step 5 below)")
  # Either speech model is enough. (One `ls` over both names fails when only one is present.)
  speech_ok=0
  for speech in canary-1b-v2-sk-F32.gguf canary-1b-v2-F16.gguf; do
    [ -f "$MODELS/$speech" ] && speech_ok=1
  done
  [ "$speech_ok" -eq 1 ] || missing+=("a speech model (canary-1b-v2-sk-F32.gguf)")
  if [ ${#missing[@]} -gt 0 ]; then
    log "Still missing from $MODELS:"
    printf '         - %s\n' "${missing[@]}"
    log "Voice control will not start until they are there. The API and the browser still start at login."
  fi

  # 3b. Voice environments and tools.
  log "setting up the voice environments (first run takes several minutes)"
  scripts/setup_voice.sh
fi

# 4. Login items (start at every login, including after a restart).
log "installing login items"
autostart_args=()
[ "$NO_VOICE" -eq 1 ] && autostart_args+=(--no-voice)
[ "$BROWSER" = brave ] || autostart_args+=(--no-brave)
scripts/install_autostart.sh ${autostart_args[@]+"${autostart_args[@]}"}

# 5. Wake word "Antik": record your voice (quiet and with noise), then train the model here.
if [ "$NO_VOICE" -eq 1 ]; then
  log "voice control skipped (--no-voice). Run scripts/install.sh without it to add voice later."
elif [ -f "$MODELS/wakeword/antik_v2.onnx" ]; then
  log "wake-word model is already installed"
elif [ -t 0 ] && [ "$ASSUME_YES" -eq 0 ]; then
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

log "done. Check status with: launchctl list | grep com.antik.remote  (or run: uv run antik-doctor)"
if [ "$BROWSER" = brave ]; then
  log "Brave must be running with port 9222 for playback. If Brave was already open before this install, quit it once."
fi
