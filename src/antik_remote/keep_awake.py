"""Keep the Mac from going to sleep while the player is open, but let the display sleep.

Uses macOS `caffeinate -i`, which blocks idle system sleep only. The screen may go dark, and SSH,
the API and background apps keep running. The caffeinate process ends with this process (`-w`),
and stop() ends it earlier when playback stops.
"""

import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)


class KeepAwake:
    def __init__(self):
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        if self.process and self.process.poll() is None:
            return
        if sys.platform != "darwin" or not shutil.which("caffeinate"):
            return
        try:
            self.process = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        except OSError as error:
            log.warning("could not keep the Mac awake: %s", error)

    def stop(self) -> None:
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
