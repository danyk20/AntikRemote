import base64
import os
import socket
import unittest
from pathlib import Path
from unittest import mock

import antik_remote.player as player_module
from antik_remote.player import TAP_SCRIPT, Player


class FakePage:
    def __init__(self, fail_binding=False):
        self.bindings = {}
        self.init_scripts = []
        self.evaluated = []
        self.fail_binding = fail_binding

    async def expose_binding(self, name, callback):
        if self.fail_binding:
            raise player_module.BrowserError("already registered")
        self.bindings[name] = callback

    async def add_init_script(self, path=None):
        self.init_scripts.append(path)

    async def evaluate(self, script):
        self.evaluated.append(script)


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TapInstallTests(unittest.IsolatedAsyncioTestCase):
    async def test_installs_binding_init_script_and_evaluates_once(self):
        page = FakePage()
        player = Player(Path("unused"), browser="brave")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANTIK_TV_TAP", None)
            await player._install_tap(page)
        self.assertIn("antikRemoteTapSend", page.bindings)
        self.assertEqual(page.init_scripts, [TAP_SCRIPT])
        self.assertEqual(page.evaluated, [TAP_SCRIPT.read_text(encoding="utf-8")])

    async def test_already_registered_binding_is_ignored(self):
        page = FakePage(fail_binding=True)
        await Player(Path("unused"), browser="brave")._install_tap(page)
        self.assertEqual(len(page.init_scripts), 1)

    async def test_env_switch_disables_the_tap(self):
        page = FakePage()
        with mock.patch.dict(os.environ, {"ANTIK_TV_TAP": "0"}):
            await Player(Path("unused"), browser="brave")._install_tap(page)
        self.assertEqual(page.bindings, {})
        self.assertEqual(page.init_scripts, [])
        self.assertEqual(page.evaluated, [])


class ForwardTests(unittest.IsolatedAsyncioTestCase):
    async def test_forward_sends_decoded_bytes_over_udp(self):
        port = free_udp_port()
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.bind(("127.0.0.1", port))
        receiver.settimeout(2)
        self.addCleanup(receiver.close)
        page = FakePage()
        with mock.patch.object(player_module, "TAP_PORT", port):
            await Player(Path("unused"), browser="brave")._install_tap(page)
            payload = bytes([1, 2, 3, 4, 5, 6])
            page.bindings["antikRemoteTapSend"](None, base64.b64encode(payload).decode("ascii"))
            data, _ = receiver.recvfrom(100)
        self.assertEqual(data, payload)

    def test_forward_never_raises_without_listener(self):
        with mock.patch.object(player_module, "TAP_PORT", free_udp_port()):
            player_module._forward_tap_packet(None, base64.b64encode(b"abc").decode("ascii"))
            player_module._forward_tap_packet(None, "not base64!!")


if __name__ == "__main__":
    unittest.main()
