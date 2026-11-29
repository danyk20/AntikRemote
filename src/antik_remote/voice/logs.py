"""Log rotation. Logs over MAX_BYTES are copied to numbered backups and the original is emptied, so the
processes started by launchd keep writing to the same file. Keeps KEEP backups per log."""

import shutil
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from antik_remote.paths import DATA_DIR

LOG_FOLDERS = [DATA_DIR / "logs", DATA_DIR]
MAX_BYTES = 5 * 1024 * 1024
KEEP = 5
CHECK_EVERY_SECONDS = 60 * 60


def rotate_file(path: Path, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> bool:
    """Rotate one log if it is too big. Returns True when it was rotated."""
    try:
        if not path.is_file() or path.stat().st_size <= max_bytes:
            return False
    except OSError:
        return False
    oldest = path.with_name(f"{path.name}.{keep}")
    oldest.unlink(missing_ok=True)
    for number in range(keep - 1, 0, -1):
        source = path.with_name(f"{path.name}.{number}")
        if source.exists():
            source.replace(path.with_name(f"{path.name}.{number + 1}"))
    shutil.copyfile(path, path.with_name(f"{path.name}.1"))
    with path.open("r+b") as handle:  # empty in place: the writing process keeps its file handle
        handle.truncate(0)
    return True


def rotate_all(folders=LOG_FOLDERS, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> int:
    rotated = 0
    for folder in folders:
        if folder.is_dir():
            for log in folder.glob("*.log"):
                rotated += rotate_file(log, max_bytes, keep)
    return rotated


def start_periodic_rotation(folders=LOG_FOLDERS) -> threading.Thread:
    def run():
        while True:
            rotate_all(folders)
            time.sleep(CHECK_EVERY_SECONDS)

    thread = threading.Thread(target=run, name="log-rotation", daemon=True)
    thread.start()
    return thread


def file_handler(path: Path) -> RotatingFileHandler:
    """A logging handler that rotates by size, for the voice service's own log file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=KEEP, encoding="utf-8")
