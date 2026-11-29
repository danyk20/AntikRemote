"""Record a wake-word benchmark session on the iMac: the microphone and the TV reference, side by side.

Run it in Terminal on the iMac while Brave plays a channel at normal volume, the Mac's sound output is the
Multi-Output Device that includes BlackHole (so the TV sound can be read back), and the voice service is STOPPED
(it uses the microphone too). Two kinds of session:

  uv run --locked python tools/record_wake_bench.py tv   --minutes 60            # nobody says Antik
  uv run --locked python tools/record_wake_bench.py wake --count 40 --every 15   # say Antik when prompted

Each session is saved to .antik-remote/wakeword/bench/<YYYYmmdd-HHMM>-<kind>/ as mic.wav (microphone),
ref.wav (TV reference, same length, sample-aligned as the live service sees it) and labels.json (prompt times).
Ctrl+C saves what was recorded so far. The bench folder is NOT pruned automatically: delete it by hand.
Score sessions with tools/bench_wakeword.py.
"""

import argparse
import json
import queue
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import sounddevice as sd

from antik_remote.paths import DATA_DIR
from antik_remote.voice import audio as audio_io
from antik_remote.voice.listener import FRAME_SECONDS
from antik_remote.voice.tv_reference import RATE, LoopbackReceiver, ReferenceBuffer

FRAME = int(RATE * FRAME_SECONDS)  # 1280 samples, same as the service
BENCH = DATA_DIR / "wakeword/bench"
WINDOW = [0.0, 4.0]  # a detection counts when it falls this many seconds after the prompt
PROMPT_LEAD = 3  # countdown before each prompt, seconds


def session_folder(kind: str) -> Path:
    return BENCH / f"{datetime.now():%Y%m%d-%H%M}-{kind}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="kind", required=True)
    tv = sub.add_parser("tv", help="record TV with nobody saying the word")
    tv.add_argument("--minutes", type=float, default=60)
    wake = sub.add_parser("wake", help="prompt for the word on a timer")
    wake.add_argument("--count", type=int, default=40)
    wake.add_argument("--every", type=float, default=15, help="seconds between prompts")
    parser.add_argument("--device", default=None, help="microphone device")
    parser.add_argument("--tv-device", default=None, help="loopback input with the TV sound (default: BlackHole)")
    args = parser.parse_args(argv)

    buffer = ReferenceBuffer(max_seconds=3.0)
    receiver = LoopbackReceiver(buffer, device=args.tv_device).start()
    if not receiver.running():
        print("WARNING: no BlackHole input: recording the microphone only (ref.wav will be silent)", flush=True)
    ref_power = 0.0
    frames = queue.Queue()
    mic_chunks, ref_chunks = [], []
    prompts = []
    folder = session_folder(args.kind)

    def callback(indata, frame_count, time_info, status):
        frames.put(indata[:, 0].copy())

    if args.kind == "tv":
        duration = args.minutes * 60
        prompt_times = []
    else:
        prompt_times = [args.every * (index + 1) for index in range(args.count)]
        duration = prompt_times[-1] + WINDOW[1] + 1
    print(f"recording {args.kind} session into {folder}", flush=True)

    written = 0
    started = time.monotonic()
    warned = False
    countdown_done = set()
    next_prompt = 0
    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME, device=args.device,
                            callback=callback):
            while written * FRAME_SECONDS < duration:
                try:
                    mic = frames.get(timeout=1)
                except queue.Empty:
                    continue
                elapsed = written * FRAME_SECONDS
                if not warned and receiver.running() and elapsed >= 5 and np.sqrt(ref_power / written) < 30:
                    print("WARNING: the TV reference is silent: is a channel playing with sound, and is the Mac's "
                          "sound output the Multi-Output Device with BlackHole?", flush=True)
                    warned = True
                if args.kind == "wake" and next_prompt < len(prompt_times):
                    due = prompt_times[next_prompt]
                    if due - PROMPT_LEAD <= elapsed and next_prompt not in countdown_done:
                        print("3..2..1", flush=True)
                        countdown_done.add(next_prompt)
                    if elapsed >= due:
                        prompts.append(round(elapsed, 2))
                        print(f'>>> Say "Antik" now ({next_prompt + 1}/{args.count})', flush=True)
                        next_prompt += 1
                ref = buffer.read(FRAME) if buffer.active() else np.zeros(FRAME, dtype=np.int16)
                mic_chunks.append(mic.astype(np.int16))
                ref_chunks.append(ref.astype(np.int16))
                ref_power += float(np.mean(ref.astype(np.float64) ** 2))
                written += 1
    except KeyboardInterrupt:
        print("stopped early, saving what was recorded", flush=True)
    finally:
        receiver.stop()
        save(folder, args.kind, mic_chunks, ref_chunks, prompts, receiver.packets, time.monotonic() - started)
    return 0


def save(folder: Path, kind: str, mic_chunks, ref_chunks, prompts, packets: int, seconds: float) -> None:
    if not mic_chunks:
        print("nothing recorded", file=sys.stderr)
        return
    folder.mkdir(parents=True, exist_ok=True)
    audio_io.write_wav(folder / "mic.wav", np.concatenate(mic_chunks))
    audio_io.write_wav(folder / "ref.wav", np.concatenate(ref_chunks))
    labels = {"kind": kind, "prompts": prompts if kind == "wake" else [], "window": WINDOW,
              "seconds": round(len(mic_chunks) * FRAME_SECONDS, 2), "reference_blocks": packets,
              "recorded_seconds": round(seconds, 1)}
    (folder / "labels.json").write_text(json.dumps(labels, indent=1), encoding="utf-8")
    print(f"saved {folder} ({labels['seconds']} s, {len(prompts)} prompts, {packets} TV blocks)", flush=True)


if __name__ == "__main__":
    sys.exit(main())
