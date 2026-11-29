#!/bin/bash
# One-time setup for the voice pipeline on an Intel or Apple Silicon Mac. Run by the app on first start, or by hand:
#   scripts/setup_voice.sh
# Builds with Metal on Apple Silicon (arm64) and CPU only on Intel (x86_64). transcribe.cpp is built with
# -DGGML_NATIVE=ON on both, so it is tuned for the Mac that builds it.
# Safe to re-run: each step is skipped when its output already exists.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS_DIR="${ANTIK_TOOLS_DIR:-$ROOT/.antik-remote/tools}"
TRANSCRIBE_DIR="$TOOLS_DIR/transcribe.cpp"
TRANSCRIBE_REV="4a4e08f99c62ae1036551c259477fe4f3127f092"   # the revision that runs on the iMac
LLM_VENV="$TOOLS_DIR/llm-venv"
# Earlier installs kept these outside the project. Use them when they exist and the new location does not.
LEGACY_TRANSCRIBE_DIR="$HOME/Documents/Projects/transcribe.cpp"
LEGACY_LLM_VENV="$HOME/llm-venv"
LLAMA_CPP_PYTHON="0.3.38"
DONE_MARK="$ROOT/.antik-remote/setup-voice.done"

log() { echo "[setup-voice] $*"; }

# Backend by CPU: Metal GPU on Apple Silicon, CPU only on Intel.
ARCH="$(uname -m)"
case "$ARCH" in
  arm64)  METAL=ON ;;
  x86_64) METAL=OFF ;;
  *) echo "[setup-voice] unsupported CPU '$ARCH' (need arm64 or x86_64)" >&2; exit 1 ;;
esac
log "CPU $ARCH: building with GGML_METAL=$METAL"

mkdir -p "$TOOLS_DIR"
if [ ! -x "$TRANSCRIBE_DIR/build/bin/transcribe-cli" ] && [ -x "$LEGACY_TRANSCRIBE_DIR/build/bin/transcribe-cli" ]; then
  TRANSCRIBE_DIR="$LEGACY_TRANSCRIBE_DIR"
  log "using the existing transcribe-cli in $LEGACY_TRANSCRIBE_DIR (legacy location)"
fi
if [ ! -x "$LLM_VENV/bin/python" ] && [ -x "$LEGACY_LLM_VENV/bin/python" ]; then
  LLM_VENV="$LEGACY_LLM_VENV"
  log "using the existing Gemma environment in $LEGACY_LLM_VENV (legacy location)"
fi

# Step 1: project environment (includes openwakeword and onnxruntime).
log "step 1: project environment"
(cd "$ROOT" && uv sync --locked --python 3.12)

# Step 2: llama-cpp-python for the Gemma command service, built into its own venv.
log "step 2: Gemma service environment"
if [ ! -x "$LLM_VENV/bin/python" ]; then
  uv venv --python 3.12 "$LLM_VENV"
fi
if ! "$LLM_VENV/bin/python" -c "import llama_cpp" 2>/dev/null; then
  CMAKE_ARGS="-DGGML_METAL=$METAL -DGGML_BLAS=OFF" uv pip install --python "$LLM_VENV/bin/python" \
    "llama-cpp-python==$LLAMA_CPP_PYTHON"
fi

# Step 3: transcribe.cpp (transcribe-cli for Canary), at the pinned revision.
log "step 3: transcribe-cli"
if [ ! -x "$TRANSCRIBE_DIR/build/bin/transcribe-cli" ]; then
  if [ ! -d "$TRANSCRIBE_DIR/.git" ]; then
    git clone https://github.com/handy-computer/transcribe.cpp.git "$TRANSCRIBE_DIR"
  fi
  git -C "$TRANSCRIBE_DIR" fetch --quiet origin
  git -C "$TRANSCRIBE_DIR" checkout --quiet "$TRANSCRIBE_REV"
  uv pip install --python "$LLM_VENV/bin/python" cmake
  CMAKE="$LLM_VENV/bin/cmake"
  "$CMAKE" -S "$TRANSCRIBE_DIR" -B "$TRANSCRIBE_DIR/build" -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF -DGGML_METAL=$METAL -DGGML_BLAS=OFF -DGGML_CUDA=OFF -DGGML_NATIVE=ON
  "$CMAKE" --build "$TRANSCRIBE_DIR/build" --config Release -j"$(sysctl -n hw.ncpu)"
fi

# Step 3b: transcribe-server, which keeps the speech model loaded between commands.
log "step 3b: transcribe-server"
if [ ! -x "$TOOLS_DIR/transcribe-server" ]; then
  ANTIK_TOOLS_DIR="$TOOLS_DIR" "$ROOT/scripts/build_transcribe_server.sh"
fi

mkdir -p "$ROOT/.antik-remote"
date > "$DONE_MARK"
log "done"
