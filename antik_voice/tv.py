"""Mute the ANTIK player while a command is being recorded, then restore its previous mute state.

Only the mute state is changed. If the API cannot be reached, the listener keeps working without muting.
"""

import httpx

import antik_client
from antik_client import DEFAULT_URL


class TvAudio:
    def __init__(self, base_url: str = DEFAULT_URL, client: httpx.Client | None = None):
        self._client = client or httpx.Client(base_url=base_url, timeout=5)
        self._restore_to: bool | None = None  # muted state to restore, or None if we did not mute

    def _headers(self):
        return {"Authorization": f"Bearer {antik_client.token()}"}

    def mute_for_command(self) -> None:
        try:
            status = self._client.get("/v1/status", headers=self._headers())
            status.raise_for_status()
            was_muted = status.json().get("muted")
            if was_muted is False:
                self._client.patch("/v1/audio", json={"muted": True}, headers=self._headers()).raise_for_status()
                self._restore_to = False
        except (httpx.HTTPError, RuntimeError):
            self._restore_to = None  # could not mute: do nothing

    def restore(self) -> None:
        if self._restore_to is None:
            return
        try:
            self._client.patch("/v1/audio", json={"muted": self._restore_to}, headers=self._headers()).raise_for_status()
        except (httpx.HTTPError, RuntimeError):
            pass
        finally:
            self._restore_to = None
