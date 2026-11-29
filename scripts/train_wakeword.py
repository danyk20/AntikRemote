"""Train the "Antik" wake-word model from your recorded takes.

Called by `python -m antik_voice.wakeword_training train`. You can also run it directly:
  uv run --locked --extra train python scripts/train_wakeword.py --takes .antik-remote/wakeword/takes --out .antik-remote/models/wakeword/antik_v2.onnx

Inputs
- --takes: the folder with manifest.json and the recorded takes (all positives, the word "Antik").
- --features: folder with the negative data prepared by `prepare` (negative_features_partial.npy and
  validation_set_features.npy). These are openWakeWord's public feature sets, not your recordings.

Output: the ONNX model at --out, plus a report: how many of your takes it detected, and the false
alarm rate on the validation set. Ten takes are held out and never trained on, to give that report.
"""

import argparse
import json
import os
import random
import time
import wave
from pathlib import Path

import numpy as np
import scipy.special
import torch


def _shim_scipy():
    """acoustics (used by openWakeWord's trainer) imports scipy.special.sph_harm, which newer SciPy renamed to sph_harm_y.
    The trainer never calls it, so a same-name shim with the old argument order is enough."""
    if not hasattr(scipy.special, "sph_harm"):
        def sph_harm(m, n, theta, phi):
            return scipy.special.sph_harm_y(n, m, theta, phi)
        scipy.special.sph_harm = sph_harm


_shim_scipy()

from openwakeword.data import mmap_batch_generator
from openwakeword.train import Model
from openwakeword.utils import AudioFeatures

from antik_remote.paths import DATA_DIR

TOTAL = 32000  # 2 s at 16 kHz, 16 frames x 96 features
SHAPE = (16, 96)
HOLDOUT = 10
SEED = 11


