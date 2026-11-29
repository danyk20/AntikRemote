"""How late the microphone hears the TV, estimated with GCC-PHAT (generalized cross-correlation).

PHAT whitening makes the correlation peak sharp even when the TV sound is mostly low frequencies.
Numpy only, so it runs in the live service without scipy.
"""

import numpy as np


def estimate_lag(mic: np.ndarray, ref: np.ndarray, max_lag: int) -> tuple[int, float]:
    """GCC-PHAT. Returns (lag, confidence). lag > 0 means the mic hears the reference `lag` samples later.
    confidence = peak / mean(|correlation|) over the searched range. Inputs: equal-length float arrays."""
    mic = np.asarray(mic, dtype=np.float64)
    ref = np.asarray(ref, dtype=np.float64)
    if mic.size != ref.size or mic.size == 0:
        raise ValueError("mic and ref must be non-empty and the same length")
    nfft = 1 << int(np.ceil(np.log2(2 * mic.size)))
    spectrum = np.fft.rfft(mic, nfft) * np.conj(np.fft.rfft(ref, nfft))
    spectrum /= np.abs(spectrum) + 1e-9  # PHAT: keep only the phase
    correlation = np.fft.irfft(spectrum, nfft)
    # Lags 0..max_lag sit at the start of the array; negative lags wrap to the end.
    searched = np.concatenate([correlation[nfft - max_lag:], correlation[:max_lag + 1]])
    lags = np.arange(-max_lag, max_lag + 1)
    magnitude = np.abs(searched)
    best = int(np.argmax(magnitude))
    confidence = float(magnitude[best] / (np.mean(magnitude) + 1e-12))
    return int(lags[best]), confidence
