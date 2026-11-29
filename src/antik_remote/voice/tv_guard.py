"""TV guard: ignores a wake word when the TV itself said it.

A second wake-word model listens to the clean TV reference. If it scores the word at the threshold within the last
second or so, a trigger on the microphone at the same time is treated as the TV, not the user.
"""

from collections import deque

import numpy as np

from antik_remote.voice.listener import FRAME_SECONDS
from antik_remote.voice.wakeword import OpenWakeWordDetector

SILENT_RMS = 30.0  # below this the TV is silent: skip the model to save CPU


class TvGuard:
    """Runs a second wake-word model on the TV reference. tv_said_it() is True when the TV scored
    >= threshold in the last `window_seconds` (TV speech that sounds like 'Antik')."""

    def __init__(self, detector: OpenWakeWordDetector, threshold: float = 0.3, window_seconds: float = 1.5):
        self.detector = detector
        self.threshold = threshold
        self._scores = deque(maxlen=max(1, round(window_seconds / FRAME_SECONDS)))

    def observe(self, ref_frame: np.ndarray) -> float:
        """Score one reference frame and remember it. Returns the score (0.0 for a silent frame)."""
        if _rms(ref_frame) < SILENT_RMS:
            score = 0.0
        else:
            self.detector.detect(ref_frame)
            score = self.detector.last_score
        self._scores.append(score)
        return score

    def tv_said_it(self) -> bool:
        return self.peak() >= self.threshold

    def peak(self) -> float:
        return max(self._scores) if self._scores else 0.0


def _rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float64) ** 2))) if frame.size else 0.0
