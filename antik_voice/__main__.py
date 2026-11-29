"""Compatibility entry point: `python -m antik_voice` runs antik_remote.voice."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antik_remote.voice.__main__ import main  # noqa: E402

sys.exit(main())
