"""Compatibility entry point: `~/llm-venv/bin/python -m antik_voice.llm_server` runs antik_remote.voice.llm_server.

The llm-venv does not have the project installed, so the repository's src folder is put on sys.path first.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.llm_server import *  # noqa: E402,F403
from antik_remote.voice.llm_server import main  # noqa: E402

if __name__ == "__main__":
    main()
