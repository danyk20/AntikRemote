import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from antik_remote.api import create_app
from antik_remote.sleep_timer import SleepTimer


class SleepTimerTests(unittest.IsolatedAsyncioTestCase):
    async def test_timer_replacement_and_cancel_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.sqlite3"
            timer = SleepTimer(path)
            timer.load()
            deadline = datetime.now(UTC) + timedelta(minutes=2)
            timer.set_deadline(deadline)
            timer.set_deadline(deadline + timedelta(minutes=1))

            restored = SleepTimer(path)
            restored.load()
            self.assertEqual(restored.status().expires_at, deadline + timedelta(minutes=1))
            self.assertGreater(restored.status().remaining_seconds, 120)
            restored.set_deadline(None)
            timer.load()
            self.assertIsNone(timer.status())

    async def test_overdue_timer_is_cleared_at_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            timer = SleepTimer(root / "state.sqlite3")
            timer.load()
            timer.set_deadline(datetime.now(UTC) - timedelta(seconds=1))
            app = create_app(root, browser="safari")
            async with app.router.lifespan_context(app):
                timer.load()
                self.assertIsNone(timer.status())
