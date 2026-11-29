"""Train your own "Antik" wake word: record takes, check them, then train.

  uv run --locked python -m antik_voice.wakeword_training guided --preset normal   # record, train and install in one go
  uv run --locked python -m antik_voice.wakeword_training record    # guided recording, at least 70 takes
  uv run --locked python -m antik_voice.wakeword_training status    # what is recorded and what is wrong
  uv run --locked python -m antik_voice.wakeword_training train     # downloads the public data on first use, then trains

Takes are saved in .antik-remote/wakeword/takes. Run `record` again at any time to add takes or
to redo one (`--redo N`). Training always uses every valid take in that folder.

Presets (more takes and longer training give better detection):
  fast     40 takes, 3000 training steps   about 5 minutes of training on an Intel iMac
  normal   70 takes, 6000 training steps   about 10 minutes on an Intel iMac
  precise  150 takes, 12000 training steps about 20 minutes on an Intel iMac
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from antik_remote.paths import DATA_DIR, PROJECT_ROOT

RATE = 16000
MIN_TAKES = 70
TAKE_SECONDS = 2.5
WORD = "Antik"
TAKES_DIR = DATA_DIR / "wakeword/takes"
MANIFEST = "manifest.json"
MODEL_OUT = DATA_DIR / "wakeword/candidates/antik_v2.onnx"  # a candidate: copied into models/wakeword when training succeeds
INSTALLED_DIR = DATA_DIR / "models/wakeword"
ROOT = PROJECT_ROOT
TRAINER = ROOT / "scripts" / "train_wakeword.py"
FETCHER = ROOT / "scripts" / "fetch_wakeword_data.py"
INTEL_REQUIREMENTS = ROOT / "scripts" / "requirements-train-intel.txt"
INTEL_ENV = DATA_DIR / "train-venv"  # Intel Macs train in this environment (PyTorch 2.2 has Intel wheels)
FEATURES = DATA_DIR / "wakeword/features"
BENCH_DIR = DATA_DIR / "wakeword/bench"  # TV recordings from tools/record_wake_bench.py (optional)
NOISY_EVERY = 3  # every third take is said with background noise (TV, music, fan)


@dataclass(frozen=True)
class Preset:
    takes: int
    steps: int
    variants: int


PRESETS = {
    "fast": Preset(takes=40, steps=3000, variants=30),
    "normal": Preset(takes=MIN_TAKES, steps=6000, variants=30),
    "precise": Preset(takes=150, steps=12000, variants=40),
}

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


def is_noisy(number: int) -> bool:
    return number % NOISY_EVERY == 0


def status(folder: Path = TAKES_DIR, minimum: int = MIN_TAKES) -> dict:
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
        "minimum": minimum,
        "ready": len(valid) >= minimum,
        "still_needed": max(0, minimum - len(valid)),
    }


def record_takes(count: int, folder: Path = TAKES_DIR, redo: int | None = None,
                 record=None, ask=input, say=print, minimum: int = MIN_TAKES) -> list[str]:
    """Guided recording. `record(seconds) -> int16 array`. Returns the saved file names.

    Every third take is said with background noise, so the model also learns the word in a room with a TV or music.
    """
    if record is None:
        import sounddevice as sd

        def record(seconds):
            data = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="int16")
            sd.wait()
            return data.reshape(-1)

    entries = load_manifest(folder)
    saved = []
    targets = [redo] if redo is not None else [None] * count
    for index, target in enumerate(targets, 1):
        number = next_number(entries) if target is None else target
        name = f"{number:04d}.wav"
        noisy = is_noisy(number)
        if noisy:
            say(f"[{index}/{len(targets)}] Take {number}, WITH NOISE. Turn on background noise now "
                f"(TV or music at normal volume, or a fan). Press Enter, then say \"{WORD}\" once, clearly.")
        else:
            say(f"[{index}/{len(targets)}] Take {number}, quiet room. Press Enter, then say \"{WORD}\" once, clearly.")
        ask("")
        samples = record(TAKE_SECONDS)
        seconds, peak, problems = check_samples(samples)
        write_wav(folder / name, samples)
        entry = {"file": name, "word": WORD, "kind": "pos", "env": "noisy" if noisy else "quiet"}
        entries = [e for e in entries if e["file"] != name] + [entry]
        save_manifest(folder, entries)
        if problems:
            say(f"  saved {name}, but please redo it: {'; '.join(problems)} (peak {peak})")
        else:
            say(f"  saved {name} ({seconds:.1f} s, peak {peak})")
        saved.append(name)
    total = status(folder, minimum)
    say(f"\n{total['valid']} valid takes; {total['still_needed']} more needed before training (minimum {minimum}).")
    return saved


def print_status(report: dict, say=print) -> None:
    minimum = report["minimum"]
    say(f"Takes folder: {report['folder']}")
    say(f"Recorded: {report['takes']}   valid: {report['valid']}   minimum for training: {minimum}")
    for take in report["problem_takes"]:
        say(f"  {take.file}: {'; '.join(take.problems)}")
    if report["ready"]:
        say("Ready to train: uv run --locked python -m antik_voice.wakeword_training train")
    else:
        say(f"Record {report['still_needed']} more: uv run --locked python -m antik_voice.wakeword_training record")


def prepare(yes: bool) -> int:
    """Download the public negative and validation data needed for training (about 3.2 GB, resumable)."""
    print("This downloads openWakeWord's public feature sets, about 3.2 GB in total:")
    print("  validation_set_features.npy (about 185 MB) and negative_features_partial.npy (about 3 GB)")
    print(f"  from huggingface.co/datasets/davidscripka/openwakeword_features into {FEATURES}")
    if not yes:
        print("Run again with --yes to start the download.")
        return 1
    return subprocess.run(["uv", "run", "--locked", "python", str(FETCHER)], cwd=ROOT, check=False).returncode


def intel_train_python() -> str:
    """Build (once) the training environment for Intel Macs, which have no PyTorch 2.15 build."""
    venv = Path(os.getcwd()) / INTEL_ENV
    python = venv / "bin" / "python"
    marker = venv / ".antik-ready"
    if not marker.exists():
        print("Setting up the Intel training environment (once, about 5 minutes)...", flush=True)
        subprocess.run(["uv", "venv", "--python", "3.12", str(venv)], check=True)
        subprocess.run(["uv", "pip", "install", "--python", str(python), "-r", str(INTEL_REQUIREMENTS)], check=True)
        marker.write_text("ready\n", encoding="utf-8")
    return str(python)


def train_command() -> list[str]:
    # ANTIK_TRAIN_PYTHON selects any training environment built separately.
    override = os.environ.get("ANTIK_TRAIN_PYTHON")
    if override:
        return [override]
    if platform.machine() == "x86_64":
        return [intel_train_python()]
    return ["uv", "run", "--locked", "--extra", "train", "python"]


def tv_session_names(bench: Path = BENCH_DIR) -> list[str]:
    """Names of the TV-only bench sessions (folders ending in -tv that have a mic.wav)."""
    if not bench.exists():
        return []
    return sorted(p.name for p in bench.glob("*-tv") if (p / "mic.wav").exists())


def train(folder: Path = TAKES_DIR, steps: int = 6000, variants: int = 30, minimum: int = MIN_TAKES) -> int:
    report = status(folder, minimum)
    if not report["ready"]:
        print_status(report)
        return 2
    if not (FEATURES / "negative_features_partial.npy").exists():
        print("Training data is not on this computer yet. Downloading it now (about 3.2 GB, resumable).")
        if prepare(yes=True) != 0:
            print("The download did not finish. Run the same command again to resume it.")
            return 2
    command = [*train_command(), str(TRAINER),
               "--takes", str(folder), "--features", str(FEATURES), "--out", str(MODEL_OUT),
               "--steps", str(steps), "--variants", str(variants)]
    tv_sessions = tv_session_names()
    if tv_sessions:
        print(f"using real TV audio from {len(tv_sessions)} session(s): {', '.join(tv_sessions)}")
        command += ["--tv-audio", str(BENCH_DIR)]
    started = time.time()
    result = subprocess.run(command, cwd=ROOT, check=False)
    print(f"training finished in {(time.time() - started) / 60:.1f} min with exit code {result.returncode}")
    return result.returncode


def install_model() -> Path:
    """Copy the trained candidate (and its weights file) into the models folder the service reads."""
    INSTALLED_DIR.mkdir(parents=True, exist_ok=True)
    target = INSTALLED_DIR / MODEL_OUT.name
    shutil.copyfile(MODEL_OUT, target)
    data = MODEL_OUT.with_name(MODEL_OUT.name + ".data")
    if data.exists():
        shutil.copyfile(data, INSTALLED_DIR / data.name)
    return target


def guided(preset_name: str, folder: Path = TAKES_DIR, record=None, ask=input, say=print) -> int:
    """Record until the preset has enough valid takes, train, then install the model for the service."""
    preset = PRESETS[preset_name]
    say(f"Training the '{preset_name}' option: {preset.takes} takes, {preset.steps} training steps.")
    say("Say \"Antik\" when asked. Some takes are with background noise (TV or music) on purpose.")
    while True:
        report = status(folder, preset.takes)
        if report["ready"]:
            break
        say(f"{report['still_needed']} more valid takes needed.")
        record_takes(report["still_needed"], folder, record=record, ask=ask, say=say, minimum=preset.takes)
    code = train(folder, steps=preset.steps, variants=preset.variants, minimum=preset.takes)
    if code != 0:
        say("Training did not finish. Run the same command again to continue; the takes are kept.")
        return code
    target = install_model()
    say(f"Installed the wake-word model: {target}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="wakeword_training", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record", help="record takes of the wake word")
    rec.add_argument("--count", type=int, default=MIN_TAKES, help=f"takes to record now (default {MIN_TAKES})")
    rec.add_argument("--redo", type=int, default=None, help="record take number N again")
    sub.add_parser("status", help="show how many valid takes there are")
    pre = sub.add_parser("prepare", help="download the public training data (about 3.2 GB)")
    pre.add_argument("--yes", action="store_true", help="confirm the download")
    tr = sub.add_parser("train", help="train the wake-word model from the valid takes (downloads data on first use)")
    tr.add_argument("--preset", choices=sorted(PRESETS), default="normal", help="sets takes, steps and variants")
    tr.add_argument("--steps", type=int, default=None, help="override the preset's training steps")
    tr.add_argument("--variants", type=int, default=None, help="override the preset's variations per take")
    gd = sub.add_parser("guided", help="record, train and install the model (fast, normal or precise)")
    gd.add_argument("--preset", choices=sorted(PRESETS), default="normal")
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
    if args.command == "prepare":
        return prepare(args.yes)
    if args.command == "guided":
        try:
            return guided(args.preset)
        except KeyboardInterrupt:
            print("\nstopped; the takes recorded so far are kept. Run the same command again to continue.")
            return 130
    preset = PRESETS[args.preset]
    return train(steps=args.steps or preset.steps, variants=args.variants or preset.variants, minimum=preset.takes)


if __name__ == "__main__":
    sys.exit(main())
