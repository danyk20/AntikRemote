"""Run the ANTIK Remote API on the TV computer with uv run antik_api.py."""

import argparse
import asyncio
import logging
import os
import secrets
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from antik_remote import __version__
from antik_remote.browser_choice import (
    CHOICES,
    BrowserChoice,
    BrowserSetupError,
    configured_choice,
    load_selection,
    resolve_browser,
    save_selection,
)
from antik_remote.catalog import Channel, load_channels, search
from antik_remote.config import API_PORT
from antik_remote.paths import DATA_DIR
from antik_remote.player import (
    BROWSER_ERRORS,
    AudioConflict,
    AudioState,
    FullscreenConflict,
    PlaybackInterrupted,
    Player,
    Status,
)
from antik_remote.safari_browser import SafariError
from antik_remote.sleep_timer import SleepTimer, TimerStatus

DATA = DATA_DIR
LOG = logging.getLogger("uvicorn.error")


def api_token(directory: Path) -> str:
    token_path = directory / "token"
    if not token_path.exists():
        # Publish the complete, owner-readable token even if two startups race.
        with tempfile.NamedTemporaryFile(mode="w", dir=directory) as temporary:
            temporary.write(secrets.token_urlsafe(32) + "\n")
            temporary.flush()
            os.chmod(temporary.name, 0o600)
            try:
                os.link(temporary.name, token_path)
            except FileExistsError:
                pass
    mode = token_path.stat().st_mode & 0o777
    if mode & 0o077:
        LOG.warning("API token file %s was readable by others (mode %o); restricting it to 0600", token_path, mode)
        os.chmod(token_path, 0o600)
    token = token_path.read_text().strip()
    if not token.isascii() or len(token) < 32:
        raise ValueError(f"Invalid API credential in {token_path}")
    return token


