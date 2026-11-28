"""Shared HTTP client for the ANTIK Remote API.

Used by the MCP server and the voice daemon so both authenticate and map errors the same way.
"""

import os
from pathlib import Path

import httpx

PROJECT = Path(__file__).resolve().parent
DEFAULT_URL = "http://127.0.0.1:8787"


def make_client(base_url: str | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url or os.environ.get("ANTIK_URL", DEFAULT_URL), timeout=70)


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


async def call(client: httpx.AsyncClient, method: str, path: str, **kwargs) -> dict | list | None:
    response = await client.request(method, path, headers={"Authorization": f"Bearer {token()}"}, **kwargs)
    if response.status_code == 204:
        return {"ok": True}
    if response.is_success:
        return response.json()
    raise RuntimeError(f"HTTP {response.status_code}: {response.text}")
