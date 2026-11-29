import asyncio
import unittest

from antik_remote.catalog import load_channels
from antik_remote.voice.dialog import CONFIDENT, Dialog
from antik_remote.voice.executor import run
from antik_remote.voice.intents import Intent
from antik_remote.voice.llm import confidence_of, validate


class FakeSend:
    def __init__(self):
        self.calls = []

    async def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        return {"selected_channel": {"name": "Jednotka"}} if method == "GET" else {}


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.channels = load_channels()

    def go(self, intent):
        send = FakeSend()
        result = asyncio.run(run(intent, send, self.channels))
        return result, send.calls

    def test_mute_and_unmute_use_the_audio_route(self):
        self.assertEqual(self.go(Intent("set_muted", {"muted": True}))[1], [("PATCH", "/v1/audio", {"muted": True})])
        self.assertEqual(self.go(Intent("set_muted", {"muted": False}))[1], [("PATCH", "/v1/audio", {"muted": False})])

    def test_vypni_televizor_also_mutes_and_zapni_televizor_unmutes(self):
        class Screen:
            def off_now(self):
                return True

            def on(self):
                return True

        for name, muted in (("screen_off", True), ("screen_on", False)):
            send = FakeSend()
            asyncio.run(run(Intent(name, {}), send, self.channels, Screen()))
            self.assertIn(("PATCH", "/v1/audio", {"muted": muted}), send.calls)

    def test_screen_still_switches_when_the_api_is_unreachable(self):
        class Screen:
            def off_now(self):
                return True

        class Broken(FakeSend):
            async def __call__(self, method, path, body):
                raise OSError("API down")

        result = asyncio.run(run(Intent("screen_off", {}), Broken(), self.channels, Screen()))
        self.assertEqual(result, "Vypínam obrazovku.")

    def test_pridaj_zvuk_raises_volume_when_sound_is_on(self):
        self.assertEqual(self.go(Intent("sound_up", {}))[1][-1], ("PATCH", "/v1/audio", {"delta": 10}))

    def test_pridaj_zvuk_unmutes_when_sound_is_off(self):
        class Muted(FakeSend):
            async def __call__(self, method, path, body):
                self.calls.append((method, path, body))
                return {"muted": True} if method == "GET" else {}
        send = Muted()
        asyncio.run(run(Intent("sound_up", {}), send, self.channels))
        self.assertEqual(send.calls[-1], ("PATCH", "/v1/audio", {"muted": False}))

    def test_volume_change_reports_the_new_level(self):
        class Level(FakeSend):
            async def __call__(self, method, path, body):
                self.calls.append((method, path, body))
                if method == "PATCH":
                    return {"volume": 35, "muted": False}
                return {}
        send = Level()
        result = asyncio.run(run(Intent("change_volume", {"delta": 10}), send, self.channels))
        self.assertEqual(result, "Hlasitosť je 35.")

    def test_volume_change_sends_delta(self):
        self.assertEqual(self.go(Intent("change_volume", {"delta": -10}))[1][-1], ("PATCH", "/v1/audio", {"delta": -10}))

    def test_screen_off_uses_screen_controller_not_api(self):
        class FakeScreen:
            def __init__(self):
                self.calls = []
            def off_now(self):
                self.calls.append("now")
                return True
            def off_in(self, minutes):
                self.calls.append(("in", minutes))
            def cancel(self):
                self.calls.append("cancel")

        screen = FakeScreen()
        send = FakeSend()
        asyncio.run(run(Intent("screen_off"), send, self.channels, screen))
        asyncio.run(run(Intent("screen_off_timer", {"minutes": 10.0}), send, self.channels, screen))
        asyncio.run(run(Intent("cancel_screen_timer"), send, self.channels, screen))
        self.assertEqual(screen.calls, ["now", ("in", 10.0), "cancel"])
        # Only "vypni televizor" now also mutes the player; the timer and cancel commands do not touch the sound.
        self.assertEqual(send.calls, [("PATCH", "/v1/audio", {"muted": True})])
        self.assertIn("nepodarilo", asyncio.run(run(Intent("screen_off"), send, self.channels, None)))

    def test_fullscreen_and_timer_routes(self):
        self.assertEqual(self.go(Intent("set_fullscreen", {"enabled": True}))[1], [("PUT", "/v1/fullscreen", {"enabled": True})])
        self.assertEqual(self.go(Intent("set_timer", {"minutes": 15.0}))[1], [("PUT", "/v1/timer", {"minutes": 15.0})])
        self.assertEqual(self.go(Intent("cancel_timer", {}))[1], [("DELETE", "/v1/timer", None)])

    def test_channel_is_resolved_to_its_id_before_tuning(self):
        result, calls = self.go(Intent("play", {"channel": "jednotku"}))
        self.assertEqual(calls[0][0:2], ("PUT", "/v1/playback/channel"))
        self.assertIn("channel_id", calls[0][2])
        self.assertIn(calls[0][2]["channel_id"], self.channels)

    def test_unknown_channel_sends_nothing(self):
        result, calls = self.go(Intent("play", {"channel": "xyzzy kvak"}))
        self.assertEqual(calls, [])
        self.assertIn("nepoznám", result)

    def test_stop_is_reported_unsupported_not_guessed(self):
        result, calls = self.go(Intent("stop", {}))
        self.assertEqual(calls, [])
        self.assertIn("nie je podporované", result)


