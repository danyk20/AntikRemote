"""Record your own voice for the speech benchmark, one prompt at a time.

Run this in a Terminal on the machine with the microphone, not over SSH, so macOS can ask for
microphone access. Press Enter, say the phrase after the prompt, and the clip is saved.

Usage: uv run --locked python tools/record_clips.py [--out DIR] [--seconds 4]
Writes WAV clips and two manifests (manifest_sk.json, manifest_en.json) for bench_stt.py.
"""

import argparse
import json
from pathlib import Path

from antik_remote.paths import DATA_DIR
from antik_remote.voice import audio

PROMPTS = [
    ("sk", "Prepni na Jednotku"),
    ("sk", "Prepni na Markízu"),
    ("sk", "Zvýš hlasitosť"),
    ("sk", "Zníž hlasitosť"),
    ("sk", "Stlm zvuk"),
    ("sk", "Zapni celú obrazovku"),
    ("sk", "Vypni o pätnásť minút"),
    ("sk", "Nastav hlasitosť na tridsať"),
    ("sk", "Čo beží teraz"),
    ("sk", "Prepni na Joj"),
    ("en", "Switch to Jednotka"),
    ("en", "Volume up"),
    ("en", "Mute"),
    ("en", "Fullscreen on"),
    ("en", "Sleep in fifteen minutes"),
    ("en", "What is playing"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DATA_DIR / "clips/mine")
    parser.add_argument("--seconds", type=float, default=4.0)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    manifests: dict[str, list[dict]] = {"sk": [], "en": []}

    for index, (language, text) in enumerate(PROMPTS, 1):
        input(f"[{index}/{len(PROMPTS)}] Press Enter, then say: \"{text}\" ")
        samples = audio.record(args.seconds)
        name = f"{index:02d}.wav"
        audio.write_wav(args.out / name, samples)
        manifests[language].append({"wav": name, "text": text})
        print(f"  saved {name}")

    for language, entries in manifests.items():
        path = args.out / f"manifest_{language}.json"
        path.write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    print(f"\nDone. Clips and manifests are in {args.out}")


if __name__ == "__main__":
    main()
