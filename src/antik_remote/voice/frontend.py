"""Audio front end for the wake word: TV reference delay, echo cancellation and the TV guard in one place.

The live service and the offline benchmark (tools/bench_wakeword.py) both use this module, so they measure the same
thing. There is no audio device here.

Delay convention: `estimate_lag(mic, ref)` returns how many samples later the microphone hears the reference.
The reference buffer delivers samples in order, so to make the paired reference line up with the microphone the
caller applies `pending_shift` with `ReferenceBuffer.shift(pending_shift)` (a positive shift prepends zeros, which
makes the reference later). The shift is chosen so the reference stays `target_lead_ms` ahead of the microphone,
which is what echo cancellation expects.
"""

import logging
from dataclasses import dataclass

import numpy as np

from antik_remote.voice.delay import estimate_lag
from antik_remote.voice.tv_reference import RATE

LOG = logging.getLogger(__name__)
MIN_CORRECTION = 160  # 10 ms: smaller corrections are not worth applying


@dataclass
class FrontendConfig:
    aec: bool = True
    guard: bool = True
    guard_threshold: float = 0.3
    estimate_every_seconds: float = 5.0
    history_seconds: float = 4.0
    max_lag_seconds: float = 0.8
    target_lead_ms: float = 40.0  # keep the reference this far ahead of the mic for AEC
    min_confidence: float = 6.0
    min_ref_rms: float = 100.0  # do not estimate the delay when the TV is (nearly) silent


class OfflineReference:
    """Same read/shift interface as ReferenceBuffer, but reads from a recorded array."""

    def __init__(self, samples: np.ndarray):
        self._data = np.asarray(samples, dtype=np.int16)
        self._pos = 0

    def read(self, n: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.int16)
        chunk = self._data[self._pos:self._pos + n]
        out[:chunk.size] = chunk
        self._pos += n
        return out

    def shift(self, samples: int) -> None:
        """>0 prepends zeros (reference later); <0 skips the oldest samples (reference earlier)."""
        if samples > 0:
            self._data = np.concatenate([np.zeros(samples, dtype=np.int16), self._data[self._pos:]])
            self._pos = 0
        elif samples < 0:
            self._pos = min(self._data.size, self._pos - samples)


class Frontend:
    def __init__(self, config: FrontendConfig, canceller=None, guard=None):
        self.config = config
        self.canceller = canceller
        self.guard = guard
        self.pending_shift: int | None = None
        self.delay_ms: float | None = None
        self.erle_db: float | None = None
        self._history = int(config.history_seconds * RATE)
        self._target = int(round(config.target_lead_ms * RATE / 1000))
        self._max_lag = int(config.max_lag_seconds * RATE)
        self._mic = np.zeros(0, dtype=np.float64)
        self._ref = np.zeros(0, dtype=np.float64)
        self._since_estimate = 0
        self._power_in = None
        self._power_out = None

    def process(self, mic: np.ndarray, ref: np.ndarray | None) -> np.ndarray:
        """One frame in, one frame out. With no reference (no TV tap) the microphone passes through unchanged."""
        if ref is None:
            return mic
        self._remember(mic, ref)
        self._maybe_estimate()
        if self.guard is not None:
            self.guard.observe(ref)
        if self.canceller is None:
            return mic
        try:
            cleaned = self.canceller.process(mic, ref)
        except Exception:  # a broken canceller must not stop listening: fall back to the raw microphone
            LOG.exception("echo cancellation failed; using the microphone unchanged")
            self.canceller = None
            return mic
        self._track_erle(mic, cleaned, ref)
        return cleaned

    def reject_wake(self) -> bool:
        return self.guard is not None and self.guard.tv_said_it()

    def _remember(self, mic: np.ndarray, ref: np.ndarray) -> None:
        self._mic = np.concatenate([self._mic, np.asarray(mic, dtype=np.float64)])[-self._history:]
        self._ref = np.concatenate([self._ref, np.asarray(ref, dtype=np.float64)])[-self._history:]
        self._since_estimate += len(mic)

    def _maybe_estimate(self) -> None:
        if self._since_estimate < self.config.estimate_every_seconds * RATE:
            return
        if self._mic.size < self._history:
            return  # wait until the history is full
        self._since_estimate = 0
        if _rms(self._ref) <= self.config.min_ref_rms:
            return
        lag, confidence = estimate_lag(self._mic, self._ref, self._max_lag)
        if confidence < self.config.min_confidence:
            return
        self.delay_ms = lag * 1000 / RATE
        correction = lag - self._target
        if abs(correction) > MIN_CORRECTION:
            self.pending_shift = correction
            # The history was paired with the old alignment: start again so the shift is not applied twice.
            self._mic = np.zeros(0, dtype=np.float64)
            self._ref = np.zeros(0, dtype=np.float64)

    def _track_erle(self, mic: np.ndarray, cleaned: np.ndarray, ref: np.ndarray) -> None:
        if _rms(ref) <= self.config.min_ref_rms:
            return
        power_in = float(np.mean(np.asarray(mic, dtype=np.float64) ** 2)) + 1e-9
        power_out = float(np.mean(np.asarray(cleaned, dtype=np.float64) ** 2)) + 1e-9
        self._power_in = power_in if self._power_in is None else 0.95 * self._power_in + 0.05 * power_in
        self._power_out = power_out if self._power_out is None else 0.95 * self._power_out + 0.05 * power_out
        self.erle_db = 10 * float(np.log10(self._power_in / self._power_out))


def _rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.asarray(samples, dtype=np.float64) ** 2))) if samples.size else 0.0
