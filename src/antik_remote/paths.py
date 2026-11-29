"""Locations of the project and its data folder.

PROJECT_ROOT is the repository root when running from a checkout (the folder that holds pyproject.toml).
Otherwise it falls back to the current working directory. DATA_DIR is PROJECT_ROOT/.antik-remote unless the
ANTIK_DATA_DIR environment variable points somewhere else.
"""

import os
from pathlib import Path

_CHECKOUT = Path(__file__).resolve().parents[2]  # src/antik_remote/paths.py -> repository root

PROJECT_ROOT = _CHECKOUT if (_CHECKOUT / "pyproject.toml").is_file() else Path.cwd()

_OVERRIDE = os.environ.get("ANTIK_DATA_DIR")
DATA_DIR = Path(_OVERRIDE).expanduser() if _OVERRIDE else PROJECT_ROOT / ".antik-remote"
