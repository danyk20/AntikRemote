"""Train your own "Antik" wake word: record takes, check them, then train.

  uv run --locked python -m antik_voice.wakeword_training record    # guided recording, at least 70 takes
  uv run --locked python -m antik_voice.wakeword_training status    # what is recorded and what is wrong
  uv run --locked python -m antik_voice.wakeword_training train     # needs the train extra, see the README

Takes are saved in .antik-remote/wakeword/takes. Run `record` again at any time to add takes or
to redo one (`--redo N`). Training always uses every valid take in that folder.
"""

import argparse
import json
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 16000
MIN_TAKES = 70
TAKE_SECONDS = 2.5
WORD = "Antik"
TAKES_DIR = Path(".antik-remote/wakeword/takes")
MANIFEST = "manifest.json"
MODEL_OUT = Path(".antik-remote/models/wakeword/antik_v2.onnx")
TRAINER = Path(__file__).resolve().parent.parent / "scripts" / "train_wakeword.py"

# Quality limits for one take.
MIN_PEAK = 1500        # below this the take is probably silent or far away
MAX_PEAK = 32000       # at or above this the take is clipped
MIN_SECONDS = 0.6      # shorter than this, the word was cut off


@dataclass
class Take:
    file: str
    seconds: float
    peak: int
    problems: list


def check_samples(samples: np.ndarray) -> tuple[float, int, list]:
    """Return (seconds, peak, problems) for one take of int16 samples."""
    seconds = len(samples) / RATE
    peak = int(np.abs(samples.astype(np.int32)).max()) if len(samples) else 0
    problems = []
    if seconds < MIN_SECONDS:
        problems.append("too short: the word was cut off")
    if peak < MIN_PEAK:
        problems.append("too quiet: speak closer or louder")
    if peak >= MAX_PEAK:
        problems.append("clipped: speak a little softer or move back")
    return seconds, peak, problems


def write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.astype(np.int16).tobytes())


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)


def load_manifest(folder: Path) -> list[dict]:
    path = folder / MANIFEST
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save_manifest(folder: Path, entries: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MANIFEST).write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")


def next_number(entries: list[dict]) -> int:
    return max((int(e["file"][:4]) for e in entries), default=0) + 1


def status(folder: Path = TAKES_DIR) -> dict:
    """Read every take, check it, and report. Works without any model installed."""
    entries = load_manifest(folder)
    takes = []
    for entry in entries:
        path = folder / entry["file"]
        if not path.exists():
            takes.append(Take(entry["file"], 0.0, 0, ["file missing"]))
            continue
        seconds, peak, problems = check_samples(read_wav(path))
        takes.append(Take(entry["file"], seconds, peak, problems))
    valid = [t for t in takes if not t.problems]
    return {
        "folder": str(folder),
        "takes": len(takes),
        "valid": len(valid),
        "problem_takes": [t for t in takes if t.problems],
        "ready": len(valid) >= MIN_TAKES,
        "still_needed": max(0, MIN_TAKES - len(valid)),
    }


def record_takes(count: int, folder: Path = TAKES_DIR, redo: int | None = None,
                 record=None, ask=input, say=print) -> list[str]:
    """Guided recording. `record(seconds) -> int16 array`. Returns the saved file names."""
    if record is None:
        import sounddevice as sd

        def record(seconds):
            data = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="int16")
            sd.wait()
            return data.reshape(-1)

    entries = load_manifest(folder)
    saved = []
    if redo is not None:
        targets = [redo]
    else:
        targets = [None] * count
    for index, target in enumerate(targets, 1):
        if target is None:
            number = next_number(entries)
        else:
            number = target
        name = f"{number:04d}.wav"
        say(f"[{index}/{len(targets)}] Take {number}. Press Enter, then say \"{WORD}\" once, clearly.")
        ask("")
        samples = record(TAKE_SECONDS)
        seconds, peak, problems = check_samples(samples)
        write_wav(folder / name, samples)
        entries = [e for e in entries if e["file"] != name] + [{"file": name, "word": WORD, "kind": "pos"}]
        save_manifest(folder, entries)
        if problems:
            say(f"  saved {name}, but please redo it: {'; '.join(problems)} (peak {peak})")
        else:
            say(f"  saved {name} ({seconds:.1f} s, peak {peak})")
        saved.append(name)
    total = status(folder)
    say(f"\n{total['valid']} valid takes; {total['still_needed']} more needed before training (minimum {MIN_TAKES}).")
    return saved


def print_status(report: dict, say=print) -> None:
    say(f"Takes folder: {report['folder']}")
    say(f"Recorded: {report['takes']}   valid: {report['valid']}   minimum for training: {MIN_TAKES}")
    for take in report["problem_takes"]:
        say(f"  {take.file}: {'; '.join(take.problems)}")
    if report["ready"]:
        say("Ready to train: uv run --locked python -m antik_voice.wakeword_training train")
    else:
        say(f"Record {report['still_needed']} more: uv run --locked python -m antik_voice.wakeword_training record")


def train(folder: Path = TAKES_DIR, steps: int = 6000) -> int:
    report = status(folder)
    if not report["ready"]:
        print_status(report)
        return 2
    if not TRAINER.exists():
        print(f"trainer missing: {TRAINER}", file=sys.stderr)
        return 2
    import subprocess

    command = [sys.executable, str(TRAINER), "--takes", str(folder), "--out", str(MODEL_OUT), "--steps", str(steps)]
    started = time.time()
    result = subprocess.run(command, check=False)
    print(f"training finished in {(time.time() - started) / 60:.1f} min with exit code {result.returncode}")
    return result.returncode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="wakeword_training", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record", help="record takes of the wake word")
    rec.add_argument("--count", type=int, default=MIN_TAKES, help=f"takes to record now (default {MIN_TAKES})")
    rec.add_argument("--redo", type=int, default=None, help="record take number N again")
    sub.add_parser("status", help="show how many valid takes there are")
    tr = sub.add_parser("train", help="train the wake-word model from the valid takes")
    tr.add_argument("--steps", type=int, default=6000)
    args = parser.parse_args(argv)

    if args.command == "record":
        try:
            record_takes(args.count, redo=args.redo)
        except KeyboardInterrupt:
            print("\nstopped; the takes recorded so far are kept")
        print_status(status())
        return 0
    if args.command == "status":
        print_status(status())
        return 0
    return train(steps=args.steps)


if __name__ == "__main__":
    sys.exit(main())
