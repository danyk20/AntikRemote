import asyncio
import base64
import logging
import os
import socket
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Page, async_playwright
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout
from pydantic import BaseModel
from selenium.common.exceptions import WebDriverException

from antik_remote.browser_choice import (
    BRAVE_DEBUG_PORT,
    BRAVE_START_COMMAND,
    BrowserSetupError,
    brave_debug_ready,
    launch_options,
)
from antik_remote.catalog import Channel
from antik_remote.config import TAP_PORT, brave_wait_seconds, url_for
from antik_remote.keep_awake import KeepAwake
from antik_remote.native_browser import PLAY_BUTTON, NativeTab, start_driver
from antik_remote.safari_browser import SafariTab

BROWSER_ERRORS = (BrowserError, WebDriverException)
LOG = logging.getLogger(__name__)
SCHEDULE_JS = """() => {
    const header = [...document.querySelectorAll("div")].find(e =>
        e.className.toString().includes("font-semibold") && e.textContent.trim() === "Program");
    if (!header) return [];
    let box = header.parentElement;
    for (let i = 0; i < 3 && box.parentElement; i++) box = box.parentElement;
    const lines = box.innerText.split("\\n").map(l => l.trim()).filter(Boolean);
    const out = [];
    for (let i = 0; i < lines.length; i++) {
        const m = lines[i].match(/^(\\d{1,2})\\s*:\\s*(\\d{2})$/);
        if (!m) continue;
        const title = lines[i + 1] && lines[i + 1] !== "Prehrať" ? lines[i + 1] : "";
        if (title) out.push([m[1].padStart(2, "0") + ":" + m[2], title]);
    }
    return out;
}"""
FULLSCREEN_BUTTON = '.plyr [data-plyr="fullscreen"], .player [aria-label="Celá obrazovka"]'
ARM_FULLSCREEN = Path(__file__).with_name("player_fullscreen.js").read_text(encoding="utf-8")
TAP_SCRIPT = Path(__file__).with_name("player_tap.js")
_tap_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
_tap_socket.setblocking(False)


def _forward_tap_packet(_source, encoded: str) -> None:
    """Send one TV audio packet to the voice service over UDP on this Mac. Nobody listening is fine."""
    try:
        _tap_socket.sendto(base64.b64decode(encoded), ("127.0.0.1", TAP_PORT))
    except (OSError, ValueError):
        pass

State = Literal["idle", "loading", "playing", "paused", "buffering", "ended", "login_required",
                "unsupported_browser", "player_error", "outside_guide", "unavailable"]


class Status(BaseModel):
    state: State
    selected_channel: Channel | None = None
    playing_channel: Channel | None = None
    volume: int | None = None
    muted: bool | None = None
    fullscreen: bool | None = None


class AudioState(BaseModel):
    volume: int
    muted: bool


class AudioConflict(Exception):
    pass


class FullscreenConflict(Exception):
    pass


class PlaybackInterrupted(Exception):
    pass


# Check both ANTIK's selected guide entry and the visible player's media clock.
# Sampling inside the document lets us reject a replaced element or source.
OBSERVE = """async () => {
    if (location.origin !== 'https://webtv.sk' || !location.pathname.startsWith('/tv/'))
        return { url: location.href };
    const selected = () => document.querySelector('a[aria-current="page"][href^="/tv/"]')?.href;
    const url = location.href;
    const link = selected();
    const visible = el => el.getClientRects().length > 0;
    const fullscreenElement = () => document.fullscreenElement || document.webkitFullscreenElement;
    const media = () => Array.from(document.querySelectorAll('video'))
        .find(video => fullscreenElement()?.contains(video) || video.webkitDisplayingFullscreen || visible(video));
    const video = media();
    const fullscreen = () => {
        const element = fullscreenElement();
        if (element === document.documentElement && element.hasAttribute('data-antik-remote-fullscreen'))
            return true;
        return video ? Boolean(element?.contains(video) || video.webkitDisplayingFullscreen ||
            video.webkitPresentationMode === 'fullscreen') : null;
    };
    const result = state => ({
        state, url, link,
        volume: video ? Math.round(video.volume * 100) : null,
        muted: video ? video.muted : null,
        fullscreen: fullscreen(),
    });
    const unsupported = 'nepodporuje šifrované prehrávanie';
    if (document.body?.innerText.includes(unsupported))
        return result('unsupported_browser');
    if (!video) return result('loading');
    const previous = window.antikRemotePreviousMedia;
    if (previous?.path === location.pathname) {
        if (previous.video === video && previous.source === video.currentSrc)
            return { state: 'loading', url, link, fullscreen: fullscreen() };
        delete window.antikRemotePreviousMedia;
    }
    if (video.error) return result('player_error');
    if (video.ended) return result('ended');
    if (video.readyState === 0) return result('loading');
    if (video.paused) return result('paused');
    const start = video.currentTime;
    const source = video.currentSrc;
    await new Promise(resolve => setTimeout(resolve, 450));
    if (url !== location.href || link !== selected() || media() !== video || video.currentSrc !== source)
        return { state: 'loading', url: location.href, link: selected(), fullscreen: fullscreen() };
    if (video.error) return result('player_error');
    if (video.ended) return result('ended');
    if (video.paused) return result('paused');
    const advancing = !video.seeking && video.readyState >= 2 && video.currentTime > start;
    return result(advancing ? 'playing' : 'buffering');
}"""


