"""Control one dedicated tab in the user's regular Safari session."""
import asyncio
import json
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from selenium.common.exceptions import WebDriverException

AUDIO = Path(__file__).with_name("player_audio.js").read_text(encoding="utf-8")


class SafariError(WebDriverException):
    pass


def post_mouse_event(x, y, kind):
    app = Path(sys.base_prefix) / "Resources/Python.app"
    helper = Path(__file__).with_name("safari_mouse.py")
    if not app.exists():
        raise SafariError(f"Python application not found at {app}.")
    with tempfile.TemporaryDirectory(prefix="antik-mouse-", dir="/private/tmp") as directory:
        result_path = Path(directory) / "result.json"
        try:
            completed = subprocess.run(
                ["/usr/bin/open", "-g", "-n", "-W", "-a", str(app), "--args",
                 "-c", helper.read_text(encoding="utf-8"), str(result_path), str(x), str(y), str(kind)],
                capture_output=True, text=True, timeout=20,
            )
            if completed.returncode or not result_path.exists():
                raise SafariError("The macOS fullscreen click helper could not start.")
            result = json.loads(result_path.read_text())
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise SafariError("The macOS fullscreen click helper failed.") from exc
        if result.get("error"):
            raise SafariError(result["error"])


SCRIPT = '''
on run argv
    set actionName to item 1 of argv
    tell application "Safari"
        if actionName is "open" then
            activate
            -- Let Safari finish restoring windows before choosing the TV tab.
            delay 2
            if (count of windows) is 0 then make new document
            set targetWindow to front window
            set newTab to make new tab at end of tabs of targetWindow with properties {URL:"https://webtv.sk/"}
            set current tab of targetWindow to newTab
            activate
            return (id of targetWindow as text) & "," & (index of newTab as text)
        end if
        set windowID to (item 2 of argv) as integer
        if actionName is "initialize" then
            if not (exists window id windowID) then return "__closed__"
            set targetTab to tab ((item 3 of argv) as integer) of window id windowID
        else
            set targetTab to missing value
            repeat with candidateWindow in windows
                repeat with candidateTab in tabs of candidateWindow
                    set pageURL to URL of candidateTab
                    if pageURL starts with "https://webtv.sk/" then
                        try
                            if (do JavaScript "window.name" in candidateTab) is item 4 of argv then
                                set targetTab to candidateTab
                                set windowID to id of candidateWindow
                                exit repeat
                            end if
                        end try
                    end if
                end repeat
                if targetTab is not missing value then exit repeat
            end repeat
            if targetTab is missing value then return "__closed__"
        end if
        if actionName is "navigate" then
            set URL of targetTab to item 5 of argv
            return "ok"
        else if actionName is "focus" then
            set current tab of window id windowID to targetTab
            set index of window id windowID to 1
            activate
            set {leftEdge, topEdge, rightEdge, bottomEdge} to bounds of window id windowID
            return (leftEdge as text) & "," & (topEdge as text) & "," & (rightEdge as text) & "," & (bottomEdge as text)
        else if actionName is "close" then
            close targetTab
            return "ok"
        else if actionName is "evaluate" then
            return do JavaScript (item 5 of argv) in targetTab
        else if actionName is "initialize" then
            return do JavaScript (item 5 of argv) in targetTab
        end if
    end tell
end run
'''


def run_script(*arguments):
    try:
        result = subprocess.run(["/usr/bin/osascript", "-e", SCRIPT, "--", *map(str, arguments)],
                                capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired as exc:
        raise SafariError("Safari did not respond to the Apple Events request.") from exc
    if result.returncode:
        raise SafariError(result.stderr.strip() or "Safari automation failed")
    return result.stdout.strip()


class SafariTab:
    def __init__(self, window_id, tab_index):
        self.window_id = window_id
        self.tab_index = tab_index
        self.marker = "antik-remote-" + uuid.uuid4().hex
        self.closed = False

    @classmethod
    async def open(cls):
        location = await asyncio.to_thread(run_script, "open")
        window_id, tab_index = location.split(",")
        tab = cls(window_id, tab_index)
        await tab.command("initialize", "window.name = " + json.dumps(tab.marker))
        return tab

    def is_closed(self):
        return self.closed

    async def command(self, action, value=""):
        result = await asyncio.to_thread(run_script, action, self.window_id, self.tab_index, self.marker, value)
        if result == "__closed__":
            self.closed = True
            raise SafariError("The managed Safari window was closed.")
        return result

    async def navigate(self, url):
        await self.command("navigate", url)

    async def evaluate(self, expression, *args):
        # Safari's AppleScript returns synchronously. Poll a page-side result for
        # asynchronous expressions such as the media-clock observation.
        task = "antik_" + uuid.uuid4().hex
        script = (
            AUDIO + "\n" +
            "window[" + json.dumps(task) + "] = {pending:true};\n" +
            "Promise.resolve().then(() => (" + expression + ")(..." +
            json.dumps(args) + ")).then(value => window[" + json.dumps(task) +
            "]={value}, error => window[" + json.dumps(task) +
            "]={error:String(error)}); 'started';"
        )
        await self.command("evaluate", script)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            result = await self.command("evaluate", "JSON.stringify(window[" + json.dumps(task) + "] || {error:'page changed'})")
            try:
                data = json.loads(result)
            except json.JSONDecodeError as exc:
                raise SafariError("The Safari tab navigated away from ANTIK WebTV.") from exc
            if data.get("pending"):
                await asyncio.sleep(.1)
                continue
            if "error" in data:
                raise SafariError(data["error"])
            return data.get("value")
        raise SafariError("Safari did not return a result in time.")

    async def click_visible(self, selector, *, reveal_controls=False):
        if reveal_controls:
            bounds = [int(value) for value in (await self.command("focus")).split(",")]
            coordinates = await self.evaluate("""() => {
                const video = document.querySelector('.player video');
                if (!video || document.hidden || !document.hasFocus()) return null;
                const rect = video.getBoundingClientRect();
                return {x: rect.left + rect.width / 2,
                        y: outerHeight - innerHeight + rect.top + rect.height / 2};
            }""")
            if not coordinates:
                return False
            await asyncio.to_thread(post_mouse_event, bounds[0] + coordinates["x"],
                                    bounds[1] + coordinates["y"], 5)
            target = None
            for _ in range(10):
                await asyncio.sleep(0.2)
                target = await self.evaluate("""selector => {
                const button = document.querySelector(selector);
                if (!button || document.hidden || !document.hasFocus()) return null;
                const rect = button.getBoundingClientRect();
                const x = rect.left + rect.width / 2;
                const y = rect.top + rect.height / 2;
                const top = document.elementFromPoint(x, y);
                if (!rect.width || !rect.height || !button.contains(top)) return null;
                return {x, y: outerHeight - innerHeight + y};
                }""", selector)
                if target:
                    break
            if not target:
                return False
            x, y = bounds[0] + target["x"], bounds[1] + target["y"]
            await asyncio.to_thread(post_mouse_event, x, y, 5)
            await asyncio.to_thread(post_mouse_event, x, y, 1)
            await asyncio.to_thread(post_mouse_event, x, y, 2)
            return True

        # Site play controls accept a scripted click when autoplay is permitted.
        return await self.evaluate("""selector => {
            const button = document.querySelector(selector);
            if (!button) return false;
            button.click();
            return true;
        }""", selector)

    async def close(self):
        # The window is app-owned, but can contain tabs added by the user.
        if not self.closed:
            await self.command("close")
            self.closed = True

    async def stop(self):
        await self.close()
