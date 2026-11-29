import os
import unittest
from unittest import mock

from antik_remote.browser_choice import BrowserSetupError
from antik_remote.player import wait_for_brave_debug


class BraveWaitTests(unittest.IsolatedAsyncioTestCase):
    async def test_succeeds_after_brave_comes_up_late(self):
        readiness = [False, False, False, True]
        with mock.patch.dict(os.environ, {"ANTIK_BRAVE_WAIT": "15"}), \
                mock.patch("antik_remote.player.brave_debug_ready", side_effect=readiness) as ready, \
                mock.patch("antik_remote.player.asyncio.sleep", new=mock.AsyncMock()) as sleep:
            await wait_for_brave_debug()
        self.assertEqual(ready.call_count, 4)
        self.assertEqual(sleep.await_count, 3)

    async def test_raises_same_error_after_deadline_when_wait_is_zero(self):
        with mock.patch.dict(os.environ, {"ANTIK_BRAVE_WAIT": "0"}), \
                mock.patch("antik_remote.player.brave_debug_ready", return_value=False) as ready, \
                mock.patch("antik_remote.player.asyncio.sleep", new=mock.AsyncMock()) as sleep:
            with self.assertRaisesRegex(BrowserSetupError, "Brave is not running with remote control"):
                await wait_for_brave_debug()
        self.assertEqual(ready.call_count, 1)
        sleep.assert_not_awaited()
