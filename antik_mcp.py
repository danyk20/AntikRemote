"""Compatibility entry point. Prefer `uv run antik-mcp`; this runs antik_remote.mcp_server."""

from antik_remote.mcp_server import *  # noqa: F403
from antik_remote.mcp_server import main

if __name__ == "__main__":
    main()
