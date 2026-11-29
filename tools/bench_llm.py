"""Benchmark a local GGUF model as the voice-command fallback.

Runs each utterance through the same prompt and validator the daemon uses, then reports:
- valid: the output passed the schema (or was a valid "no command" answer)
- correct: the intent matched the expected intent, when one is expected
- false commands: dialogue that produced a command (must be zero)
- seconds per utterance

Usage (on the iMac, with llama-cpp-python installed):
  ~/llm-venv/bin/python tools/bench_llm.py --model .antik-remote/models/qwen2.5-1.5b-instruct-q4_k_m.gguf
"""

import argparse
import json
import statistics
import time
from pathlib import Path

from antik_remote.voice.intents import Intent
from antik_remote.voice.llm import build_prompt, validate

# (spoken text, expected intent name or None, expected args subset or None)
CASES = [
    ("Nastav hlasitosť na tridsať", "set_volume", {"volume": 30}),
    ("Vypni o pätnásť minút", "set_timer", {"minutes": 15.0}),
    ("Zruš časovač", "cancel_timer", None),
    ("Prepni na Markízu", "play", None),
    ("Zastav prehrávanie", "stop", None),
    ("Make it louder please", "change_volume", None),
    ("Turn the sound off", "set_muted", {"muted": True}),
    ("Put the TV in full screen", "set_fullscreen", {"enabled": True}),
    ("Sleep in fifteen minutes", "set_timer", {"minutes": 15.0}),
    ("Čo beží teraz", "status", None),
    # Dialogue and ambiguous speech: the correct answer is no command.
    ("Tak sa uvidíme zajtra", None, None),
    ("Ideme na obed do mesta", None, None),
    ("Čo myslíš o tom filme", None, None),
    ("I think we should go home now", None, None),
    ("Pozri sa na tú krásnu oblohu", None, None),
    ("Nestal plasitosť na tej ceď", None, None),
    ("Dobre, poďme spať", None, None),
    ("Stop talking about the weather", None, None),
]


def main() -> None:
    from llama_cpp import Llama

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    llm = Llama(model_path=str(args.model), n_ctx=1024, n_threads=args.threads, verbose=False)
    results = []
    for text, expected_name, expected_args in CASES:
        started = time.perf_counter()
        response = llm.create_chat_completion(
            messages=[{"role": "user", "content": build_prompt(text)}],
            max_tokens=80,
            temperature=0,
            response_format={"type": "json_object"},
        )
        elapsed = time.perf_counter() - started
        raw = response["choices"][0]["message"]["content"] or ""
        intent: Intent | None = validate(raw)
        if intent is None and expected_name is None and _is_no_command(raw):
            intent = Intent("none")

        valid = intent is not None
        if expected_name is None:
            correct = intent is None or intent.name == "none"
            false_command = intent is not None and intent.name != "none"
        else:
            correct = intent is not None and intent.name == expected_name and _args_match(intent, expected_args)
            false_command = False
        results.append((valid, correct, false_command, elapsed))
        print(f"{elapsed:5.1f} s  {text!r}\n        raw={raw.strip()!r}\n        intent={intent} ok={correct}")

    dialogue = [r for r, (_, name, _) in zip(results, CASES) if name is None]
    commands = [r for r, (_, name, _) in zip(results, CASES) if name is not None]
    print(
        f"\ncommands: correct {sum(r[1] for r in commands)}/{len(commands)}"
        f"  dialogue: false commands {sum(r[2] for r in dialogue)}/{len(dialogue)}"
        f"  median {statistics.median(r[3] for r in results):.1f} s"
        f"  max {max(r[3] for r in results):.1f} s"
    )


def _is_no_command(raw: str) -> bool:
    try:
        data = json.loads(raw)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("intent") == "unknown"


def _args_match(intent: Intent, expected: dict | None) -> bool:
    if expected is None:
        return True
    return all(intent.args.get(key) == value for key, value in expected.items())


if __name__ == "__main__":
    main()
