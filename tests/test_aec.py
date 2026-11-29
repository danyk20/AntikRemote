import unittest

import numpy as np

LIVEKIT_MISSING = None
try:
    import livekit  # noqa: F401
except ImportError:
    LIVEKIT_MISSING = "livekit is not installed"

from antik_remote.voice.aec import CHUNK, FRAME, make_canceller  # noqa: E402
from antik_remote.voice.tv_reference import RATE  # noqa: E402


def power_db(x):
    return 10 * np.log10(np.mean(x.astype(np.float64) ** 2) + 1e-9)


@unittest.skipIf(LIVEKIT_MISSING is not None, LIVEKIT_MISSING)
class EchoCancellerTests(unittest.TestCase):
    def run_canceller(self, mic, ref):
        from antik_remote.voice.aec import EchoCanceller

        canceller = EchoCanceller()
        out = [canceller.process(mic[i:i + FRAME], ref[i:i + FRAME]) for i in range(0, len(mic) - FRAME + 1, FRAME)]
        return np.concatenate(out)

    def test_removes_echo_after_convergence(self):
        rng = np.random.default_rng(3)
        seconds = 8
        ref = rng.normal(0, 3000, RATE * seconds)
        impulse = np.exp(-np.arange(400) / 60.0) * rng.normal(0, 1, 400)
        echo = np.convolve(ref, impulse)[:ref.size]
        delay = 640  # 40 ms
        mic = np.zeros_like(ref)
        mic[delay:] = 0.5 * echo[:-delay]
        ref16 = np.clip(ref, -32767, 32767).astype(np.int16)
        mic16 = np.clip(mic, -32767, 32767).astype(np.int16)
        out = self.run_canceller(mic16, ref16)
        start = 3 * RATE
        erle = power_db(mic16[start:]) - power_db(out[start:])
        print(f"\nERLE after 3 s: {erle:.1f} dB")
        self.assertGreaterEqual(erle, 10)

    def test_silent_reference_keeps_the_microphone(self):
        rng = np.random.default_rng(4)
        mic = rng.normal(0, 2000, RATE * 2).astype(np.int16)
        ref = np.zeros_like(mic)
        out = self.run_canceller(mic, ref)
        self.assertGreater(power_db(out) - power_db(mic), -3)


class FactoryTests(unittest.TestCase):
    def test_disabled_returns_none(self):
        self.assertIsNone(make_canceller(False))

    def test_chunk_constants(self):
        self.assertEqual(CHUNK, 160)
        self.assertEqual(FRAME, 1280)


if __name__ == "__main__":
    unittest.main()
