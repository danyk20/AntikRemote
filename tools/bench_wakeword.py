"""Score wake-word sessions recorded by record_wake_bench.py: detected prompts and false wakes per hour.

Each session is replayed frame by frame through the same front end as the live service (echo cancellation,
TV guard, reference delay), so the numbers match what the service would do.

  uv run --locked python tools/bench_wakeword.py .antik-remote/wakeword/bench/* --model <onnx> \\
      --configs raw,guard,aec,aec+guard --thresholds 0.2,0.3,0.35,0.4,0.5,0.6

Configs: raw (microphone only), guard (TV guard only), aec (echo cancellation only), aec+guard (both).
A results CSV is written next to the sessions as results-<time>.csv.
"""

import argparse
import csv
import json
import sys
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from antik_remote.voice.aec import EchoCanceller
from antik_remote.voice.bench import score_triggers
from antik_remote.voice.frontend import Frontend, FrontendConfig, OfflineReference
from antik_remote.voice.models import resolve_wakeword_model
from antik_remote.voice.tv_guard import TvGuard
from antik_remote.voice.wakeword import OpenWakeWordDetector

FRAME = 1280
GUARD_THRESHOLD = 0.3
CONFIGS = ("raw", "guard", "aec", "aec+guard")


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)


def replay(session: Path, config: str, model_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Per-frame detector scores and guard rejections for one session and config."""
    mic = read_wav(session / "mic.wav")
    ref = read_wav(session / "ref.wav")
    use_reference = config != "raw"
    use_aec = "aec" in config
    use_guard = "guard" in config
    canceller = EchoCanceller() if use_aec else None
    guard = TvGuard(OpenWakeWordDetector(model_path, threshold=GUARD_THRESHOLD), threshold=GUARD_THRESHOLD) \
        if use_guard else None
    frontend = Frontend(FrontendConfig(aec=use_aec, guard=use_guard, guard_threshold=GUARD_THRESHOLD),
                        canceller, guard)
    reference = OfflineReference(ref) if use_reference else None
    detector = OpenWakeWordDetector(model_path, threshold=1.0)  # the threshold is applied later, per row
    scores, rejected = [], []
    for start in range(0, len(mic) - FRAME + 1, FRAME):
        ref_frame = reference.read(FRAME) if reference is not None else None
        clean = frontend.process(mic[start:start + FRAME], ref_frame)
        if reference is not None and frontend.pending_shift is not None:
            reference.shift(frontend.pending_shift)  # same delay correction as the live service
            frontend.pending_shift = None
        detector.detect(clean)
        scores.append(detector.last_score)
        rejected.append(frontend.reject_wake())
    return np.array(scores), np.array(rejected)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sessions", nargs="+", type=Path, help="session folders from record_wake_bench.py")
    parser.add_argument("--model", type=Path, default=None, help="wake-word model (default: installed model)")
    parser.add_argument("--configs", default=",".join(CONFIGS))
    parser.add_argument("--thresholds", default="0.2,0.3,0.35,0.4,0.5,0.6")
    args = parser.parse_args(argv)
    model = args.model or resolve_wakeword_model()
    configs = [c for c in args.configs.split(",") if c]
    thresholds = [float(t) for t in args.thresholds.split(",") if t]
    sessions = [s for s in args.sessions if (s / "labels.json").exists()]
    if not sessions:
        print("no sessions with labels.json found", file=sys.stderr)
        return 2
    if any("aec" in config for config in configs):
        EchoCanceller()  # fails early with a clear error when livekit is missing

    totals = {}  # (config, threshold) -> summed counts
    for config in configs:
        for session in sessions:
            labels = json.loads((session / "labels.json").read_text(encoding="utf-8"))
            scores, rejected = replay(session, config, model)
            print(f"{session.name} {config}: {len(scores)} frames replayed", flush=True)
            for threshold in thresholds:
                result = score_triggers(scores, rejected, threshold, labels["prompts"], tuple(labels["window"]))
                total = totals.setdefault((config, threshold), {"detected": 0, "prompts": 0, "false_wakes": 0,
                                                                "tv_hours": 0.0})
                for key in total:
                    total[key] += result[key]

    rows = []
    print(f"\n{'config':<12}{'threshold':>10}{'detected':>16}{'false wakes/h':>16}")
    for (config, threshold), total in totals.items():
        share = 100 * total["detected"] / total["prompts"] if total["prompts"] else float("nan")
        per_hour = total["false_wakes"] / total["tv_hours"] if total["tv_hours"] else float("nan")
        rows.append({"config": config, "threshold": threshold, "detected": total["detected"],
                     "prompts": total["prompts"], "detected_pct": round(share, 1),
                     "false_wakes": total["false_wakes"], "tv_hours": round(total["tv_hours"], 3),
                     "false_wakes_per_hour": round(per_hour, 2)})
        detected = f"{total['detected']}/{total['prompts']} ({share:.0f} %)" if total["prompts"] else "no prompts"
        print(f"{config:<12}{threshold:>10.2f}{detected:>16}{per_hour:>16.2f}")

    out = sessions[0].parent / f"results-{datetime.now():%Y%m%d-%H%M}.csv"
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
