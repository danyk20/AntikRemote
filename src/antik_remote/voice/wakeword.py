"""Wake-word detector for the listener, built on openWakeWord's streaming interface.

The detector takes 80 ms frames (1280 samples, 16 kHz int16) and fires when the 'Antik' score reaches the threshold.
openWakeWord and onnxruntime are installed separately (onnxruntime must be 1.19.2 on macOS 12 Intel).
"""

import importlib.util
import shutil
import urllib.request
from pathlib import Path

import numpy as np

from antik_remote.paths import DATA_DIR
from antik_remote.voice.listener import Detector

DEFAULT_THRESHOLD = 0.35  # chosen from real trials: best compromise between misses and false wakes

# openWakeWord's feature models. The 0.6.0 package does not ship them, but Model() loads them from its own
# resources folder, so they must be copied there before the detector starts.
FEATURE_MODELS = ["melspectrogram.onnx", "embedding_model.onnx"]
FEATURE_MODEL_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"


def openwakeword_model_dir() -> Path:
    spec = importlib.util.find_spec("openwakeword")
    if spec is None or spec.origin is None:
        raise RuntimeError("openwakeword is not installed; run scripts/install.sh")
    return Path(spec.origin).parent / "resources" / "models"


def ensure_feature_models(target: Path | None = None, source: Path | None = None) -> list[str]:
    """Make sure openWakeWord's feature models are in place. Copies them from the training folder when
    present, otherwise downloads them from openWakeWord's release. Returns the names it had to add."""
    target = target or openwakeword_model_dir()
    source = source or DATA_DIR / "wakeword" / "models"
    target.mkdir(parents=True, exist_ok=True)
    added = []
    for name in FEATURE_MODELS:
        dest = target / name
        if dest.exists() and dest.stat().st_size > 0:
            continue
        local = source / name
        if local.exists() and local.stat().st_size > 0:
            shutil.copyfile(local, dest)
        else:
            tmp = dest.with_suffix(".part")
            with urllib.request.urlopen(FEATURE_MODEL_URL + name, timeout=60) as response, open(tmp, "wb") as out:
                shutil.copyfileobj(response, out)
            tmp.replace(dest)
        added.append(name)
    return added


class OpenWakeWordDetector(Detector):
    def __init__(self, model_path: Path, threshold: float = DEFAULT_THRESHOLD, model=None):
        if model is None:
            from openwakeword.model import Model  # imported here so the rest of the project loads without it

            ensure_feature_models()
            model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
        self._model = model
        self._name = next(iter(model.models))
        self.threshold = threshold
        self.last_score = 0.0

    def detect(self, frame: np.ndarray) -> bool:
        score = float(self._model.predict(frame.astype(np.int16))[self._name])
        self.last_score = score
        return score >= self.threshold
