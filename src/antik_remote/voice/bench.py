"""Scoring for the wake-word benchmark: how many prompted "Antik" words were heard, and how many false wakes.

The recordings come from tools/record_wake_bench.py and are replayed by tools/bench_wakeword.py. This module only
turns per-frame detector scores into counts, so it can be tested without audio.
"""

from collections.abc import Sequence

import numpy as np

FRAME_SECONDS = 0.08


def score_triggers(scores: Sequence[float], rejected: Sequence[bool], threshold: float,
                   prompts_s: Sequence[float], window: tuple[float, float], frame_s: float = FRAME_SECONDS,
                   debounce_s: float = 2.0) -> dict:
    """Count triggers. A trigger is a frame with score >= threshold that the TV guard did not reject, and at least
    `debounce_s` after the previous trigger. A prompt counts as detected when a trigger falls inside its window
    (prompt + window[0] .. prompt + window[1], both ends included). Other triggers are false wakes.
    tv_hours is the recording time outside the prompt windows."""
    scores = np.asarray(scores, dtype=np.float64)
    rejected = np.asarray(rejected, dtype=bool)
    if scores.shape != rejected.shape:
        raise ValueError("scores and rejected must have the same length")
    duration = scores.size * frame_s
    triggers = []
    last = -np.inf
    for index in np.flatnonzero((scores >= threshold) & ~rejected):
        when = index * frame_s
        if when - last >= debounce_s:
            triggers.append(when)
            last = when
    low, high = window
    detected = sum(
        1 for prompt in prompts_s if any(prompt + low <= when <= prompt + high for when in triggers))
    inside = [when for when in triggers if any(prompt + low <= when <= prompt + high for prompt in prompts_s)]
    window_time = sum(min(duration, prompt + high) - max(0.0, prompt + low) for prompt in prompts_s
                      if min(duration, prompt + high) > max(0.0, prompt + low))
    return {
        "detected": detected,
        "prompts": len(prompts_s),
        "false_wakes": len(triggers) - len(inside),
        "tv_hours": max(0.0, duration - window_time) / 3600,
    }
