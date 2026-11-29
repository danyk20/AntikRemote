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

MODELS_DIR = Path(".antik-remote/models")


@dataclass(frozen=True)
class ModelFile:
    name: str
    purpose: str
    sha256: str | None  # None until the checksum is pinned from a verified download
    url: str | None     # None until the source is confirmed


MANIFEST = [
    # Default speech model: Canary 1B v2 tuned for Slovak.
    ModelFile("canary-1b-v2-sk-F32.gguf", "speech, Slovak (default)",
              "a9ea59f98d8ea3091a62b1e77f275169b2c0b3eeedf2fae4ed0f16d4efa8c084", None),
    # Alternative speech model, better tuned for English. Selected with ANTIK_SPEECH_MODEL.
    ModelFile("canary-1b-v2-F16.gguf", "speech, multilingual (English option)",
              "eadda53cd1652d65cd12ff7ac4b7dc64cba1ce9837aae0c86e4222e8db89e320",
              "https://huggingface.co/handy-computer/canary-1b-v2-gguf/resolve/main/canary-1b-v2-F16.gguf"),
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
    directory.mkdir(parents=True, exist_ok=True)
    partial = directory / (model.name + ".part")
    with urllib.request.urlopen(model.url, timeout=60) as response, partial.open("wb") as handle:
        for block in iter(lambda: response.read(1 << 20), b""):
            handle.write(block)
    if sha256_file(partial) != model.sha256:
        partial.unlink()
        return "failed: checksum mismatch"
    partial.replace(directory / model.name)
    return "installed"


def install_all_in_background(directory: Path = MODELS_DIR) -> threading.Thread:
    """Start the installer on a daemon thread so the app stays usable while models download."""
    def run():
        for model in MANIFEST:
            try:
                install(model, directory)
            except OSError:
                pass  # retried on the next start

    thread = threading.Thread(target=run, name="model-installer", daemon=True)
    thread.start()
    return thread
