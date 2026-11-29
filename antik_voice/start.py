"""Compatibility entry point: `python -m antik_voice.start` runs antik_remote.voice.start."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.start import *  # noqa: E402,F403
from antik_remote.voice.start import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
