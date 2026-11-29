"""Resolve a playback browser from the desktop's HTTPS association."""
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Literal, get_args

from antik_remote.config import BRAVE_PORT, url_for

# Browsers that can play the DRM-protected streams. Chromium's open-source build ships without Widevine.
BrowserChoice = Literal["default", "safari", "chrome", "edge", "firefox", "chromium", "brave", "opera", "vivaldi"]
CHOICES = get_args(BrowserChoice)
CHANNEL = {"chrome": "chrome", "edge": "msedge", "chromium": "chromium"}

# Chromium-based browsers without a Playwright channel are launched from their own executable.
# Each entry lists install locations per platform and the HTTPS handler identifiers the OS reports.
CHROMIUM_APPS = {
    "brave": {
        "darwin": ["/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                   "~/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"],
        "win32": [r"BraveSoftware\Brave-Browser\Application\brave.exe"],
        "linux": ["brave-browser", "brave"],
        "handlers": ["com.brave.browser", "brave-browser.desktop", "brave.desktop", "bravehtml"],
    },
    "opera": {
        "darwin": ["/Applications/Opera.app/Contents/MacOS/Opera",
                   "~/Applications/Opera.app/Contents/MacOS/Opera"],
        "win32": [r"Programs\Opera\launcher.exe", r"Opera\launcher.exe"],
        "linux": ["opera"],
        "handlers": ["com.operasoftware.opera", "opera.desktop", "operastable"],
    },
    "vivaldi": {
        "darwin": ["/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
                   "~/Applications/Vivaldi.app/Contents/MacOS/Vivaldi"],
        "win32": [r"Vivaldi\Application\vivaldi.exe"],
        "linux": ["vivaldi-stable", "vivaldi"],
        "handlers": ["com.vivaldi.vivaldi", "vivaldi-stable.desktop", "vivaldi.desktop", "vivaldihtm"],
    },
}
HANDLER_NAMES = {
    "com.apple.safari": "safari",
    "com.google.chrome": "chrome", "google-chrome.desktop": "chrome", "chromehtml": "chrome",
    "com.microsoft.edgemac": "edge", "microsoft-edge.desktop": "edge", "msedgehtm": "edge",
    "org.mozilla.firefox": "firefox", "firefox.desktop": "firefox",
    "firefox_firefox.desktop": "firefox", "org.mozilla.firefox.desktop": "firefox",
    "org.chromium.chromium": "chromium", "chromium.desktop": "chromium",
    "chromium-browser.desktop": "chromium",
    **{handler: name for name, app in CHROMIUM_APPS.items() for handler in app["handlers"]},
}


class BrowserSetupError(Exception):
    pass


def launch_options(choice: str) -> dict:
    """Keyword arguments for Playwright's chromium.launch* calls."""
    if choice in CHANNEL:
        return {"channel": CHANNEL[choice]}
    if choice in CHROMIUM_APPS:
        return {"executable_path": chromium_executable(choice)}
    raise BrowserSetupError(f"Browser '{choice}' is not Chromium-based.")


def chromium_executable(choice: str) -> str:
    app = CHROMIUM_APPS[choice]
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform == "win32" else "linux"
    if platform == "win32":
        roots = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for root in filter(None, roots):
            for relative in app["win32"]:
                path = Path(root) / relative
                if path.is_file():
                    return str(path)
    elif platform == "darwin":
        for candidate in app["darwin"]:
            path = Path(candidate).expanduser()
            if path.is_file():
                return str(path)
    else:
        for name in app["linux"]:
            if found := shutil.which(name):
                return found
    raise BrowserSetupError(f"{choice.capitalize()} is not installed in a standard location. Select another browser.")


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
        # Windows Firefox and some Chrome registrations include an installation suffix.
        if handler.startswith(("firefoxurl-", "chromehtml.")):
            return "firefox" if handler.startswith("firefoxurl-") else "chrome"
        choice = HANDLER_NAMES.get(handler, handler)
    if choice not in CHOICES[1:]:
        raise BrowserSetupError(f"Unsupported browser '{choice}'. Choose one of {', '.join(CHOICES[1:])}.")
    if choice == "safari" and sys.platform != "darwin":
        raise BrowserSetupError("Safari playback requires macOS.")
    return choice


def configured_choice() -> str:
    return os.environ.get("ANTIK_BROWSER", "default")


def _selection_database(path: Path) -> sqlite3.Connection:
    database = sqlite3.connect(path)
    with database:
        database.execute("""
            CREATE TABLE IF NOT EXISTS browser_selection (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                browser TEXT NOT NULL
            )
        """)
    return database


def load_selection(path: Path) -> str | None:
    """Return the browser last selected through the API, or None if none was saved."""
    with closing(_selection_database(path)) as database:
        row = database.execute("SELECT browser FROM browser_selection WHERE id = 1").fetchone()
    return row[0] if row and row[0] in CHOICES else None


def save_selection(path: Path, choice: str):
    if choice not in CHOICES:
        raise BrowserSetupError(f"Unsupported browser '{choice}'.")
    with closing(_selection_database(path)) as database, database:
        database.execute(
            "INSERT OR REPLACE INTO browser_selection (id, browser) VALUES (1, ?)",
            (choice,),
        )


# Brave's everyday profile: the app uses it for playback, so your existing logins work.
# Brave must be fully quit while the app plays, because a Chromium profile can only be open in one place.
BRAVE_USER_DATA = {
    "darwin": "~/Library/Application Support/BraveSoftware/Brave-Browser",
    "win32": r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data",
    "linux": "~/.config/BraveSoftware/Brave-Browser",
}
BRAVE_PROFILE_ARGS = ["--profile-directory=Default"]


def brave_user_data_dir() -> Path:
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform == "win32" else "linux"
    return Path(os.path.expandvars(BRAVE_USER_DATA[platform])).expanduser()


def brave_running() -> bool:
    """True when the Brave main process is running (helper processes do not count)."""
    if sys.platform == "darwin":
        pattern = "MacOS/Brave Browser$"
    elif sys.platform == "win32":
        pattern = "brave.exe"
    else:
        pattern = "brave-browser|/brave$"
    try:
        result = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, check=False)
    except OSError:
        return False
    return result.returncode == 0


# Brave is controlled through its remote-debugging port, so the app uses your normal running Brave and profile.
BRAVE_DEBUG_PORT = BRAVE_PORT
# Start through macOS (open), not the binary from Terminal: a Terminal launch cannot unlock the saved passwords.
BRAVE_START_COMMAND = f'open -a "Brave Browser" --args --remote-debugging-port={BRAVE_DEBUG_PORT}'


def brave_debug_ready(port: int = BRAVE_PORT) -> bool:
    """True when a Brave started with remote debugging answers on localhost."""
    import urllib.request

    try:
        with urllib.request.urlopen(f"{url_for(port)}/json/version", timeout=2) as response:
            return response.status == 200
    except OSError:
        return False
