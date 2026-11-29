"""End-to-end check: recorded speech -> Canary transcript -> parser -> LLM fallback -> dialog decision.

Reads the transcripts that bench_stt.py wrote (lines "ref='...' hyp='...'"), so Canary is not re-run.
Run on the iMac with the llama-cpp venv:
  ~/llm-venv/bin/python tools/bench_dialog.py --logs /tmp/mine-sk.log /tmp/mine-en.log --model .antik-remote/models/gemma-4-E4B-it-UD-Q2_K_XL.gguf
"""

import argparse
import re
import time
from pathlib import Path

from antik_remote.voice.dialog import Dialog
from antik_remote.voice.llm_backend import LlamaCppBackend

# What the user actually said -> the intent that should result.
EXPECTED = {
    "Prepni na Jednotku": "play",
    "Prepni na Markízu": "play",
    "Zvýš hlasitosť": "change_volume",
    "Zníž hlasitosť": "change_volume",
    "Stlm zvuk": "set_muted",
    "Zapni celú obrazovku": "set_fullscreen",
    "Vypni o pätnásť minút": "set_timer",
    "Nastav hlasitosť na tridsať": "set_volume",
    "Čo beží teraz": "status",
    "Prepni na Joj": "play",
    "Switch to Jednotka": "play",
    "Volume up": "change_volume",
    "Mute": "set_muted",
    "Fullscreen on": "set_fullscreen",
    "Sleep in fifteen minutes": "set_timer",
    "What is playing": "status",
}

LINE = re.compile(r"ref='(.*?)'\s+hyp='(.*?)'")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--logs", type=Path, nargs="+", required=True)
    parser.add_argument("--model", type=Path, required=True)
    args = parser.parse_args()

    pairs = []
    for log in args.logs:
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.search(line)
            if match and match.group(1) in EXPECTED:
                pairs.append((match.group(1), match.group(2)))

    backend = LlamaCppBackend(args.model)
    correct = 0
    for said, heard in pairs:
        dialog = Dialog(backend)
        started = time.perf_counter()
        outcome = dialog.handle(heard)
        elapsed = time.perf_counter() - started
        name = outcome.intent.name if outcome.intent else None
        ok = name == EXPECTED[said]
        correct += ok
        print(f"{elapsed:5.1f} s  said={said!r:30} heard={heard!r:30} -> {outcome.kind:9} {name} "
              f"{'OK' if ok else 'WRONG'}  speech={outcome.speech!r}")

    print(f"\nrecorded commands: {correct}/{len(pairs)} resolved to the intended action (before confirmation)")


if __name__ == "__main__":
    main()
