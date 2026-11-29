#!/bin/bash
# Build transcribe-server: the Canary speech model kept in memory for the voice service.
# Needs the transcribe.cpp build from scripts/setup_voice.sh (static libraries under build/).
# Output: .antik-remote/tools/transcribe-server (or $ANTIK_TOOLS_DIR/transcribe-server).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="${ANTIK_TOOLS_DIR:-$ROOT/.antik-remote/tools}"
SRC_LIB="$TOOLS/transcribe.cpp"
BUILD="$SRC_LIB/build"
OUT="$TOOLS/transcribe-server"

[ -f "$BUILD/src/libtranscribe.a" ] || { echo "transcribe.cpp is not built at $BUILD. Run scripts/setup_voice.sh first." >&2; exit 1; }
[ -d "$SRC_LIB/include" ] || { echo "transcribe.cpp headers not found at $SRC_LIB/include." >&2; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

cc -std=c11 -O2 -DTRANSCRIBE_STATIC -I "$SRC_LIB/include" -c "$ROOT/scripts/transcribe_server.c" -o "$WORK/transcribe_server.o"
c++ -O2 "$WORK/transcribe_server.o" -o "$OUT" \
  "$BUILD/src/libtranscribe.a" \
  "$BUILD/ggml/src/libggml.a" "$BUILD/ggml/src/libggml-cpu.a" "$BUILD/ggml/src/libggml-base.a" \
  -lm -framework Accelerate

echo "built $OUT"
