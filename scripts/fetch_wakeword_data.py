"""Download the openWakeWord negative and validation feature sets used to train the wake word.

These are public data (about 3.2 GB in total), plus two small feature models. Run once, or let `prepare` run it for you. Resumable.
"""
import os
import time
import urllib.request
from pathlib import Path

FEATURES = Path(".antik-remote/wakeword/features")
MODELS_DIR = Path(".antik-remote/wakeword/models")
RELEASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
MODELS = ["melspectrogram.onnx", "embedding_model.onnx"]  # feature models the trainer needs
ROWS = 1_000_000
ROW_BYTES = 16 * 96 * 2
DATA_START = 128  # byte offset of the first row in the .npy file
CHUNK = 64 * 1024 * 1024
TOTAL = ROWS * ROW_BYTES
NEG_URL = "https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/openwakeword_features_ACAV100M_2000_hrs_16bit.npy"
VAL_URL = "https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/validation_set_features.npy"


def log(message):
    print(time.strftime("%H:%M:%S"), message, flush=True)


def fetch_range(url, start, end, timeout=40):
    request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def download_slice(url, out_path, start, length, label):
    """Fetch [start, start+length) from url into out_path, resuming from the existing partial file."""
    done = os.path.getsize(out_path) if os.path.exists(out_path) else 0
    with open(out_path, "ab") as out:
        while done < length:
            end = min(done + CHUNK, length) - 1
            for attempt in range(1, 30):
                try:
                    data = fetch_range(url, start + done, start + end)
                    if len(data) != end - done + 1:
                        raise IOError(f"short read {len(data)}")
                    out.write(data)
                    out.flush()
                    done = end + 1
                    log(f"{label}: {done / 1048576:.0f} / {length / 1048576:.0f} MiB")
                    break
                except Exception as error:  # stall, reset, or timeout: retry the same chunk
                    log(f"{label}: attempt {attempt} failed ({error}); retrying")
                    time.sleep(3)
            else:
                raise SystemExit(f"{label}: giving up")
    return out_path


def write_header(path, rows):
    header = f"{{'descr': '<f2', 'fortran_order': False, 'shape': ({rows}, 16, 96), }}"
    header = header.ljust(118 - 1) + "\n"  # total prefix 10 + 118 = 128 bytes
    with open(path, "wb") as out:
        out.write(b"\x93NUMPY\x01\x00")
        out.write(len(header).to_bytes(2, "little"))
        out.write(header.encode("latin1"))


def main():
    FEATURES.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for name in MODELS:
        target = MODELS_DIR / name
        if not target.exists():
            data = urllib.request.urlopen(RELEASE + name, timeout=60).read()
            target.write_bytes(data)
            log(f"models: {name} {len(data) / 1048576:.1f} MiB")

    val_target = FEATURES / "validation_set_features.npy"
    if not val_target.exists():
        size = int(urllib.request.urlopen(urllib.request.Request(VAL_URL, method="HEAD"), timeout=30).headers["Content-Length"])
        download_slice(VAL_URL, str(val_target) + ".part", 0, size, "validation")
        os.rename(str(val_target) + ".part", val_target)
        log("validation: complete")

    neg_target = FEATURES / "negative_features_partial.npy"
    if not neg_target.exists():
        download_slice(NEG_URL, str(neg_target) + ".body", DATA_START, TOTAL, "negatives")
        write_header(str(neg_target) + ".tmp", ROWS)
        with open(str(neg_target) + ".tmp", "ab") as out, open(str(neg_target) + ".body", "rb") as body:
            while block := body.read(64 * 1024 * 1024):
                out.write(block)
        os.remove(str(neg_target) + ".body")
        os.rename(str(neg_target) + ".tmp", neg_target)
        log("negatives: complete")
    log("ALL DONE")


if __name__ == "__main__":
    main()
