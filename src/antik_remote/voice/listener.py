"""Listening loop: wait for the wake word, record one command, transcribe it, hand the text on.

The wake-word engine is injected as a detector with detect(frame) -> bool, so the state machine
can be tested without audio hardware. Frames are 16 kHz mono int16 (80 ms each, as openWakeWord expects).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import numpy as np

FRAME_SECONDS = 0.08


class Detector:
    def detect(self, frame: np.ndarray) -> bool:  # pragma: no cover - interface
        raise NotImplementedError


class State(Enum):
    IDLE = "idle"
    LISTENING = "listening"


@dataclass
class ListenerConfig:
    listen_seconds: float = 5.0  # longest command after the wake word
    end_silence_seconds: float = 1.5  # silence that ends a command; long enough that a pause after 'na' does not cut the channel name
    debounce_seconds: float = 2.0  # ignore wake words right after an action
    speech_rms_min: float = 40.0  # absolute floor: quieter frames are never speech
    speech_over_noise: float = 3.0  # speech must be this many times louder than the room's background


@dataclass
class Listener:
    detector: Detector
    transcribe: Callable[[np.ndarray], str]
    on_text: Callable[[str], None]
    config: ListenerConfig = field(default_factory=ListenerConfig)
    on_wake: Optional[Callable[[], None]] = None  # called when the wake word fires
    on_done: Optional[Callable[[], None]] = None  # called after the command is handled

    def __post_init__(self):
        self.state = State.IDLE
        self.speaking = False  # set while the assistant is talking, so it does not hear itself
        self._elapsed = 0.0
        self._cooldown_until = 0.0
        self._buffer: list[np.ndarray] = []
        self._listen_started = 0.0
        self._silence = 0.0
        self._heard_speech = False
        self._background: list[float] = []  # recent loudness while idle, to estimate the room's noise

    def set_speaking(self, speaking: bool) -> None:
        self.speaking = speaking

    def feed(self, frame: np.ndarray) -> None:
        """Process one 80 ms frame."""
        self._elapsed += FRAME_SECONDS
        if self.speaking:
            return
        if self.state is State.IDLE:
            self._idle(frame)
        else:
            self._listening(frame)

    def listen_now(self) -> None:
        """Listen for an answer right away, without the wake word (used for yes or no)."""
        self.state = State.LISTENING
        self._buffer = []
        self._listen_started = self._elapsed
        self._silence = 0.0
        self._heard_speech = False

    def _idle(self, frame: np.ndarray) -> None:
        self._background.append(_rms(frame))
        del self._background[:-60]  # about 5 s of recent idle frames
        if self._elapsed < self._cooldown_until:
            return
        if self.detector.detect(frame):
            self.state = State.LISTENING
            if self.on_wake:
                self.on_wake()
            self._buffer = []
            self._listen_started = self._elapsed
            self._silence = 0.0
            self._heard_speech = False

    def _listening(self, frame: np.ndarray) -> None:
        self._buffer.append(frame)
        if self._is_speech(frame):
            self._heard_speech = True
            self._silence = 0.0
        else:
            self._silence += FRAME_SECONDS

        ended_by_silence = self._heard_speech and self._silence >= self.config.end_silence_seconds
        ended_by_timeout = self._elapsed - self._listen_started >= self.config.listen_seconds
        if ended_by_silence or ended_by_timeout:
            self._finish()

    def _finish(self) -> None:
        audio = np.concatenate(self._buffer) if self._buffer else np.zeros(0, dtype=np.int16)
        heard = self._heard_speech
        self._buffer = []
        self.state = State.IDLE
        self._cooldown_until = self._elapsed + self.config.debounce_seconds
        try:
            if heard:
                self.on_text(self.transcribe(audio))
        finally:
            if self.on_done:
                self.on_done()

    def _is_speech(self, frame: np.ndarray) -> bool:
        noise = float(np.percentile(self._background, 50)) if self._background else 0.0
        threshold = max(self.config.speech_rms_min, self.config.speech_over_noise * noise)
        return _rms(frame) >= threshold


def _rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float64) ** 2))) if frame.size else 0.0
