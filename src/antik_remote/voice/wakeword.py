"""Wake-word detector for the listener, built on openWakeWord's streaming interface.

The detector takes 80 ms frames (1280 samples, 16 kHz int16) and fires when the 'Antik' score reaches the threshold.
openWakeWord and onnxruntime are installed separately (onnxruntime must be 1.19.2 on macOS 12 Intel).
"""

from pathlib import Path

import numpy as np

from antik_remote.voice.listener import Detector

DEFAULT_THRESHOLD = 0.35  # chosen from real trials: best compromise between misses and false wakes


class OpenWakeWordDetector(Detector):
    def __init__(self, model_path: Path, threshold: float = DEFAULT_THRESHOLD, model=None):
        if model is None:
            from openwakeword.model import Model  # imported here so the rest of the project loads without it

            model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
        self._model = model
        self._name = next(iter(model.models))
        self.threshold = threshold
        self.last_score = 0.0

    def detect(self, frame: np.ndarray) -> bool:
        score = float(self._model.predict(frame.astype(np.int16))[self._name])
        self.last_score = score
        return score >= self.threshold
