"""Delete voice recordings older than the retention period. The service runs this at start and hourly."""

import threading
import time
from pathlib import Path

RECORDING_FOLDERS = [Path(".antik-remote/clips"), Path(".antik-remote/trial-commands")]
MAX_AGE_SECONDS = 24 * 60 * 60
SWEEP_EVERY_SECONDS = 60 * 60


def prune_old_recordings(folders=RECORDING_FOLDERS, max_age=MAX_AGE_SECONDS, now=None) -> int:
    """Delete .wav files older than max_age. Returns how many were removed."""
    cutoff = (time.time() if now is None else now) - max_age
    removed = 0
    for folder in folders:
        if not folder.is_dir():
            continue
        for clip in folder.glob("*.wav"):
            try:
                if clip.stat().st_mtime < cutoff:
                    clip.unlink()
                    removed += 1
            except OSError:
                pass  # already gone or in use; the next sweep tries again
    return removed


def start_periodic_prune(folders=RECORDING_FOLDERS) -> threading.Thread:
    def run():
        while True:
            prune_old_recordings(folders)
            time.sleep(SWEEP_EVERY_SECONDS)

    thread = threading.Thread(target=run, name="recording-retention", daemon=True)
    thread.start()
    return thread
