#!/bin/bash
# Start everything for voice control with one command: Brave with its debugging port, the ANTIK API,
# and the voice service (wake word "Antik"). Run it from Terminal in the project folder:
#   scripts/start.sh
# Options:
#   --no-brave   do not start or check Brave
#   --no-llm     do not start the Gemma command service
#   --no-mute    keep the TV sound on while listening
# Press Ctrl+C to stop the API and the voice service.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/bin:$PATH"
cd "$ROOT"
exec uv run --locked python -m antik_voice.start "$@"
