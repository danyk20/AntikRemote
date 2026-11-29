"""Echo cancellation: removes the TV sound from the microphone with WebRTC AEC3 (through the livekit package).

The voice service feeds the TV reference (what the speakers play) and the microphone frame together. Without livekit,
or with --no-aec, `make_canceller` returns None and the microphone is used unchanged.
"""

import logging

import numpy as np

from antik_remote.voice.tv_reference import RATE

LOG = logging.getLogger(__name__)
CHUNK = RATE // 100  # WebRTC needs exactly 10 ms per call: 160 samples at 16 kHz
FRAME = 1280  # 80 ms, what the listener works with
DEFAULT_STREAM_DELAY_MS = 40  # the reference is kept this far ahead of the microphone (see frontend.py)
_warned = False


class EchoCanceller:
    """WebRTC AEC3 through livekit. process(mic, ref) takes and returns one 1280-sample int16 frame."""

    def __init__(self, noise_suppression: bool = False, stream_delay_ms: int = DEFAULT_STREAM_DELAY_MS):
        from livekit import rtc  # raises ImportError when livekit is not installed

        self._rtc = rtc
        # Noise suppression is off by default: it can hurt the wake word.
        self._apm = rtc.AudioProcessingModule(echo_cancellation=True, noise_suppression=noise_suppression,
                                              high_pass_filter=True, auto_gain_control=False)
        self._apm.set_stream_delay_ms(stream_delay_ms)

    def process(self, mic: np.ndarray, ref: np.ndarray) -> np.ndarray:
        mic = np.asarray(mic, dtype=np.int16)
        ref = np.asarray(ref, dtype=np.int16)
        out = np.empty(FRAME, dtype=np.int16)
        for start in range(0, FRAME, CHUNK):
            far = self._frame(ref[start:start + CHUNK])
            self._apm.process_reverse_stream(far)
            near = self._frame(mic[start:start + CHUNK])
            self._apm.process_stream(near)
            out[start:start + CHUNK] = np.frombuffer(bytes(near.data), dtype=np.int16)
        return out

    def _frame(self, samples: np.ndarray):
        data = np.ascontiguousarray(samples, dtype=np.int16).tobytes()
        return self._rtc.AudioFrame(data, RATE, 1, CHUNK)


def make_canceller(enabled: bool):
    """EchoCanceller, or None when disabled or livekit cannot be imported (warns once)."""
    global _warned
    if not enabled:
        return None
    try:
        return EchoCanceller()
    except ImportError as error:
        if not _warned:
            LOG.warning("echo cancellation off: livekit not available (%s)", error)
            _warned = True
        return None
