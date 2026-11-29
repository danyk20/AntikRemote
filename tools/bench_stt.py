"""Benchmark transcribe-cli (Canary 1B v2) on recorded commands.

Manifest format (JSON list): [{"wav": "clips/01.wav", "text": "prepni na jednotku"}, ...]
Paths are relative to the manifest file. Prints per-clip latency and text, then a summary.

Usage: uv run --locked tools/bench_stt.py manifest.json --binary transcribe-cli --model .antik-remote/models/canary-1b-v2-F16.gguf --language sk
"""

import argparse
import json
import statistics
import time
import unicodedata
from pathlib import Path

from antik_remote.voice.stt import CanaryCli


def normalize(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    cleaned = "".join(char if char.isalnum() or char.isspace() else " " for char in stripped)
    return cleaned.split()


def word_errors(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for i, ref_word in enumerate(reference, 1):
        current = [i]
        for j, hyp_word in enumerate(hypothesis, 1):
            cost = 0 if ref_word == hyp_word else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--binary", default="transcribe-cli")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--language", default="sk")
    args = parser.parse_args()

    engine = CanaryCli(binary=args.binary, model=args.model)
    clips = json.loads(args.manifest.read_text())
    base = args.manifest.parent
    latencies, errors, reference_words, exact = [], 0, 0, 0

    for clip in clips:
        started = time.perf_counter()
        hypothesis = engine.transcribe(base / clip["wav"], language=args.language)
        latencies.append(time.perf_counter() - started)
        ref, hyp = normalize(clip["text"]), normalize(hypothesis)
        errors += word_errors(ref, hyp)
        reference_words += len(ref)
        exact += ref == hyp
        print(f"{latencies[-1]:6.2f} s  ref={clip['text']!r}  hyp={hypothesis!r}")

    print(f"\nclips={len(clips)} exact={exact}/{len(clips)} "
          f"WER={errors / max(reference_words, 1):.1%} "
          f"median={statistics.median(latencies):.2f} s max={max(latencies):.2f} s")


if __name__ == "__main__":
    main()
