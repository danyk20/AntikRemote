"""Turn the Mac's screen off now or after a delay. The Mac keeps running: only the display sleeps.

Uses `pmset displaysleepnow`, which does not need sudo. The screen wakes on keyboard, mouse or the
`caffeinate -u` call. A delayed screen-off lives in this process, so it is lost if the voice service restarts.
"""

import logging
import subprocess
import threading

log = logging.getLogger(__name__)


class Screen:
    def __init__(self, runner=subprocess.run):
        self._runner = runner
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def on(self) -> bool:
        """Wake the display by declaring user activity. The Mac must be awake for this to work."""
        try:
            result = self._runner(["caffeinate", "-u", "-t", "2"], timeout=10, check=False,
                                  capture_output=True)
        except (OSError, subprocess.SubprocessError) as error:
            log.error("screen on failed: %s", error)
            return False
        return result.returncode == 0

    def off_now(self) -> bool:
        try:
            result = self._runner(["pmset", "displaysleepnow"], timeout=5, check=False,
                                  capture_output=True)
        except (OSError, subprocess.SubprocessError) as error:
            log.error("screen off failed: %s", error)
            return False
        if result.returncode != 0:
            log.error("screen off failed with code %s", result.returncode)
            return False
        return True

    def off_in(self, minutes: float) -> None:
        """Turn the screen off after the given minutes. A new delay replaces the one already running."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(minutes * 60, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def cancel(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def _fire(self) -> None:
        with self._lock:
            self._timer = None
        self.off_now()
