"""MCP server that controls the ANTIK Remote API on the TV computer.

This is a thin HTTP client. Start the API separately with uv run --locked antik_api.py.
Run the MCP server over stdio with uv run --locked antik_mcp.py.
"""

import math
import os
from pathlib import Path
from typing import Literal

import httpx
from mcp.server.mcpserver import MCPServer

BROWSERS = Literal["default", "safari", "chrome", "edge", "firefox", "chromium", "brave", "opera", "vivaldi"]

PROJECT = Path(__file__).resolve().parent
mcp = MCPServer("antik")
client = httpx.AsyncClient(base_url=os.environ.get("ANTIK_URL", "http://127.0.0.1:8787"), timeout=70)


def token() -> str:
    value = os.environ.get("ANTIK_TOKEN", "").strip()
    if not value:
        path = PROJECT / ".antik-remote" / "token"
        if path.exists():
            value = path.read_text().strip()
    if not value:
        raise RuntimeError(
            "No ANTIK API token. Set ANTIK_TOKEN or create .antik-remote/token by starting antik_api.py once."
        )
    return value


async def call(method: str, path: str, **kwargs) -> dict | list | None:
    response = await client.request(method, path, headers={"Authorization": f"Bearer {token()}"}, **kwargs)
    if response.status_code == 204:
        return {"ok": True}
    if response.is_success:
        return response.json()
    raise RuntimeError(f"HTTP {response.status_code}: {response.text}")


@mcp.tool()
async def list_channels(query: str = "") -> list[dict]:
    """Search ANTIK channels by name or ID. Use this first to get valid channel IDs. Omit query to list all."""
    return await call("GET", "/v1/channels", params={"q": query})


@mcp.tool()
async def play_channel(channel_id: str) -> dict:
    """Tune to a channel. This can take up to about 60 seconds. Get IDs from list_channels first.

    Returns the playback status. A 409 or 504 error includes the observed status in its detail.
    """
    return await call("PUT", "/v1/playback/channel", json={"channel_id": channel_id})


@mcp.tool()
async def get_status() -> dict:
    """Get playback status. state is one of: idle, loading, playing, paused, buffering, ended,
    login_required, unsupported_browser, player_error, outside_guide, unavailable.
    playing_channel is set only when the requested channel is confirmed playing."""
    return await call("GET", "/v1/status")


@mcp.tool()
async def set_volume(volume: int) -> dict:
    """Set the player volume. volume is an integer from 0 to 100."""
    if not 0 <= volume <= 100:
        raise ValueError("volume must be between 0 and 100")
    return await call("PATCH", "/v1/audio", json={"volume": volume})


@mcp.tool()
async def change_volume(delta: int) -> dict:
    """Change the player volume by a signed number of percentage points, from -100 to 100."""
    if not -100 <= delta <= 100:
        raise ValueError("delta must be between -100 and 100")
    return await call("PATCH", "/v1/audio", json={"delta": delta})


@mcp.tool()
async def set_muted(muted: bool) -> dict:
    """Mute or unmute the player."""
    return await call("PATCH", "/v1/audio", json={"muted": muted})


@mcp.tool()
async def set_fullscreen(enabled: bool) -> dict:
    """Enter or leave fullscreen for the player. Requires a channel with visible video."""
    return await call("PUT", "/v1/fullscreen", json={"enabled": enabled})


@mcp.tool()
async def set_sleep_timer(minutes: float) -> dict:
    """Stop playback after the given number of minutes. minutes must be greater than 0.
    Setting a new timer replaces the old one."""
    if not (math.isfinite(minutes) and minutes > 0):
        raise ValueError("minutes must be a finite number greater than 0")
    return await call("PUT", "/v1/timer", json={"minutes": minutes})


@mcp.tool()
async def cancel_sleep_timer() -> dict:
    """Cancel the sleep timer if one is set."""
    return await call("DELETE", "/v1/timer")


@mcp.tool()
async def stop_playback() -> dict:
    """Stop playback. This is a workaround: the API has no stop endpoint, so it sets a sleep timer of
    about 1.2 seconds. The stop takes effect within 1 to 2 seconds."""
    return await call("PUT", "/v1/timer", json={"minutes": 0.02})


@mcp.tool()
async def get_browser() -> dict:
    """Get the browser selection: the requested browser, the resolved browser for the next tune,
    the active browser, and the available choices."""
    return await call("GET", "/v1/browser")


@mcp.tool()
async def set_browser(browser: BROWSERS) -> dict:
    """Select the browser used for the next tune. Use default to follow the system default.
    The selection is saved and persists across API restarts, unless the API was started with an explicit --browser."""
    return await call("PUT", "/v1/browser", json={"browser": browser})


if __name__ == "__main__":
    mcp.run()
