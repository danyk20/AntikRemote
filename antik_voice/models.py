"""Compatibility entry point: `python -m antik_voice.models` runs antik_remote.voice.models."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.models import *  # noqa: E402,F403
from antik_remote.voice.models import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or None))
