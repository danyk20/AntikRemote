"""Compatibility entry point: `python -m antik_voice.wakeword_training` runs antik_remote.voice.wakeword_training."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.wakeword_training import *  # noqa: E402,F403
from antik_remote.voice.wakeword_training import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
