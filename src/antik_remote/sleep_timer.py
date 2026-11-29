import asyncio
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel


class TimerStatus(BaseModel):
    expires_at: datetime
    remaining_seconds: int


class SleepTimer:
    def __init__(self, path: Path):
        self.path = path
        self.deadline: datetime | None = None
        self.changed = asyncio.Event()

    def load(self):
        with closing(sqlite3.connect(self.path)) as database, database:
            database.execute("""
                CREATE TABLE IF NOT EXISTS sleep_timer (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    deadline TEXT NOT NULL
                )
            """)
            row = database.execute("SELECT deadline FROM sleep_timer WHERE id = 1").fetchone()
        self.deadline = datetime.fromisoformat(row[0]) if row else None

    def set_deadline(self, deadline: datetime | None):
        with closing(sqlite3.connect(self.path)) as database, database:
            if deadline is None:
                database.execute("DELETE FROM sleep_timer WHERE id = 1")
            else:
                database.execute(
                    "INSERT OR REPLACE INTO sleep_timer (id, deadline) VALUES (1, ?)",
                    (deadline.isoformat(),),
                )
        self.deadline = deadline
        self.changed.set()

    def seconds_left(self) -> float | None:
        if self.deadline is None:
            return None
        return (self.deadline - datetime.now(UTC)).total_seconds()

    def due(self) -> bool:
        seconds = self.seconds_left()
        return seconds is not None and seconds <= 0

    def status(self) -> TimerStatus | None:
        if self.deadline is None:
            return None
        return TimerStatus(expires_at=self.deadline,
                           remaining_seconds=max(0, math.ceil(self.seconds_left())))
