"""TV sound as a reference signal for the voice service.

The browser tap (player_tap.js) sends the TV's own audio over UDP on 127.0.0.1. This module decodes those packets
to 16 kHz int16, keeps the newest few seconds in a buffer, and hands the voice service one frame at a time, so the
TV can be removed from the microphone (echo cancellation) and compared with a wake word heard from the TV.
Nothing here needs the TV: if no packets arrive, `active()` is False and the service runs as before.
"""

import logging
import socket
import struct
import threading
import time

import numpy as np

from antik_remote.config import TAP_PORT

LOG = logging.getLogger(__name__)
RATE = 16_000
HEADER = struct.Struct("<I")  # sample rate of the packet, little-endian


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


def split_packet(data: bytes) -> tuple[int, np.ndarray]:
    """uint32 LE rate + int16 mono -> (rate, samples). Rate 0 and no samples for a broken packet."""
    if len(data) < HEADER.size:
        return 0, np.zeros(0, dtype=np.int16)
    (rate,) = HEADER.unpack_from(data)
    samples = np.frombuffer(data[HEADER.size:HEADER.size + (len(data) - HEADER.size) // 2 * 2], dtype="<i2")
    return rate, samples


def decode_packet(data: bytes) -> np.ndarray:
    """One packet on its own -> int16 at 16 kHz. The receiver uses a Resampler that keeps state across packets."""
    rate, samples = split_packet(data)
    if rate == 0 or samples.size == 0:
        return np.zeros(0, dtype=np.int16)
    return Resampler(rate).process(samples)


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


class ReferenceReceiver:
    """Daemon thread: listens on UDP 127.0.0.1:port, decodes each packet and pushes it into the buffer."""

    def __init__(self, buffer: ReferenceBuffer, port: int = TAP_PORT):
        self.buffer = buffer
        self.port = port
        self.packets = 0
        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self._resampler = None

    def start(self) -> "ReferenceReceiver":
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("127.0.0.1", self.port))
        except OSError as error:
            LOG.warning("TV reference not available on port %s: %s", self.port, error)
            return self
        self.port = sock.getsockname()[1]
        sock.settimeout(0.5)
        self._sock = sock
        self._thread = threading.Thread(target=self._run, name="tv-reference", daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            rate, raw = split_packet(data)
            if rate == 0 or raw.size == 0:
                continue
            if self._resampler is None or self._resampler.rate_in != rate:
                self._resampler = Resampler(rate)
            samples = self._resampler.process(raw)
            if samples.size:
                self.packets += 1
                self.buffer.push(samples)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._sock:
            self._sock.close()
        self._sock = None
        self._thread = None
