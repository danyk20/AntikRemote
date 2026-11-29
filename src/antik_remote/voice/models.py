"""Voice model manifest and background installer.

The app ships this manifest, not the model files. On first start a background thread downloads each
model to .antik-remote/models, checks its SHA-256, and only then moves it into place. A model with no
pinned URL or checksum is skipped, never guessed.
"""

import hashlib
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from antik_remote.paths import DATA_DIR, PROJECT_ROOT

MODELS_DIR = DATA_DIR / "models"


@dataclass(frozen=True)
class ModelFile:
    name: str
    purpose: str
    sha256: str | None  # None until the checksum is pinned from a verified download
    url: str | None     # None until the source is confirmed


MANIFEST = [
    # Default speech model: Canary 1B v2 tuned for Slovak.
    ModelFile("canary-1b-v2-sk-F32.gguf", "speech, Slovak (default)",
              "a9ea59f98d8ea3091a62b1e77f275169b2c0b3eeedf2fae4ed0f16d4efa8c084",
              "https://huggingface.co/danyk20/antik-canary-sk-gguf/resolve/main/canary-1b-v2-sk-F32.gguf"),
    # Alternative speech model, better tuned for English. Selected with ANTIK_SPEECH_MODEL.
    ModelFile("canary-1b-v2-F16.gguf", "speech, multilingual (English option)",
              "eadda53cd1652d65cd12ff7ac4b7dc64cba1ce9837aae0c86e4222e8db89e320",
              "https://huggingface.co/handy-computer/canary-1b-v2-gguf/resolve/main/canary-1b-v2-F16.gguf"),
    # Wake word "Antik", trained for this project. The .onnx file needs its .data file next to it.
    ModelFile("wakeword/antik_v2.onnx", "wake word 'Antik'",
              "d6ca949c506c2b24631a6aea44737c35a89215ae98964792688dab20b6a2d9fb", None),
    ModelFile("wakeword/antik_v2.onnx.data", "wake word weights (needed by antik_v2.onnx)",
              "e36c938821ec75a795f98ed0c16ada37ecd560fd047e191e50d02127a2199676", None),
    # Command model for the LLM fallback.
    ModelFile("gemma-4-E4B-it-UD-Q2_K_XL.gguf", "command model (Gemma)",
              "cc92186419be169e992a1df01978828a0d4cf3a5962379ff403c8d55f6faff78",
              "https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/main/gemma-4-E4B-it-UD-Q2_K_XL.gguf"),
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def is_installed(model: ModelFile, directory: Path = MODELS_DIR) -> bool:
    path = directory / model.name
    return path.exists() and model.sha256 is not None and sha256_file(path) == model.sha256


def install(model: ModelFile, directory: Path = MODELS_DIR) -> str:
    """Download one model, verify it, and move it into place. Returns a status string."""
    if is_installed(model, directory):
        return "present"
    if not model.url or not model.sha256:
        return "skipped: source or checksum not pinned"
    target = directory / model.name
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = directory / (model.name + ".part")
    with urllib.request.urlopen(model.url, timeout=60) as response, partial.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        next_report = 256 << 20
        print(f"{model.name}: downloading{f' {total / 1048576:.0f} MB' if total else ''} ...", flush=True)
        for block in iter(lambda: response.read(1 << 20), b""):
            handle.write(block)
            done += len(block)
            if done >= next_report:
                share = f" ({100 * done / total:.0f}%)" if total else ""
                print(f"{model.name}: {done / 1048576:.0f} MB{share}", flush=True)
                next_report += 256 << 20
    print(f"{model.name}: verifying checksum ...", flush=True)
    if sha256_file(partial) != model.sha256:
        partial.unlink()
        return "failed: checksum mismatch"
    partial.replace(target)
    return "installed"


PREFERRED_SPEECH_MODELS = ["canary-1b-v2-sk-F32.gguf", "canary-1b-v2-F16.gguf"]


def resolve_speech_model(directory: Path = MODELS_DIR) -> Path:
    """The Slovak model when it is installed, otherwise the English-tuned multilingual model.

    Raises FileNotFoundError when neither is present, so the caller can say which file to install.
    """
    for name in PREFERRED_SPEECH_MODELS:
        path = directory / name
        if path.exists():
            return path
    raise FileNotFoundError(f"no speech model in {directory}; expected one of {PREFERRED_SPEECH_MODELS}")


WAKEWORD_CANDIDATES = [Path("wakeword/antik_v2.onnx"), DATA_DIR / "wakeword/model/antik_v2.onnx"]


def resolve_wakeword_model(directory: Path = MODELS_DIR) -> Path:
    """The installed wake-word model. Falls back to the training folder used before this manifest existed."""
    for candidate in [directory / "wakeword/antik_v2.onnx", *WAKEWORD_CANDIDATES[1:]]:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("no wake-word model; expected wakeword/antik_v2.onnx in the models folder")


SETUP_SCRIPT = PROJECT_ROOT / "scripts" / "setup_voice.sh"
SETUP_MARK = DATA_DIR / "setup-voice.done"


def run_setup_once(script: Path = SETUP_SCRIPT, mark: Path = SETUP_MARK, log: Path = DATA_DIR / "setup-voice.log") -> str:
    """Run scripts/setup_voice.sh once: the Gemma environment and transcribe-cli. Output goes to a log file."""
    import subprocess

    if mark.exists():
        return "present"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as handle:
        result = subprocess.run(["/bin/bash", str(script)], stdout=handle, stderr=subprocess.STDOUT, check=False)
    return "done" if result.returncode == 0 else f"failed (exit {result.returncode}); see {log}"


def install_all_in_background(directory: Path = MODELS_DIR) -> threading.Thread:
    """Start the installer on a daemon thread so the app stays usable while models download and setup runs."""
    def run():
        for model in MANIFEST:
            try:
                install(model, directory)
            except OSError:
                pass  # retried on the next start
        try:
            run_setup_once()
        except OSError:
            pass  # retried on the next start

    thread = threading.Thread(target=run, name="model-installer", daemon=True)
    thread.start()
    return thread


# Downloaded by the install, so they are on disk before the first start. The English speech model is a large
# optional download, fetched only when you ask for it by name: python -m antik_voice.models canary-1b-v2-F16.gguf
# (the Gemma command model is included; the service would otherwise download it in the background at first start).
DEFAULT_DOWNLOADS = ["canary-1b-v2-sk-F32.gguf", "gemma-4-E4B-it-UD-Q2_K_XL.gguf"]


def main(names=None) -> int:
    """Download and verify the default models, or the ones named on the command line."""
    status = 0
    wanted = names or DEFAULT_DOWNLOADS
    for model in (m for m in MANIFEST if m.name in wanted):
        result = install(model)
        print(f"{model.name}: {result}", flush=True)
        if result.startswith("failed"):
            status = 1
    return status


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:] or None))
