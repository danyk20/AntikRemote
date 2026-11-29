"""TV sound as a reference signal for the voice service.

The Mac plays the TV through a Multi-Output Device that includes BlackHole (a virtual audio device), so BlackHole's
input carries exactly what the speakers play: the TV, and the service's own chimes and speech. This module reads that
input, converts it to 16 kHz mono int16, keeps the newest few seconds in a buffer, and hands the voice service one
frame at a time, so the TV can be removed from the microphone (echo cancellation) and compared with a wake word heard
from the TV. The TV stream itself is DRM-protected, so the browser cannot hand its sound over; the loopback can.
If no BlackHole device exists, `LoopbackReceiver.start()` logs why and the service runs as before.
"""

import logging
import threading
import time

import numpy as np

LOG = logging.getLogger(__name__)
RATE = 16_000
LOOPBACK_NAME = "BlackHole"  # default: the first input device whose name contains this


class Resampler:
    """Streaming resampler to 16 kHz: low-pass filter (no aliasing), then linear interpolation.

    It keeps its filter history and its position between packets, so packet sizes that do not divide evenly
    (4096 samples at 44.1 or 48 kHz) do not lose fractions of a sample and the TV reference does not drift."""

    TAPS = 63

    def __init__(self, rate_in: int):
        self.rate_in = rate_in
        self._step = rate_in / RATE
        cutoff = 0.45 * RATE / rate_in  # just under 8 kHz, as a fraction of the input rate
        n = np.arange(self.TAPS) - (self.TAPS - 1) / 2
        taps = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hamming(self.TAPS)
        self._taps = taps / taps.sum()
        self._history = np.zeros(self.TAPS - 1)
        self._prev = 0.0  # last filtered sample of the previous packet
        self._next = 0.0  # position of the next output sample, in input samples from this packet's start

    def process(self, samples: np.ndarray) -> np.ndarray:
        x = np.asarray(samples, dtype=np.float64)
        if x.size == 0:
            return np.zeros(0, dtype=np.int16)
        if self.rate_in == RATE:
            return np.asarray(samples, dtype=np.int16)
        filtered = np.convolve(np.concatenate([self._history, x]), self._taps, mode="valid")
        self._history = np.concatenate([self._history, x])[-(self.TAPS - 1):]
        extended = np.concatenate([[self._prev], filtered])  # index j is input sample j - 1
        count = int(np.floor((x.size - 1 - self._next) / self._step)) + 1
        positions = self._next + self._step * np.arange(max(count, 0))
        out = np.interp(positions + 1, np.arange(extended.size), extended)
        self._prev = filtered[-1]
        self._next = (positions[-1] + self._step - x.size) if count > 0 else self._next - x.size
        return np.clip(np.round(out), -32768, 32767).astype(np.int16)


class ReferenceBuffer:
    """FIFO of 16 kHz int16 TV samples, thread-safe. Keeps at most `max_seconds`, dropping the oldest samples."""

    def __init__(self, max_seconds: float = 3.0):
        self._max = int(max_seconds * RATE)
        self._data = np.zeros(0, dtype=np.int16)
        self._lock = threading.Lock()
        self._last_push = 0.0

    def push(self, samples: np.ndarray) -> None:
        with self._lock:
            self._data = np.concatenate([self._data, np.asarray(samples, dtype=np.int16)])
            if self._data.size > self._max:
                self._data = self._data[self._data.size - self._max:]
            self._last_push = time.monotonic()

    def read(self, n: int) -> np.ndarray:
        """Take the next n samples. When the buffer runs short, the rest is zeros."""
        with self._lock:
            taken = self._data[:n]
            self._data = self._data[taken.size:]
        if taken.size < n:
            taken = np.concatenate([taken, np.zeros(n - taken.size, dtype=np.int16)])
        return taken

    def shift(self, samples: int) -> None:
        """Move the reference in time. >0 prepends that many zeros (the reference becomes later);
        <0 drops that many of the oldest samples (the reference becomes earlier)."""
        with self._lock:
            if samples > 0:
                self._data = np.concatenate([np.zeros(samples, dtype=np.int16), self._data])
            elif samples < 0:
                self._data = self._data[min(-samples, self._data.size):]

    def active(self, within: float = 2.0) -> bool:
        """True when a packet arrived in the last `within` seconds."""
        with self._lock:
            return self._last_push > 0 and time.monotonic() - self._last_push <= within

    def buffered(self) -> int:
        with self._lock:
            return int(self._data.size)


def find_loopback_device(name: str = LOOPBACK_NAME, devices=None):
    """Index of the first input device whose name contains `name` (case-insensitive), or None."""
    if devices is None:
        import sounddevice as sd

        devices = sd.query_devices()
    for index, device in enumerate(devices):
        if name.lower() in device["name"].lower() and device["max_input_channels"] > 0:
            return index
    return None


class LoopbackReceiver:
    """Reads the loopback device (BlackHole) and pushes 16 kHz mono into the buffer.

    The device is opened at its own sample rate, so the Multi-Output Device's rate is never changed."""

    def __init__(self, buffer: ReferenceBuffer, device: str | int | None = None):
        self.buffer = buffer
        self.device = device
        self.packets = 0
        self.name = None
        self._stream = None
        self._resampler = None

    def start(self) -> "LoopbackReceiver":
        try:
            import sounddevice as sd

            index = self.device if isinstance(self.device, int) else find_loopback_device(self.device or LOOPBACK_NAME)
            if index is None:
                LOG.warning("TV reference off: no %s input device (install BlackHole 2ch)",
                            self.device or LOOPBACK_NAME)
                return self
            info = sd.query_devices(index)
            rate = int(info["default_samplerate"])
            channels = min(2, int(info["max_input_channels"]))
            self._resampler = Resampler(rate)
            self._stream = sd.InputStream(device=index, samplerate=rate, channels=channels, dtype="int16",
                                          blocksize=rate // 20, callback=self._callback)
            self._stream.start()
            self.name = info["name"]
            LOG.info("TV reference from %s (%d Hz, %d ch)", self.name, rate, channels)
        except Exception as error:  # no device, or it cannot be opened: run without the reference
            LOG.warning("TV reference off: %s", error)
            self._stream = None
        return self

    def _callback(self, indata, frames, time_info, status) -> None:
        mono = indata.astype(np.int32).mean(axis=1) if indata.ndim > 1 else indata
        self.packets += 1
        self.buffer.push(self._resampler.process(mono))

    def running(self) -> bool:
        return self._stream is not None

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
