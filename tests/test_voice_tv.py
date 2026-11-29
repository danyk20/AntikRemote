import json
import unittest

import httpx

import antik_remote.client as antik_client
from antik_remote.voice.tv import SystemMute, TvAudio


class TvAudioTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.muted_state = False
        self.broken = False
        self.old = antik_client.token
        antik_client.token = lambda: "t" * 43

    def tearDown(self):
        antik_client.token = self.old

    def handle(self, request):
        self.calls.append((request.method, request.url.path, request.content.decode() if request.content else ""))
        if self.broken:
            raise httpx.ConnectError("down")
        if request.method == "GET":
            return httpx.Response(200, json={"muted": self.muted_state})
        self.muted_state = json.loads(request.content)["muted"]
        return httpx.Response(200, json={"ok": True})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle), base_url="http://test")

    def test_mutes_then_restores_unmuted_state(self):
        tv = TvAudio(client=self.client())
        tv.mute_for_command()
        self.assertTrue(self.muted_state)
        tv.restore()
        self.assertFalse(self.muted_state)

    def test_leaves_already_muted_player_alone(self):
        self.muted_state = True
        tv = TvAudio(client=self.client())
        tv.mute_for_command()
        tv.restore()
        self.assertEqual([c[0] for c in self.calls], ["GET"])

    def test_forget_keeps_the_sound_a_command_set(self):
        tv = TvAudio(client=self.client())
        tv.mute_for_command()
        tv.forget()  # e.g. the command was "vypni zvuk"
        tv.restore()
        self.assertTrue(self.muted_state)

    def test_unreachable_api_does_not_raise(self):
        self.broken = True
        tv = TvAudio(client=self.client())
        tv.mute_for_command()
        tv.restore()


class SystemMuteTests(unittest.TestCase):
    def fake(self, readback):
        state = {"muted": "false", "sets": []}

        def run(script):
            if script.startswith("output muted"):
                return state["muted"]
            state["sets"].append(script)
            state["muted"] = readback
            return ""
        return run, state

    def test_reports_success_when_the_system_mutes(self):
        run, state = self.fake("true")
        self.assertTrue(SystemMute(run=run).mute_for_command())

    def test_reports_failure_on_a_multi_output_device(self):
        run, state = self.fake("missing value")  # macOS has no mute for a Multi-Output Device
        self.assertFalse(SystemMute(run=run).mute_for_command())

    def test_reports_failure_when_osascript_fails(self):
        def run(script):
            raise RuntimeError("no volume control")
        self.assertFalse(SystemMute(run=run).mute_for_command())


if __name__ == "__main__":
    unittest.main()
