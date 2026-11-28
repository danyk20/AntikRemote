"""Model file download and SHA-256 verification.

EXPECTED_SHA256 must be pinned to the checksum of the published file before the model is used
in production. Until it is pinned, verify() refuses to pass.
"""

import hashlib
from pathlib import Path

import httpx

MODEL_NAME = "ggml-small.bin"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
EXPECTED_SHA256: str | None = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"  # ggml-small.bin, from the Hugging Face LFS record


class ModelError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path, expected: str | None = EXPECTED_SHA256) -> None:
    if expected is None:
        raise ModelError("No pinned SHA-256 for this model. Pin EXPECTED_SHA256 before use.")
    if not path.exists():
        raise ModelError(f"Model file missing: {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise ModelError(f"Model checksum mismatch for {path.name}: {actual}")


def download(destination: Path, url: str = MODEL_URL) -> Path:
    """Download the model to destination, then verify it. Removes the file if verification fails."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with partial.open("wb") as file:
            for chunk in response.iter_bytes(1 << 20):
                file.write(chunk)
    partial.replace(destination)
    try:
        verify(destination)
    except ModelError:
        destination.unlink(missing_ok=True)
        raise
    return destination
