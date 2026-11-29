"""Compatibility entry point: `python -m antik_voice.trial` runs antik_remote.voice.trial."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.trial import *  # noqa: E402,F403
from antik_remote.voice.trial import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
