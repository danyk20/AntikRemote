"""Microphone capture and WAV helpers. Audio is kept in memory or in temporary files only."""

import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000
CHANNELS = 1


def record(seconds: float, device: int | str | None = None) -> np.ndarray:
    """Record mono 16 kHz int16 audio for the given number of seconds."""
    import sounddevice as sd  # imported lazily so the module loads without an audio device

    frames = int(seconds * SAMPLE_RATE)
    samples = sd.rec(frames, samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="int16", device=device)
    sd.wait()
    return samples.reshape(-1)


def write_wav(path: Path, samples: np.ndarray) -> None:
    """Write int16 mono samples as a 16-bit PCM WAV file."""
    if samples.dtype != np.int16:
        raise ValueError("samples must be int16")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(samples.tobytes())