async def wait_for_brave_debug(poll_seconds: float = 0.5) -> None:
    """Wait for Brave's remote-debugging port, e.g. right after a restart, up to ANTIK_BRAVE_WAIT seconds."""
    deadline = time.monotonic() + brave_wait_seconds()
    while not brave_debug_ready():
        if time.monotonic() >= deadline:
            raise BrowserSetupError(
                "Brave is not running with remote control. Quit Brave, then start it with: " + BRAVE_START_COMMAND)
        await asyncio.sleep(poll_seconds)


class Player:
    def __init__(self, profile: Path, *, browser: str, headless=False):
        self.profile = profile
        self.browser = browser
        self.headless = headless
        self.keep_awake = KeepAwake()
        self.runtime = None
        self.context: BrowserContext | None = None
        self.page: Page | NativeTab | SafariTab | None = None
        self.attached = False  # True when connected to the user's running Brave

    async def open(self):
        self.keep_awake.start()
        if self.page and not self.page.is_closed():
            return self.page
        if self.browser == "safari":
            self.page = await SafariTab.open()
            return self.page
        if self.browser not in {"chrome", "edge", "chromium", "brave"}:
            if self.page:
                await self.close()
            driver = await asyncio.to_thread(start_driver, self.browser, self.profile)
            self.page = NativeTab(driver)
            return self.page
        if self.runtime is None:
            self.runtime = await async_playwright().start()
        if self.attached and self.page is not None and not self.page.is_closed():
            # Reuse the player tab we already have, so a channel change happens in the same window.
            return self.page
        if self.browser == "brave" and self.context is None:
            await wait_for_brave_debug()
            attached = await self.runtime.chromium.connect_over_cdp(url_for(BRAVE_DEBUG_PORT))
            self.attached = True
            self.context = attached.contexts[0] if attached.contexts else await attached.new_context()
            self.page = self._existing_tab(self.context.pages)
            if self.page is None:
                self.page = await self.context.new_page()
            await self.page.add_init_script(path=Path(__file__).with_name("player_audio.js"))
            await self._install_tap(self.page)
            return self.page
        if self.context is None:
            ignored = ["--disable-component-update"]
            ctx = await self.runtime.chromium.launch_persistent_context(
                self.profile, **launch_options(self.browser), headless=self.headless, no_viewport=True,
                chromium_sandbox=True, ignore_default_args=ignored,
                timeout=15000,
            )
            self.context = ctx

            def disconnected():
                if self.context is ctx:
                    self.context = None
                    self.page = None

            ctx.on("close", disconnected)
        self.page = next((p for p in self.context.pages if p.url == "about:blank"), None)
        if self.page is None:
            self.page = await self.context.new_page()
        await self.page.add_init_script(path=Path(__file__).with_name("player_audio.js"))
        await self._install_tap(self.page)
        return self.page

    async def _install_tap(self, page) -> None:
        """Copy the TV sound to the voice service (see player_tap.js). Skipped with ANTIK_TV_TAP=0; never fails the player."""
        if os.environ.get("ANTIK_TV_TAP") == "0":
            return
        try:
            await page.expose_binding("antikRemoteTapSend", _forward_tap_packet)
        except BrowserError:
            pass  # already exposed on this page
        try:
            await page.add_init_script(path=TAP_SCRIPT)
            await page.evaluate(TAP_SCRIPT.read_text(encoding="utf-8"))  # an already open TV tab gets the tap too
        except BROWSER_ERRORS:
            LOG.warning("TV audio tap could not be installed", exc_info=True)

    def _existing_tab(self, pages):
        """Pick a tab to reuse: a tab already on a channel, else a blank tab, else any open tab. None if Brave has none."""
        from antik_remote.catalog import load_channels

        channel_urls = {c.url for c in load_channels().values()}
        for page in pages:
            if page.url in channel_urls:
                return page
        for page in pages:
            if page.url == "about:blank":
                return page
        return pages[0] if pages else None

    async def close(self):
        self.keep_awake.stop()
        try:
            if self.attached:
                # Attached to the user's Brave: leave the browser and its tabs running, and leave the channel showing.
                pass
            elif isinstance(self.page, (NativeTab, SafariTab)):
                await self.page.close()
            elif self.context:
                await self.context.close()
        finally:
            self.page = None
            self.context = None
            self.attached = False
            if self.runtime:
                await self.runtime.stop()
                self.runtime = None

    async def stop(self):
        self.keep_awake.stop()
        page = self.page
        if isinstance(page, (NativeTab, SafariTab)):
            await page.stop()
        elif page and not page.is_closed():
            if not self.attached:
                await page.close()
        self.page = None

    async def schedule(self) -> list[tuple[str, str]]:
        """Read the channel's Program list ("HH : MM" and title pairs) from the page. Read-only: no clicks."""
        page = self.page
        if (not page or page.is_closed()) and self.browser == "brave" and brave_debug_ready():
            page = await self.open()  # after a restart, attach to the tab Brave already has
        if not page or page.is_closed():
            return []
        raw = await page.evaluate(SCHEDULE_JS)
        return [(time, title) for time, title in raw]

    async def _open_language_menu(self, page) -> bool:
        """Open the player's Settings > Language pane with the keyboard. The track list exists only while this pane is open."""
        steps = [
            ("""() => { const b = document.querySelector('button[data-plyr="settings"]:not([role=menuitem])') || document.querySelector('.plyr [data-plyr="settings"]'); if (!b) return false; b.focus(); return document.activeElement === b; }""", "Enter"),
            ("""() => { const b = [...document.querySelectorAll('[role=menuitem][data-plyr="settings"]')].find(e => e.textContent.includes('Jazyk')); if (!b) return false; b.focus(); return document.activeElement === b; }""", "Enter"),
        ]
        for script, key in steps:
            if not await page.evaluate(script):
                await page.keyboard.press("Escape")
                return False
            await page.keyboard.press(key)
        return True

    async def set_audio_track(self, code: str) -> bool:
        """Choose an audio track in the player's settings: 'sk' for Slovak, 'mul' for the original. Keyboard only, no mouse clicks."""
        page = self.page
        if (not page or page.is_closed()) and self.browser == "brave" and brave_debug_ready():
            page = await self.open()  # after a restart, attach to the tab Brave already has
        if not page or page.is_closed():
            return False
        if not await self._open_language_menu(page):
            return False
        target = """code => { const b = [...document.querySelectorAll('#plyr-settings-1564-audioTrack button')].find(e => e.getAttribute('value') === code); if (!b) return false; b.focus(); return document.activeElement === b; }"""
        if not await page.evaluate(target, code):
            await page.keyboard.press("Escape")
            return False
        await page.keyboard.press("Enter")
        await page.keyboard.press("Escape")
        return True

    async def set_window_fullscreen(self, enabled: bool) -> bool:
        """Put Brave's own window into full screen (hides its toolbar) or back to normal. Uses the browser connection, no clicks."""
        page = self.page
        if not page or page.is_closed() or not self.attached:
            return False
        try:
            cdp = await self.context.new_cdp_session(page)
            window = await cdp.send("Browser.getWindowForTarget")
            state = "fullscreen" if enabled else "normal"
            await cdp.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": state}})
            return True
        except Exception:
            LOG.warning("could not change Brave window state", exc_info=True)
            return False

    async def audio_tracks(self) -> dict:
        """The offered audio tracks and which one is selected. Opens the Language pane with the keyboard and closes it again."""
        page = self.page
        if (not page or page.is_closed()) and self.browser == "brave" and brave_debug_ready():
            page = await self.open()  # after a restart, attach to the tab Brave already has
        if not page or page.is_closed():
            return {}
        if not await self._open_language_menu(page):
            return {}
        try:
            return await page.evaluate("""() => {
                const pane = document.getElementById('plyr-settings-1564-audioTrack');
                if (!pane) return {};
                const out = {};
                for (const b of pane.querySelectorAll('button[value]')) out[b.getAttribute('value')] = b.getAttribute('aria-checked') === 'true';
                return out;
            }""")
        finally:
            await page.keyboard.press("Escape")
            await page.keyboard.press("Escape")

    async def observe(self, channels: dict[str, Channel]) -> Status:
        page = self.page
        if (not page or page.is_closed()) and self.browser == "brave" and brave_debug_ready():
            # After a restart the player has no tab yet: attach to the tab Brave already has, so status is right at once.
            try:
                page = await self.open()
            except BrowserSetupError:
                return Status(state="idle")
        if not page or page.is_closed():
            return Status(state="idle")
        try:
            if isinstance(page, (NativeTab, SafariTab)):
                raw = await page.evaluate(OBSERVE)
            else:
                async with asyncio.timeout(3):
                    raw = await page.evaluate(OBSERVE)
        except (*BROWSER_ERRORS, TimeoutError):
            return Status(state="idle" if page.is_closed() else "unavailable")
        path = urlsplit(raw["url"])
        if path.netloc == "webtv.sk" and path.path.rstrip("/") == "/login":
            return Status(state="login_required")
        selected = channels.get(path.path.removeprefix("/tv/").rstrip("/"))
        if not selected or f"{path.scheme}://{path.netloc}{path.path}".rstrip("/") != selected.url:
            return Status(state="outside_guide")
        if (raw.get("link") or "").split("?")[0].rstrip("/") != selected.url:
            return Status(state="loading", fullscreen=raw.get("fullscreen"))
        state = raw["state"]
        return Status(state=state, selected_channel=selected,
                      playing_channel=selected if state == "playing" else None,
                      volume=raw.get("volume"), muted=raw.get("muted"),
                      fullscreen=raw.get("fullscreen"))

    async def click_player_button(self, selector: str, *, reveal_controls=False) -> bool:
        page = self.page
        if isinstance(page, (NativeTab, SafariTab)):
            return await page.click_visible(selector, reveal_controls=reveal_controls)
        if not page or page.is_closed():
            return False
        visible = ", ".join(part.strip() + ":visible" for part in selector.split(","))
        try:
            await page.bring_to_front()  # a click can only land if the player tab is in front
            if reveal_controls:
                try:
                    await page.locator(".plyr video:visible").first.hover(timeout=2000)
                except BrowserTimeout:
                    pass  # the controls may already be showing; the click below still decides
            # A header overlay covers the button, so a mouse click lands on the header. Focus the button and press
            # Enter instead: a real key press counts as user activation, and the overlay does not block it.
            focused = await page.evaluate(
                """selector => {
                    const button = [...document.querySelectorAll(selector)].find(e => e.offsetParent !== null);
                    if (!button) return false;
                    button.focus();
                    return document.activeElement === button;
                }""",
                selector,
            )
            if not focused:
                return False
            await page.keyboard.press("Enter")
            return True
        except BrowserTimeout as exc:
            LOG.warning("player click timed out for %s: %s", selector, exc)
            return False

    async def set_fullscreen(self, enabled: bool, channels: dict[str, Channel], *,
                             status: Status | None = None) -> Status:
        status = status or await self.observe(channels)
        if status.fullscreen is None or status.selected_channel is None:
            raise FullscreenConflict("Tune to a channel with a visible video first.")
        if status.fullscreen == enabled:
            return status

        page = self.page
        target = status.selected_channel
        path = urlsplit(target.url).path
        if enabled:
            # A real browser click supplies the user activation required by requestFullscreen().
            armed = await page.evaluate(ARM_FULLSCREEN, path)
            try:
                if not await self.click_player_button(FULLSCREEN_BUTTON, reveal_controls=True):
                    raise FullscreenConflict("The player fullscreen control is unavailable.")
            finally:
                if armed:
                    await page.evaluate("() => { delete document.documentElement.dataset.antikFullscreenPath; }")
        else:
            await page.evaluate("""path => {
                if (location.origin !== 'https://webtv.sk' || location.pathname !== path) return;
                const element = document.fullscreenElement || document.webkitFullscreenElement;
                if (element?.matches('video, .plyr, .player') || element?.querySelector('video')) {
                    const exit = document.exitFullscreen || document.webkitExitFullscreen;
                    return exit?.call(document);
                }
                const video = [...document.querySelectorAll('video')]
                    .find(video => video.webkitDisplayingFullscreen || video.webkitPresentationMode === 'fullscreen');
                video?.webkitExitFullscreen?.();
            }""", path)

        await self.set_window_fullscreen(enabled)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            status = await self.observe(channels)
            if status.selected_channel == target and status.fullscreen == enabled:
                return status
            await asyncio.sleep(0.15)
        raise FullscreenConflict("The browser did not report the requested player fullscreen state.")

    async def switch_in_fullscreen(self, target: Channel) -> bool:
        # Use ANTIK's in-page router. Reloading a document always exits element fullscreen.
        page = self.page
        try:
            return await page.evaluate("""url => {
                if (location.origin !== 'https://webtv.sk') return false;
                const link = [...document.querySelectorAll('a[href^="/tv/"]')]
                    .find(link => link.href === url);
                if (!link) return false;
                const video = document.querySelector('.player .plyr video');
                if (video) window.antikRemotePreviousMedia = {
                    video, source: video.currentSrc, path: link.pathname,
                };
                link.click();
                return true;
            }""", target.url)
        except BROWSER_ERRORS:
            return False

    async def change_audio(self, target: Channel, command: dict) -> AudioState | None:
        page = self.page
        if not page or page.is_closed():
            return None
        settings = await page.evaluate(
            """([command, path]) => window.antikRemoteAudio?.change(command, path)""",
            [command, urlsplit(target.url).path],
        )
        return AudioState(**settings) if settings else None

    async def tune(self, target: Channel, channels: dict[str, Channel], *,
                   deadline_reached: Callable[[], bool] | None = None) -> Status:
        def check_deadline():
            if deadline_reached and deadline_reached():
                raise PlaybackInterrupted

        current = await self.observe(channels)
        check_deadline()
        if current.playing_channel == target:
            return current
        # Capture manual adjustments too. Reapply after ANTIK's startup defaults.
        audio = None
        if current.selected_channel and current.volume is not None and current.muted is not None:
            audio = await self.change_audio(current.selected_channel, {})
        page = await self.open()
        check_deadline()
        routed = current.fullscreen and await self.switch_in_fullscreen(target)
        if not routed and isinstance(page, (NativeTab, SafariTab)):
            await page.navigate(target.url)
        elif not routed:
            await page.bring_to_front()
            try:
                await page.goto(target.url, wait_until="domcontentloaded", timeout=15000)
            except BrowserTimeout:
                pass  # The player may still finish mounting after navigation timed out.
        deadline = time.monotonic() + 14
        clicked = False
        while True:
            check_deadline()
            status = await self.observe(channels)
            if status.playing_channel == target:
                if audio and (status.volume != audio.volume or status.muted != audio.muted):
                    await self.change_audio(target, audio.model_dump())
                    status = await self.observe(channels)
                    if status.volume != audio.volume or status.muted != audio.muted:
                        raise AudioConflict("The player did not retain its audio settings.")
                if current.fullscreen and not status.fullscreen:
                    status = await self.set_fullscreen(True, channels, status=status)
                return status
            if status.state in {
                "login_required", "unsupported_browser", "player_error", "ended", "idle"
            }:
                return status
            if time.monotonic() >= deadline:
                return status
            if status.selected_channel == target and status.state in {"loading", "paused"} and not clicked:
                # Scope actions to the video player. The programme guide also has play buttons.
                clicked = await self.click_player_button(PLAY_BUTTON)
            await asyncio.sleep(0.35)
