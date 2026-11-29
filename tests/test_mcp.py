import json
import os
import unittest
from unittest import mock

import httpx

import antik_remote.client as antik_client
import antik_remote.mcp_server as antik_mcp

TOKEN = "t" * 43


class McpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.requests = []
        self.responses = []
        self.env = mock.patch.dict(os.environ, {"ANTIK_TOKEN": TOKEN})
        self.env.start()
        self.original = antik_mcp.client
        antik_mcp.client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle), base_url="http://test")

    async def asyncTearDown(self):
        await antik_mcp.client.aclose()
        antik_mcp.client = self.original
        self.env.stop()

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)

    async def test_auth_header_is_sent_and_204_maps_to_ok(self):
        self.responses.append(httpx.Response(204))
        result = await antik_mcp.cancel_sleep_timer()
        self.assertEqual(result, {"ok": True})
        self.assertEqual(self.requests[0].method, "DELETE")
        self.assertEqual(self.requests[0].url.path, "/v1/timer")
        self.assertEqual(self.requests[0].headers["Authorization"], f"Bearer {TOKEN}")

    async def test_json_response_is_returned(self):
        self.responses.append(httpx.Response(200, json={"state": "idle"}))
        self.assertEqual(await antik_mcp.get_status(), {"state": "idle"})

    async def test_error_raises_with_status_and_detail_but_not_token(self):
        self.responses.append(httpx.Response(409, json={"detail": "Tune first"}))
        with self.assertRaises(RuntimeError) as raised:
            await antik_mcp.set_volume(10)
        self.assertIn("HTTP 409", str(raised.exception))
        self.assertIn("Tune first", str(raised.exception))
        self.assertNotIn(TOKEN, str(raised.exception))

    async def test_list_channels_sends_query(self):
        self.responses.append(httpx.Response(200, json=[]))
        await antik_mcp.list_channels("jedn")
        self.assertEqual(self.requests[0].url.params["q"], "jedn")

    async def test_play_channel_sends_json_body(self):
        self.responses.append(httpx.Response(200, json={"state": "playing"}))
        await antik_mcp.play_channel("stv_1")
        self.assertEqual(json.loads(self.requests[0].content), {"channel_id": "stv_1"})

    async def test_volume_range_is_validated_before_sending(self):
        with self.assertRaises(ValueError):
            await antik_mcp.set_volume(101)
        with self.assertRaises(ValueError):
            await antik_mcp.set_volume(-1)
        with self.assertRaises(ValueError):
            await antik_mcp.change_volume(101)
        self.assertEqual(self.requests, [])

    async def test_timer_minutes_must_be_positive_and_finite(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                await antik_mcp.set_sleep_timer(value)
        self.assertEqual(self.requests, [])

    async def test_stop_playback_uses_short_timer(self):
        self.responses.append(httpx.Response(200, json={"expires_at": "x"}))
        await antik_mcp.stop_playback()
        self.assertEqual(json.loads(self.requests[0].content), {"minutes": 0.02})

    async def test_missing_token_gives_clear_error(self):
        with mock.patch.dict(os.environ, {"ANTIK_TOKEN": ""}), \
                mock.patch.object(antik_client, "DATA_DIR", antik_client.DATA_DIR / "does-not-exist"):
            with self.assertRaises(RuntimeError) as raised:
                await antik_mcp.get_status()
        self.assertIn("ANTIK_TOKEN", str(raised.exception))
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