def read(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def fit(clip):
    """A 2 s window with the word: the loudest part if the take is longer."""
    if len(clip) <= TOTAL:
        return np.pad(clip, (0, TOTAL - len(clip)))
    # Sliding 2 s energy with a cumulative sum: a direct convolution here takes minutes per take.
    squared = np.concatenate([[0.0], np.cumsum(clip.astype(np.float64) ** 2)])
    energy = squared[TOTAL:] - squared[:-TOTAL]
    start = int(np.argmax(energy))
    return clip[start:start + TOTAL]


def vary(clip, rng, gen):
    """One variation: shifted, louder or softer, with background noise at 12-30 dB below the word."""
    x = fit(clip).astype(np.float32)
    x = np.roll(x, rng.randint(-4000, 4000))
    x *= rng.uniform(0.4, 1.6)
    power = np.mean(x[x != 0] ** 2) if np.any(x != 0) else 1.0
    snr = rng.uniform(12, 30)
    x += gen.normal(0, np.sqrt(power / (10 ** (snr / 10))), x.shape)
    return np.clip(x, -32768, 32767).astype(np.int16)


def windows(features):
    return np.lib.stride_tricks.sliding_window_view(features, SHAPE)[:, 0]


class ChunkedWindows:
    """Validation windows in chunks. Each pass yields fresh chunks, so the whole set is never copied into one batch."""

    def __init__(self, data, size=8192):
        self.data = data
        self.size = size

    def __iter__(self):
        for start in range(0, len(self.data), self.size):
            chunk = np.ascontiguousarray(self.data[start:start + self.size])
            yield torch.from_numpy(chunk), torch.zeros(len(chunk))

    def __len__(self):
        return -(-len(self.data) // self.size)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--takes", type=Path, required=True)
    parser.add_argument("--features", type=Path, default=DATA_DIR / "wakeword/features")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=6000)
    parser.add_argument("--variants", type=int, default=30, help="variations per take")
    args = parser.parse_args()

    # Use every core the Mac reports (PyTorch's default can stay below that).
    torch.set_num_threads(os.cpu_count() or 1)
    rng = random.Random(SEED)
    gen = np.random.default_rng(SEED)
    torch.manual_seed(SEED)
    models = DATA_DIR / "wakeword/models"
    F = AudioFeatures(melspec_model_path=str(models / "melspectrogram.onnx"),
                      embedding_model_path=str(models / "embedding_model.onnx"), device="cpu")

    manifest = json.loads((args.takes / "manifest.json").read_text(encoding="utf-8"))
    takes = [args.takes / e["file"] for e in manifest if e.get("kind") == "pos"]
    rng.shuffle(takes)
    if len(takes) < HOLDOUT + 30:
        raise SystemExit(f"need at least {HOLDOUT + 30} takes, found {len(takes)}")
    test_takes, train_takes = takes[:HOLDOUT], takes[HOLDOUT:]
    print(f"takes: {len(train_takes)} for training, {len(test_takes)} held out", flush=True)

    started = time.time()
    clips = [vary(read(p), rng, gen) for p in train_takes for _ in range(args.variants)]
    print(f"made {len(clips)} variations, computing features...", flush=True)
    positive = F.embed_clips(np.stack(clips), batch_size=64).astype(np.float32)
    test_feats = [F.embed_clips(np.stack([fit(read(p))]), batch_size=1)[0] for p in test_takes]
    test_windows = np.concatenate([windows(f) for f in test_feats]).astype(np.float32)
    print(f"positive features {positive.shape}, took {time.time() - started:.0f} s", flush=True)

    feats = args.features
    positive_path = feats / "takes_positive_train.npy"
    np.save(positive_path, positive)
    val = np.load(feats / "validation_set_features.npy")
    val_windows = windows(val)[:20000].astype(np.float32)

    model = Model(n_classes=1, input_shape=SHAPE, model_type="dnn", layer_dim=128,
                  seconds_per_example=1280 * SHAPE[0] / 16000)

    files = {
        "positive": str(positive_path),
        "adversarial_negative": str(feats / "negative_features_partial.npy"),
    }
    labels = {"positive": lambda x: [1 for _ in x], "adversarial_negative": lambda x: [0 for _ in x]}
    generator = mmap_batch_generator(
        files,
        n_per_class={"positive": 50, "adversarial_negative": 400},
        data_transform_funcs={k: (lambda x, n=16: x) for k in files},
        label_transform_funcs=labels,
    )

    class Stream(torch.utils.data.IterableDataset):
        def __iter__(self):
            return generator

    X_train = torch.utils.data.DataLoader(Stream(), batch_size=None, num_workers=0)
    fp_val = windows(val)[: val.shape[0] - 16]  # the same windows as before, without a Python loop
    X_val_fp = ChunkedWindows(fp_val)
    X = np.vstack((test_windows, val_windows[:20000])).astype(np.float32)
    y = np.hstack((np.ones(len(test_windows)), np.zeros(len(val_windows[:20000])))).astype(np.float32)
    X_val = torch.utils.data.DataLoader(torch.utils.data.TensorDataset(torch.from_numpy(X), torch.from_numpy(y)),
                                        batch_size=len(y))

    started = time.time()
    best = model.auto_train(X_train=X_train, X_val=X_val, false_positive_val_data=X_val_fp,
                            steps=args.steps, max_negative_weight=1000, target_fp_per_hour=0.5)
    print(f"training took {(time.time() - started) / 60:.1f} min", flush=True)

    best = best.to("cpu").eval()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Older PyTorch (Intel Macs) has no `dynamo` option; newer versions need the legacy exporter for a single .onnx file.
    export_options = {"dynamo": False} if int(torch.__version__.split(".")[1]) >= 5 else {}
    torch.onnx.export(best, torch.rand(1, *SHAPE), str(args.out), opset_version=13, input_names=["x"],
                      output_names=["score"], dynamic_axes={"x": {0: "batch"}, "score": {0: "batch"}},
                      **export_options)
    print(f"exported {args.out}", flush=True)

    import onnxruntime as ort

    session = ort.InferenceSession(str(args.out), providers=["CPUExecutionProvider"])
    name = session.get_inputs()[0].name
    held = np.array([session.run(None, {name: w[None]})[0].max() for w in test_windows.reshape(-1, *SHAPE)[:: 1]])
    hours = val.shape[0] * 0.08 / 3600
    scores = session.run(None, {name: val_windows})[0].reshape(-1)
    for threshold in (0.5, 0.8):
        detected = float(np.mean(held > threshold))
        above = scores > threshold
        events = int(np.sum(above[1:] & ~above[:-1]) + above[0])
        print(f"threshold {threshold}: detected {detected:.0%} of the {HOLDOUT} held-out takes; "
              f"false alarms on validation {events / hours:.2f} per hour", flush=True)
    print("Set the threshold for the service with --threshold (default 0.35).", flush=True)


if __name__ == "__main__":
    main()
