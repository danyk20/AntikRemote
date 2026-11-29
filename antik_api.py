"""Compatibility entry point. Prefer `uv run antik-api`; this runs antik_remote.api."""

from antik_remote.api import *  # noqa: F403
from antik_remote.api import main

if __name__ == "__main__":
    main()