class Tune(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel_id: str = Field(min_length=1, max_length=128)


class AudioCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SetVolume(AudioCommand):
    volume: int = Field(ge=0, le=100, description="Player volume in percent")


class AdjustVolume(AudioCommand):
    delta: int = Field(ge=-100, le=100, description="Signed change in percentage points")


class SetMuted(AudioCommand):
    muted: bool


class SelectBrowser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    browser: BrowserChoice


class SetFullscreen(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class SetTimer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    minutes: float = Field(gt=0, allow_inf_nan=False)


class PlaybackStatus(Status):
    timer: TimerStatus | None = None
    version: str = __version__


def create_app(directory: Path = DATA, browser: str | None = None) -> FastAPI:
    # Startup precedence: explicit --browser > saved API selection > ANTIK_BROWSER > default.
    explicit = browser is not None
    choice = browser or configured_choice()
    player: Player | None = None
    lock = asyncio.Lock()
    timer = SleepTimer(directory / "state.sqlite3")

    async def expire_timer() -> bool:
        if not timer.due():
            return False
        if player:
            try:
                await player.stop()
            except BROWSER_ERRORS as exc:
                raise HTTPException(503, "The sleep timer expired but the browser could not be stopped.") from exc
        timer.set_deadline(None)
        return True

    @asynccontextmanager
    async def playback_lock():
        async with lock:
            await expire_timer()
            yield

    async def resolve(name):
        try:
            return await asyncio.to_thread(resolve_browser, name)
        except BrowserSetupError as exc:
            raise HTTPException(503, detail=str(exc)) from exc

    def selection(resolved):
        active = player.browser if player and player.page and not player.page.is_closed() else None
        return {"browser": choice, "resolved": resolved, "active": active, "choices": CHOICES}

    async def ensure_player() -> Player | None:
        """The player for the chosen browser, created on demand so status and fullscreen work right after a restart."""
        nonlocal player
        if player is None:
            try:
                name = await resolve(choice)
            except HTTPException:
                return None
            player = Player(directory / f"{name}-profile", browser=name)
        return player

    @asynccontextmanager
    async def lifespan(app):
        nonlocal choice
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        app.state.token = api_token(directory)
        timer.load()
        if not explicit:
            choice = load_selection(directory / "state.sqlite3") or choice
        await expire_timer()
        stopping = False

        async def watch_timer():
            while not stopping:
                timer.changed.clear()
                seconds = timer.seconds_left()
                if seconds is None:
                    await timer.changed.wait()
                elif seconds > 0:
                    # Recheck wall time on wake, even if the event loop clock paused.
                    try:
                        await asyncio.wait_for(timer.changed.wait(), timeout=min(seconds, 1))
                    except TimeoutError:
                        pass
                else:
                    try:
                        async with lock:
                            await expire_timer()
                    except (HTTPException, sqlite3.Error):
                        LOG.exception("Sleep timer stop failed. Retrying.")
                        await asyncio.sleep(1)

        watcher = asyncio.create_task(watch_timer())
        try:
            yield
        finally:
            stopping = True
            timer.changed.set()
            await watcher
            if player:
                await player.close()

    bearer = HTTPBearer(auto_error=False)

    def authorize(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        token = credentials.credentials if credentials else ""
        if not secrets.compare_digest(token.encode(), app.state.token.encode()):
            raise HTTPException(401, "Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})

    app = FastAPI(title="ANTIK Remote", lifespan=lifespan)
    # Every route on this router needs the bearer token. /v1/health is registered on the app and stays open.
    protected = APIRouter(dependencies=[Depends(authorize)])

    @app.get("/v1/health")
    def health():
        return {"status": "ok", "version": __version__}

    @protected.get("/v1/browser")
    async def get_browser():
        async with lock:
            return selection(await resolve(choice))

    @protected.put("/v1/browser")
    async def set_browser(request: SelectBrowser):
        nonlocal choice
        async with lock:
            resolved = await resolve(request.browser)
            save_selection(directory / "state.sqlite3", request.browser)
            choice = request.browser
            return selection(resolved)

    @protected.get("/v1/channels", response_model=list[Channel])
    async def channels(q: Annotated[str, Query(max_length=150)] = ""):
        return search(load_channels(), q)

    @protected.get("/v1/schedule")
    async def schedule():
        """Upcoming programmes for the channel that is playing, as read from the channel page."""
        async with playback_lock():
            current = await ensure_player()
            if current is None:
                return []
            try:
                items = await current.schedule()
            except BROWSER_ERRORS:
                raise HTTPException(503, "Browser unavailable")
            return [{"time": time, "title": title} for time, title in items]

    @protected.get("/v1/audio-track")
    async def get_audio_track():
        """The channel's audio tracks and which one is selected."""
        async with playback_lock():
            current = await ensure_player()
            if current is None:
                return {}
            return await current.audio_tracks()

    @protected.put("/v1/audio-track")
    async def audio_track(request: dict):
        """Choose the channel's audio track: 'sk' (Slovak) or 'mul' (original)."""
        code = request.get("code")
        if code not in {"sk", "mul"}:
            raise HTTPException(400, "code must be sk or mul")
        async with playback_lock():
            current = await ensure_player()
            if current is None or not await current.set_audio_track(code):
                raise HTTPException(409, "The channel's audio track could not be changed.")
            return {"code": code, "tracks": await current.audio_tracks()}

    @protected.get("/v1/status", response_model=PlaybackStatus)
    async def status():
        async with playback_lock():
            current = await ensure_player()
            observed = await current.observe(load_channels()) if current else Status(state="idle")
            if await expire_timer():
                observed = Status(state="idle")
            return PlaybackStatus(**observed.model_dump(), timer=timer.status())

    @protected.put("/v1/timer", response_model=TimerStatus)
    async def set_timer(request: SetTimer):
        async with playback_lock():
            try:
                deadline = datetime.now(UTC) + timedelta(minutes=request.minutes)
            except OverflowError as exc:
                raise HTTPException(422, "Timer duration is too large.") from exc
            timer.set_deadline(deadline)
            return timer.status()

    @protected.delete("/v1/timer", status_code=204)
    async def cancel_timer():
        async with playback_lock():
            timer.set_deadline(None)

    @protected.put("/v1/fullscreen", response_model=Status, responses={
        409: {"description": "Fullscreen unavailable"}, 503: {"description": "Browser unavailable"},
    })
    async def fullscreen(request: SetFullscreen):
        async with playback_lock():
            current = await ensure_player()
            if current is None:
                raise HTTPException(409, "Tune to a channel with a visible video first.")
            try:
                return await current.set_fullscreen(request.enabled, load_channels())
            except FullscreenConflict as exc:
                raise HTTPException(409, detail=str(exc)) from exc
            except BROWSER_ERRORS as exc:
                raise HTTPException(503, "Browser unavailable during fullscreen adjustment.") from exc

    @protected.patch("/v1/audio", response_model=AudioState, responses={
        409: {"description": "No active channel player"}, 503: {"description": "Browser unavailable"},
    })
    async def change_audio(request: SetVolume | AdjustVolume | SetMuted):
        async with playback_lock():
            status = await player.observe(load_channels()) if player else Status(state="idle")
            if status.selected_channel and status.volume is not None:
                try:
                    audio = await player.change_audio(status.selected_channel, request.model_dump())
                except BROWSER_ERRORS:
                    raise HTTPException(503, "Browser unavailable during audio adjustment.")
                if audio is not None:
                    return audio
            raise HTTPException(409, "Tune to a channel with a visible player first.")

    @protected.put("/v1/playback/channel", response_model=Status, responses={
        404: {"description": "Unknown channel ID"}, 409: {"description": "Playback blocked"},
        503: {"description": "Browser unavailable"}, 504: {"description": "Playback unconfirmed"},
    })
    async def tune(request: Tune):
        nonlocal player
        catalog = load_channels()
        target = catalog.get(request.channel_id)
        if target is None:
            raise HTTPException(404, "Unknown channel ID")
        async with playback_lock():
            name = await resolve(choice)
            candidate = player if player and player.browser == name else Player(
                directory / f"{name}-profile", browser=name)
            try:
                observed = await candidate.tune(target, catalog, deadline_reached=timer.due)
                if player and candidate is not player and observed.playing_channel == target:
                    old = await player.observe(catalog)
                    if old.volume is not None and old.muted is not None:
                        await candidate.change_audio(target, {"volume": old.volume, "muted": old.muted})
                        observed = await candidate.observe(catalog)
                        if (observed.volume, observed.muted) != (old.volume, old.muted):
                            raise AudioConflict("The new browser did not retain the audio settings.")
                    if old.fullscreen and not observed.fullscreen:
                        observed = await candidate.set_fullscreen(True, catalog, status=observed)
                if candidate is not player and (player is None or observed.playing_channel == target):
                    previous, player = player, candidate
                    if previous:
                        await previous.close()
            except PlaybackInterrupted as exc:
                raise HTTPException(409, "The sleep timer expired during the channel switch.") from exc
            except (AudioConflict, FullscreenConflict) as exc:
                raise HTTPException(409, detail=str(exc))
            except BrowserSetupError as exc:
                raise HTTPException(503, detail=str(exc)) from exc
            except SafariError as exc:
                raise HTTPException(503, detail=f"Safari control failed: {exc.msg}") from exc
            except BROWSER_ERRORS:
                raise HTTPException(503, f"{name} unavailable. Check the browser and TV desktop session.")
            finally:
                try:
                    if candidate is not player:
                        await candidate.close()
                finally:
                    expired = await expire_timer()
            if expired:
                raise HTTPException(409, "The sleep timer expired during the channel switch.")
        if observed.playing_channel != target:
            code = 409 if observed.state in {"unsupported_browser", "login_required", "player_error", "ended"} else 504
            raise HTTPException(code, detail=observed.model_dump())
        return observed

    app.include_router(protected)
    return app


app = create_app()


def main(argv=None) -> None:
    # One worker owns one Chrome profile and serializes player commands.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=CHOICES, default=None)
    # Localhost by default. Pass --host 0.0.0.0 only if the LAN must reach the API directly.
    parser.add_argument("--host", default="127.0.0.1", help="address to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=API_PORT)
    args = parser.parse_args(argv)
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        LOG.warning("API reachable from the network without TLS; protect the port with a firewall.")
    from antik_remote.voice.models import install_all_in_background

    install_all_in_background()  # voice and command models download in the background on first start
    uvicorn.run(create_app(browser=args.browser), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
