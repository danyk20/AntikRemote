import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from antik_remote.voice.augment import RATE, mix_at_snr, reverb, synthetic_rir, tv_segments


class MixTests(unittest.TestCase):
    def test_measured_snr_matches_target(self):
        rng = np.random.default_rng(0)
        word = np.zeros(RATE, dtype=np.float64)
        word[2000:10000] = rng.normal(0, 4000, 8000)
        noise = rng.normal(0, 1000, RATE * 3)
        for target in (-5, 0, 10):
            mixed = mix_at_snr(word.astype(np.float32), noise, target)
            added = mixed - word
            measured = 10 * np.log10(np.mean(word[word != 0] ** 2) / np.mean(added ** 2))
            self.assertAlmostEqual(measured, target, delta=0.5)


class RirTests(unittest.TestCase):
    def test_length_and_direct_sound(self):
        rir = synthetic_rir(np.random.default_rng(1), rt60=0.4)
        self.assertEqual(rir.size, int(0.4 * RATE))
        self.assertGreater(rir[0], 0)

    def test_reverb_keeps_length_and_peak(self):
        rng = np.random.default_rng(2)
        x = rng.normal(0, 1000, RATE).astype(np.float32)
        y = reverb(x, synthetic_rir(rng, rt60=0.5))
        self.assertEqual(y.size, x.size)
        self.assertAlmostEqual(float(np.max(np.abs(y))), float(np.max(np.abs(x))), places=2)


class SegmentTests(unittest.TestCase):
    def test_windows_come_from_wav_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mic.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(RATE)
                wav.writeframes(np.zeros(RATE * 4, dtype=np.int16).tobytes())
            segments = tv_segments([path], seconds=2.0, hop=0.5)
            self.assertEqual(segments.shape, (5, 2 * RATE))
            self.assertEqual(tv_segments([], seconds=2.0).shape, (0, 2 * RATE))


if __name__ == "__main__":
    unittest.main()
