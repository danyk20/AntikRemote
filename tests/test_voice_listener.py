import unittest

import numpy as np

from antik_remote.voice.listener import FRAME_SECONDS, Detector, Listener, ListenerConfig


class ScriptedDetector(Detector):
    """Fires on frames whose first sample is 7, so tests control exactly when the wake word hears."""

    def detect(self, frame):
        return bool(frame.size and frame[0] == 7)


def frame(level: int, wake: bool = False) -> np.ndarray:
    data = np.full(int(16000 * FRAME_SECONDS), level, dtype=np.int16)
    if wake:
        data[0] = 7
    return data


LOUD, QUIET = 2000, 0


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.texts = []
        self.transcribed = []
        self.listener = Listener(
            detector=ScriptedDetector(),
            transcribe=self._transcribe,
            on_text=self.texts.append,
            config=ListenerConfig(listen_seconds=2.0, end_silence_seconds=0.4, debounce_seconds=1.0),
        )

    def _transcribe(self, audio):
        self.transcribed.append(audio)
        return "prepni na jednotku"

    def feed_all(self, frames):
        for item in frames:
            self.listener.feed(item)

    def test_wake_word_then_command_ends_on_silence(self):
        self.feed_all([frame(QUIET, wake=True), frame(LOUD), frame(LOUD), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET)])
        self.assertEqual(self.texts, ["prepni na jednotku"])
        self.assertEqual(len(self.transcribed), 1)
        self.assertEqual(self.listener.state.value, "idle")

    def test_wake_word_without_speech_transcribes_nothing(self):
        self.feed_all([frame(QUIET, wake=True)] + [frame(QUIET)] * 40)
        self.assertEqual(self.texts, [])
        self.assertEqual(self.transcribed, [])

    def test_command_times_out_after_listen_seconds(self):
        self.feed_all([frame(QUIET, wake=True)] + [frame(LOUD)] * 40)  # never silent, 2 s limit
        self.assertEqual(len(self.texts), 1)
        self.assertLessEqual(len(self.transcribed[0]), int(16000 * 2.2))

    def test_speech_without_wake_word_is_ignored(self):
        self.feed_all([frame(LOUD)] * 30 + [frame(QUIET)] * 30)
        self.assertEqual(self.texts, [])

    def test_second_wake_word_inside_debounce_is_ignored(self):
        self.feed_all([frame(QUIET, wake=True), frame(LOUD), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET)])
        self.assertEqual(len(self.texts), 1)
        self.feed_all([frame(QUIET, wake=True), frame(LOUD), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET)])
        self.assertEqual(len(self.texts), 1)  # still inside the 1 s debounce window
        self.feed_all([frame(QUIET)] * 20)  # wait out the debounce
        self.feed_all([frame(QUIET, wake=True), frame(LOUD), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET)])
        self.assertEqual(len(self.texts), 2)

    def test_wake_word_while_assistant_speaks_is_ignored(self):
        self.listener.set_speaking(True)
        self.feed_all([frame(QUIET, wake=True), frame(LOUD), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET), frame(QUIET)])
        self.assertEqual(self.texts, [])
        self.assertEqual(self.listener.state.value, "idle")




class AdaptiveThresholdTests(unittest.TestCase):
    def test_quiet_speech_counts_when_room_is_quiet(self):
        texts = []
        listener = Listener(detector=ScriptedDetector(), transcribe=lambda audio: "prepni", on_text=texts.append,
                            config=ListenerConfig(listen_seconds=3.0, end_silence_seconds=0.4, debounce_seconds=0.0))
        frames = [frame(QUIET, wake=True)] + [frame(150)] * 5 + [frame(QUIET)] * 8
        for item in frames:
            listener.feed(item)
        self.assertEqual(texts, ["prepni"])

    def test_loud_room_needs_speech_well_above_background(self):
        texts = []
        listener = Listener(detector=ScriptedDetector(), transcribe=lambda audio: "x", on_text=texts.append,
                            config=ListenerConfig(listen_seconds=3.0, end_silence_seconds=0.4, debounce_seconds=0.0))
        background = [frame(400)] * 20
        command = [frame(500)] * 5  # not clearly above the 400 background
        for item in background + [frame(QUIET, wake=True)] + command + [frame(400)] * 8:
            listener.feed(item)
        self.assertEqual(texts, [])


if __name__ == "__main__":
    unittest.main()
