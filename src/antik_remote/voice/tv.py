"""Mute the ANTIK player while a command is being recorded, then restore its previous mute state.

Only the mute state is changed. If the API cannot be reached, the listener keeps working without muting.
"""

import httpx

import antik_remote.client as antik_client
from antik_remote.client import DEFAULT_URL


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

    def forget(self) -> None:
        """A command changed the TV sound itself (mute, volume): keep its result instead of restoring."""
        self._restore_to = None

    def restore(self) -> None:
        if self._restore_to is None:
            return
        try:
            self._client.patch("/v1/audio", json={"muted": self._restore_to}, headers=self._headers()).raise_for_status()
        except (httpx.HTTPError, RuntimeError):
            pass
        finally:
            self._restore_to = None


class SystemMute:
    """Mute the whole Mac output while a command is recorded, then restore it. Works for any app, including Brave."""

    def __init__(self, run=None):
        self._run = run or _osascript
        self._restore_to: bool | None = None

    def _muted(self) -> bool:
        return self._run("output muted of (get volume settings)").strip() == "true"

    def mute_for_command(self) -> bool:
        """Mute the speakers. Returns True when they are muted afterwards. A Multi-Output Device (used to send the
        TV to BlackHole) has no system mute, so this returns False there and the caller mutes the player instead."""
        try:
            was_muted = self._muted()
            if not was_muted:
                self._run("set volume output muted true")
                self._restore_to = False
                return self._muted()
            return True
        except (OSError, RuntimeError):
            self._restore_to = None
            return False

    def mute_hold(self) -> None:
        """Mute and keep it muted until restore(), e.g. while waiting for a yes or no answer."""
        try:
            self._run("set volume output muted true")
            self._restore_to = False
        except (OSError, RuntimeError):
            self._restore_to = None

    def restore(self) -> None:
        if self._restore_to is None:
            return
        try:
            self._run(f"set volume output muted {'true' if self._restore_to else 'false'}")
        except (OSError, RuntimeError):
            pass
        finally:
            self._restore_to = None

    def unmute_for_speech(self) -> None:
        """Speech must be audible: unmute the system output even if an earlier question left it muted."""
        try:
            if self._muted():
                self._run("set volume output muted false")
        except (OSError, RuntimeError):
            pass


def _osascript(script: str) -> str:
    import subprocess

    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout
