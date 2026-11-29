import unittest

import numpy as np

from antik_remote.voice.tv_guard import TvGuard
from antik_remote.voice.wakeword import OpenWakeWordDetector


class FakeModel:
    models = {"antik_v2": object()}

    def __init__(self, scores):
        self.scores = list(scores)
        self.calls = 0

    def predict(self, frame):
        self.calls += 1
        return {"antik_v2": self.scores.pop(0)}


def loud():
    return np.full(1280, 3000, dtype=np.int16)


class TvGuardTests(unittest.TestCase):
    def test_flags_tv_speech_within_window(self):
        model = FakeModel([0.1, 0.1, 0.1, 0.5, 0.1])
        guard = TvGuard(OpenWakeWordDetector(None, threshold=0.3, model=model), threshold=0.3, window_seconds=0.2)
        flags = []
        for _ in range(5):
            guard.observe(loud())
            flags.append(guard.tv_said_it())
        self.assertEqual(flags, [False, False, False, True, True])
        self.assertAlmostEqual(guard.peak(), 0.5)

    def test_score_leaves_the_window(self):
        model = FakeModel([0.9, 0.0, 0.0, 0.0])
        guard = TvGuard(OpenWakeWordDetector(None, threshold=0.3, model=model), window_seconds=0.16)  # 2 frames
        for _ in range(4):
            guard.observe(loud())
        self.assertFalse(guard.tv_said_it())

    def test_silent_reference_is_not_scored(self):
        model = FakeModel([])
        guard = TvGuard(OpenWakeWordDetector(None, threshold=0.3, model=model))
        self.assertEqual(guard.observe(np.zeros(1280, dtype=np.int16)), 0.0)
        self.assertEqual(model.calls, 0)
        self.assertFalse(guard.tv_said_it())


class GuardedDetectorTests(unittest.TestCase):
    def test_trigger_is_ignored_when_the_tv_said_it(self):
        from antik_remote.voice.frontend import Frontend, FrontendConfig
        from antik_remote.voice.service import GuardedDetector

        mic_model = FakeModel([0.9, 0.9])
        tv_model = FakeModel([0.9])
        mic = OpenWakeWordDetector(None, threshold=0.5, model=mic_model)
        guard = TvGuard(OpenWakeWordDetector(None, threshold=0.3, model=tv_model), threshold=0.3)
        frontend = Frontend(FrontendConfig(), guard=guard)
        detector = GuardedDetector(mic, frontend, guard)
        frontend.process(loud(), loud())  # the TV scores the word; the guard observes the reference
        self.assertFalse(detector.detect(loud()))  # the microphone scores it too, but the TV did: ignored

        guard_quiet = TvGuard(OpenWakeWordDetector(None, threshold=0.3, model=FakeModel([0.0])), threshold=0.3)
        frontend_quiet = Frontend(FrontendConfig(), guard=guard_quiet)
        detector_quiet = GuardedDetector(OpenWakeWordDetector(None, threshold=0.5, model=FakeModel([0.9])),
                                         frontend_quiet, guard_quiet)
        frontend_quiet.process(loud(), loud())
        self.assertTrue(detector_quiet.detect(loud()))


class ServiceFlagsTests(unittest.TestCase):
    def test_tv_flags_have_the_documented_defaults(self):
        from antik_remote.voice.service import build_parser

        args = build_parser().parse_args([])
        self.assertFalse(args.no_tv_reference)
        self.assertFalse(args.no_aec)
        self.assertFalse(args.no_tv_guard)
        self.assertEqual(args.tv_guard_threshold, 0.3)
        self.assertIsNone(args.tv_device)


if __name__ == "__main__":
    unittest.main()
