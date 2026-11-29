"""Audio augmentation for wake-word training: mix in real TV sound at a set level, and add room reverberation.

Numpy only, so it runs anywhere the project runs. Everything works on float arrays in the int16 scale.
"""

import wave
from pathlib import Path

import numpy as np

RATE = 16_000


def mix_at_snr(word: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    """Add noise to the word so the word is `snr_db` above it. Power is measured over the non-silent word samples."""
    word = np.asarray(word, dtype=np.float64)
    if noise.size < word.size:
        noise = np.tile(noise, -(-word.size // noise.size))
    noise = np.asarray(noise[:word.size], dtype=np.float64)
    active = word[word != 0]
    word_power = float(np.mean(active ** 2)) if active.size else 1.0
    noise_power = float(np.mean(noise ** 2)) + 1e-12
    gain = np.sqrt(word_power / (noise_power * 10 ** (snr_db / 10)))
    return (word + gain * noise).astype(np.float32)


def synthetic_rir(rng: np.random.Generator, rt60: float, rate: int = RATE) -> np.ndarray:
    """A simple room impulse response: exponentially decaying noise that falls 60 dB in `rt60` seconds."""
    length = max(1, int(rt60 * rate))
    t = np.arange(length) / rate
    response = rng.standard_normal(length) * np.exp(-6.9 * t / rt60)
    response[0] = 1.0  # the direct sound
    return (response / np.sqrt(np.sum(response ** 2))).astype(np.float32)


def reverb(x: np.ndarray, rir: np.ndarray) -> np.ndarray:
    """Convolve with the impulse response (FFT), keep the length of x and its peak level."""
    x = np.asarray(x, dtype=np.float64)
    size = 1 << int(np.ceil(np.log2(x.size + rir.size)))
    out = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(rir.astype(np.float64), size), size)[:x.size]
    peak_in, peak_out = np.max(np.abs(x)) if x.size else 0.0, np.max(np.abs(out)) if x.size else 0.0
    if peak_out > 0:
        out *= peak_in / peak_out
    return out.astype(np.float32)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)


def tv_segments(paths, seconds: float = 2.0, hop: float = 0.5) -> np.ndarray:
    """Overlapping int16 windows cut from recorded TV microphone audio (the mic.wav of each bench session)."""
    size, step = int(seconds * RATE), int(hop * RATE)
    windows = []
    for path in paths:
        samples = read_wav(Path(path))
        for start in range(0, samples.size - size + 1, step):
            windows.append(samples[start:start + size])
    if not windows:
        return np.zeros((0, size), dtype=np.int16)
    return np.stack(windows).astype(np.int16)
