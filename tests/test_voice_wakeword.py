import unittest

import numpy as np

from antik_remote.voice.wakeword import OpenWakeWordDetector


class FakeModel:
    models = {"antik_v2": object()}

    def __init__(self, scores):
        self.scores = list(scores)

    def predict(self, frame):
        assert frame.dtype == np.int16 and frame.shape == (1280,)
        return {"antik_v2": self.scores.pop(0)}


class DetectorTests(unittest.TestCase):
    def test_fires_only_at_or_above_threshold(self):
        detector = OpenWakeWordDetector(None, threshold=0.8, model=FakeModel([0.1, 0.79, 0.8, 0.95]))
        frame = np.zeros(1280, dtype=np.int16)
        self.assertEqual([detector.detect(frame) for _ in range(4)], [False, False, True, True])
        self.assertAlmostEqual(detector.last_score, 0.95)


if __name__ == "__main__":
    unittest.main()
