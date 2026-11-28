"""Resolve a playback browser from the desktop's HTTPS association."""
import os
import subprocess
import sys
from typing import Literal, get_args

BrowserChoice = Literal["default", "safari", "chrome", "edge", "firefox", "chromium"]
CHOICES = get_args(BrowserChoice)
CHANNEL = {"chrome": "chrome", "edge": "msedge", "chromium": "chromium"}


class BrowserSetupError(Exception):
    pass


def https_handler() -> str:
    if sys.platform == "darwin":
        script = """
            ObjC.import('AppKit');
            const url = $.NSURL.URLWithString('https://webtv.sk/');
            const app = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL(url);
            ObjC.unwrap($.NSBundle.bundleWithURL(app).bundleIdentifier);
        """
        command = ["/usr/bin/osascript", "-l", "JavaScript", "-e", script]
    elif sys.platform == "win32":
        import winreg
        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as settings:
            return winreg.QueryValueEx(settings, "ProgId")[0]
    else:
        command = ["xdg-settings", "get", "default-web-browser"]
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=5).stdout.strip()


def resolve_browser(choice: str) -> str:
    if choice == "default":
        try:
            handler = https_handler().lower()
        except (OSError, subprocess.SubprocessError) as exc:
            raise BrowserSetupError("Cannot detect the default browser. Select one explicitly.") from exc
        names = {
            "com.apple.safari": "safari",
            "com.google.chrome": "chrome", "google-chrome.desktop": "chrome", "chromehtml": "chrome",
            "com.microsoft.edgemac": "edge", "microsoft-edge.desktop": "edge", "msedgehtm": "edge",
            "org.mozilla.firefox": "firefox", "firefox.desktop": "firefox",
            "firefox_firefox.desktop": "firefox", "org.mozilla.firefox.desktop": "firefox",
            "org.chromium.chromium": "chromium", "chromium.desktop": "chromium",
            "chromium-browser.desktop": "chromium",
        }
        # Windows Firefox and some Chrome registrations include an installation suffix.
        if handler.startswith(("firefoxurl-", "chromehtml.")):
            return "firefox" if handler.startswith("firefoxurl-") else "chrome"
        choice = names.get(handler, handler)
    if choice not in CHOICES[1:]:
        raise BrowserSetupError(f"Unsupported browser '{choice}'. Choose one of {', '.join(CHOICES[1:])}.")
    if choice == "safari" and sys.platform != "darwin":
        raise BrowserSetupError("Safari playback requires macOS.")
    return choice


def configured_choice() -> str:
    return os.environ.get("ANTIK_BROWSER", "default")