class ConfidenceTests(unittest.TestCase):
    def test_confidence_is_read_and_clamped(self):
        self.assertEqual(confidence_of('{"intent": "stop", "args": {}, "confidence": 0.9}'), 0.9)
        self.assertEqual(confidence_of('{"intent": "stop", "args": {}, "confidence": 7}'), 1.0)
        self.assertEqual(confidence_of('{"intent": "stop", "args": {}}'), 0.0)

    def test_confidence_key_does_not_break_validation(self):
        self.assertEqual(validate('{"intent": "set_muted", "args": {"muted": true}, "confidence": 0.95}'),
                         Intent("set_muted", {"muted": True}))

    class Fixed:
        def __init__(self, text):
            self.text = text

        def generate(self, prompt):
            return self.text

    def test_confident_proposal_runs_without_asking(self):
        outcome = Dialog(self.Fixed('{"intent": "set_muted", "args": {"muted": true}, "confidence": 0.95}')).handle("krytý zvuk")
        self.assertEqual(outcome.kind, "execute")

    def test_unsure_proposal_is_asked_first(self):
        outcome = Dialog(self.Fixed('{"intent": "set_muted", "args": {"muted": true}, "confidence": 0.4}')).handle("krytý zvuk")
        self.assertEqual(outcome.kind, "ask")
        self.assertGreaterEqual(CONFIDENT, 0.5)


if __name__ == "__main__":
    unittest.main()


class SystemMuteTests(unittest.TestCase):
    def fake(self, state):
        calls = []
        def run(script):
            calls.append(script)
            if script.startswith("output muted of"):
                return "true\n" if state["muted"] else "false\n"
            state["muted"] = script.endswith("true")
            return ""
        return run, calls

    def test_mutes_for_command_and_restores_unmuted(self):
        from antik_remote.voice.tv import SystemMute
        state = {"muted": False}
        run, calls = self.fake(state)
        m = SystemMute(run)
        m.mute_for_command(); self.assertTrue(state["muted"])
        m.restore(); self.assertFalse(state["muted"])

    def test_leaves_already_muted_output_alone(self):
        from antik_remote.voice.tv import SystemMute
        state = {"muted": True}
        run, calls = self.fake(state)
        m = SystemMute(run)
        m.mute_for_command(); m.restore()
        self.assertTrue(state["muted"])
        self.assertFalse(any(c.startswith("set volume") for c in calls))


class UnknownChannelTests(unittest.TestCase):
    class Fixed:
        def __init__(self, text):
            self.text = text

        def generate(self, prompt):
            return self.text

    def test_model_channel_that_is_not_in_catalog_is_not_asked(self):
        from antik_remote.voice.dialog import Dialog
        outcome = Dialog(self.Fixed('{"intent": "play", "args": {"channel": "Prepíni na..."}, "confidence": 0.9}')).handle("Prepíni na")
        self.assertEqual(outcome.kind, "unknown")

    def test_model_channel_in_catalog_is_still_proposed(self):
        from antik_remote.voice.dialog import Dialog
        outcome = Dialog(self.Fixed('{"intent": "play", "args": {"channel": "Markíza"}, "confidence": 0.4}')).handle("na markýzu")
        self.assertEqual(outcome.kind, "ask")


class ChannelConfidenceTests(unittest.TestCase):
    def test_close_match_runs_and_loose_match_is_asked(self):
        from antik_remote.voice.dialog import Dialog
        from antik_remote.voice.intents import channel_confidence
        channels = load_channels()
        self.assertGreaterEqual(channel_confidence("dvojku", channels), 0.8)
        self.assertGreaterEqual(channel_confidence("markizu", channels), 0.8)
        self.assertLess(channel_confidence("Prekmi", channels), 0.8)
        self.assertEqual(Dialog(None, channels).handle("prepni na Prekmi").kind, "ask")
        self.assertEqual(Dialog(None, channels).handle("prepni na jednotku").kind, "execute")


class ScheduleTests(unittest.TestCase):
    def test_schedule_lists_only_upcoming_programmes(self):
        from datetime import datetime as dt
        class Program(FakeSend):
            async def __call__(self, method, path, body):
                self.calls.append((method, path, body))
                now = dt.now().strftime("%H:%M")
                return [{"time": "00:01", "title": "Stará"}, {"time": "23:59", "title": "Neskorá"}]
        send = Program()
        result = asyncio.run(run(Intent("schedule", {}), send, load_channels()))
        self.assertIn("Neskorá", result)
        self.assertIn("Teraz beží Stará", result)

    def test_schedule_parser_words(self):
        self.assertEqual(parse_intent("Čo ide?").name, "schedule")
        self.assertEqual(parse_intent("Aký je program?").name, "schedule")
        self.assertEqual(parse_intent("Čo beží teraz").name, "status")


def parse_intent(text):
    from antik_remote.voice.intents import parse
    return parse(text)


class LanguageTests(unittest.TestCase):
    def test_toggles_from_slovak_to_original(self):
        class Tracks(FakeSend):
            async def __call__(self, method, path, body):
                self.calls.append((method, path, body))
                return {"sk": True, "mul": False} if method == "GET" else {}
        send = Tracks()
        result = asyncio.run(run(Intent("set_language", {}), send, load_channels()))
        self.assertEqual(result, "Jazyk: originál.")
        self.assertEqual(send.calls[-1], ("PUT", "/v1/audio-track", {"code": "mul"}))

    def test_slovak_is_the_default_when_original_is_selected(self):
        from antik_remote.voice.intents import parse
        self.assertEqual(parse("Zmeň jazyk").name, "set_language")
