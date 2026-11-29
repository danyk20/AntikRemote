import unittest

import numpy as np

from antik_remote.voice.frontend import Frontend, FrontendConfig, OfflineReference
from antik_remote.voice.tv_reference import RATE

FRAME = 1280


class FakeCanceller:
    def process(self, mic, ref):
        return mic // 2


class FakeGuard:
    def __init__(self, said=False):
        self.said = said
        self.observed = 0

    def observe(self, frame):
        self.observed += 1
        return 0.0

    def tv_said_it(self):
        return self.said


class PassThroughTests(unittest.TestCase):
    def test_without_reference_the_mic_is_unchanged(self):
        mic = np.arange(FRAME, dtype=np.int16)
        frontend = Frontend(FrontendConfig(), canceller=FakeCanceller())
        np.testing.assert_array_equal(frontend.process(mic, None), mic)

    def test_canceller_and_guard_are_used(self):
        guard = FakeGuard(said=True)
        frontend = Frontend(FrontendConfig(), canceller=FakeCanceller(), guard=guard)
        mic = np.full(FRAME, 100, dtype=np.int16)
        ref = np.full(FRAME, 5, dtype=np.int16)
        np.testing.assert_array_equal(frontend.process(mic, ref), np.full(FRAME, 50, dtype=np.int16))
        self.assertEqual(guard.observed, 1)
        self.assertTrue(frontend.reject_wake())

    def test_reject_wake_is_false_without_guard(self):
        self.assertFalse(Frontend(FrontendConfig()).reject_wake())


class DelayTests(unittest.TestCase):
    def run_loop(self, mic_signal, ref_signal, seconds):
        """Drive the frontend like the service does: read the reference, process, apply pending shifts."""
        reference = OfflineReference(ref_signal)
        config = FrontendConfig(aec=False, guard=False)
        frontend = Frontend(config)
        lags = []
        for start in range(0, int(seconds * RATE) - FRAME + 1, FRAME):
            ref = reference.read(FRAME)
            frontend.process(mic_signal[start:start + FRAME], ref)
            if frontend.pending_shift is not None:
                reference.shift(frontend.pending_shift)
                frontend.pending_shift = None
            if frontend.delay_ms is not None:
                lags.append(frontend.delay_ms)
        return lags

    def test_reference_converges_to_target_lead(self):
        rng = np.random.default_rng(5)
        seconds = 24
        content = rng.normal(0, 2000, RATE * seconds).astype(np.int16)
        delay = int(0.1 * RATE)  # the microphone hears the TV 100 ms late
        mic = np.concatenate([np.zeros(delay, dtype=np.int16), content])[:content.size]
        lags = self.run_loop(mic, content, seconds)
        self.assertTrue(lags, "no delay estimate was made")
        self.assertAlmostEqual(lags[0], 100, delta=2)  # first estimate: the mic is 100 ms late
        self.assertAlmostEqual(lags[-1], 40, delta=10)  # after the shift the reference leads by the 40 ms target

    def test_positive_shift_is_the_right_sign(self):
        rng = np.random.default_rng(6)
        content = rng.normal(0, 2000, RATE * 12).astype(np.int16)
        delay = 1600
        mic = np.concatenate([np.zeros(delay, dtype=np.int16), content])[:content.size]
        frontend = Frontend(FrontendConfig(aec=False, guard=False))
        reference = OfflineReference(content)
        for start in range(0, int(10 * RATE), FRAME):
            frontend.process(mic[start:start + FRAME], reference.read(FRAME))
            if frontend.pending_shift is not None:
                self.assertGreater(frontend.pending_shift, 0)  # mic is late, so the reference must be delayed
                break
        else:
            self.fail("no shift was proposed")


if __name__ == "__main__":
    unittest.main()
