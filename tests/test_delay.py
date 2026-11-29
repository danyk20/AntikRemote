import unittest

import numpy as np

from antik_remote.voice.delay import estimate_lag


class DelayTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)

    def test_finds_positive_delay(self):
        ref = self.rng.normal(0, 1000, 16000 * 4)
        mic = np.zeros_like(ref)
        mic[1234:] = 0.5 * ref[:-1234]
        mic += self.rng.normal(0, 5, ref.size)
        lag, confidence = estimate_lag(mic, ref, max_lag=4000)
        self.assertLessEqual(abs(lag - 1234), 2)
        self.assertGreater(confidence, 5)

    def test_finds_negative_lag(self):
        ref = self.rng.normal(0, 1000, 16000 * 4)
        mic = np.zeros_like(ref)
        mic[:-300] = 0.5 * ref[300:]  # mic hears the reference 300 samples early
        lag, confidence = estimate_lag(mic, ref, max_lag=1000)
        self.assertLessEqual(abs(lag + 300), 2)
        self.assertGreater(confidence, 5)

    def test_unrelated_noise_has_low_confidence(self):
        a = self.rng.normal(0, 1000, 16000 * 4)
        b = self.rng.normal(0, 1000, 16000 * 4)
        _, confidence = estimate_lag(a, b, max_lag=4000)
        self.assertLess(confidence, 5)

    def test_rejects_mismatched_lengths(self):
        with self.assertRaises(ValueError):
            estimate_lag(np.zeros(10), np.zeros(9), max_lag=2)


if __name__ == "__main__":
    unittest.main()
