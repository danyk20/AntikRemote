"""Compatibility entry point. Prefer `uv run antik-refresh-channels`; this runs antik_remote.refresh_channels."""

from antik_remote.refresh_channels import *  # noqa: F403
from antik_remote.refresh_channels import main

if __name__ == "__main__":
    main()
