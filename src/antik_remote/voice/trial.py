"""Trial run: listen on the microphone, detect 'Antik', transcribe the command, and show what it would do.

No action is executed. This checks the wake word, the recording window, and transcription together.
Run in Terminal on the iMac:
  ~/oww-venv/bin/python -m antik_voice.trial --model .antik-remote/wakeword/model/antik_v2.onnx --threshold 0.8
"""

import argparse
import asyncio
import os
import queue
import subprocess
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from antik_remote.catalog import load_channels
from antik_remote.client import call, make_client
from antik_remote.paths import DATA_DIR
from antik_remote.voice import audio as audio_io
from antik_remote.voice.dialog import Dialog
from antik_remote.voice.executor import run as run_command
from antik_remote.voice.intents import parse
from antik_remote.voice.listener import FRAME_SECONDS, Listener, ListenerConfig
from antik_remote.voice.llm_backend import RemoteBackend
from antik_remote.voice.models import resolve_speech_model, resolve_wakeword_model
from antik_remote.voice.stt import CanaryCli
from antik_remote.voice.tv import SystemMute
from antik_remote.voice.wakeword import OpenWakeWordDetector

RATE = 16000
FRAME = int(RATE * FRAME_SECONDS)  # 1280 samples, what openWakeWord expects


LOG_FILE = DATA_DIR / "trial-commands/trial.log"


def log(message):
    line = f"{time.strftime('%H:%M:%S')}  {message}"
    print(line, flush=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n")


class LoggingDetector(OpenWakeWordDetector):
    def reset(self):
        reset = getattr(self._model, "reset", None)
        if reset:
            reset()

    def detect(self, frame):
        fired = super().detect(frame)
        if fired:
            log(f"WAKE score={self.last_score:.2f}")
        return fired


MUTE_SETTLE_SECONDS = 0.0
CHIME = Path("/System/Library/Sounds/Tink.aiff")
RETRY_SPEECH = "Nerozumiem, zopakuj to prosím."
FAILED_SPEECH = "Príkaz sa nepodarilo vykonať."
OK_CHIME = Path("/System/Library/Sounds/Glass.aiff")  # command was heard and carried out
RETRY_CHIME = Path("/System/Library/Sounds/Sosumi.aiff")  # strong, different sound: not understood or failed, say it again


def speak(text, voice="Laura"):
    """Say the result aloud with the macOS Slovak voice. Silently skipped if the voice is unavailable."""
    try:
        subprocess.run(["say", "-v", voice, text], timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def play_chime(sound=CHIME):
    """Short sound. Silently skipped if the file is unavailable."""
    if sound.exists():
        try:
            subprocess.run(["afplay", str(sound)], timeout=2, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, default=None, help="wake-word model; default: the installed antik_v2.onnx")
    parser.add_argument("--threshold", type=float, default=0.35)
    parser.add_argument("--device", default=None)
    parser.add_argument("--no-mute", action="store_true", help="do not mute the TV while listening")
    parser.add_argument("--api", default="http://127.0.0.1:8787")
    parser.add_argument("--llm-url", default="http://127.0.0.1:8790", help="URL of the Gemma command service (llm_server.py)")
    parser.add_argument("--no-speech", action="store_true", help="do not say the executed command aloud")
    parser.add_argument("--no-chime", action="store_true", help="do not play a sound when Antik is heard")
    parser.add_argument("--no-llm", action="store_true", help="do not use the Gemma command model")
    parser.add_argument("--canary-cli", default=str(Path.home() / "Documents/Projects/transcribe.cpp/build/bin/transcribe-cli"))
    parser.add_argument("--canary-model", type=Path, default=None,
                        help="speech model; default: ANTIK_SPEECH_MODEL, else the Slovak model, else the English-tuned one")
    args = parser.parse_args()

    if args.model is None:
        args.model = resolve_wakeword_model()
    if args.canary_model is None:
        env = os.environ.get("ANTIK_SPEECH_MODEL")
        args.canary_model = Path(env) if env else resolve_speech_model()
    stt = CanaryCli(binary=args.canary_cli, model=args.canary_model)
    log(f"speech: Canary 1B v2 (F16) via {args.canary_cli}")
    dialog = Dialog(model=None if args.no_llm else RemoteBackend(args.llm_url))
    channels = load_channels()

    async def send_api(method, path, body):
        async with make_client(args.api) as client:
            return await call(client, method, path, **({"json": body} if body is not None else {}))

    folder = DATA_DIR / "trial-commands"
    folder.mkdir(parents=True, exist_ok=True)
    busy = {"transcribed": False}

    def transcribe(audio):
        busy["transcribed"] = True
        clip = folder / f"cmd_{time.strftime('%H%M%S')}.wav"
        audio_io.write_wav(clip, audio.astype(np.int16))
        seconds = len(audio) / RATE
        peak = int(np.abs(audio).max()) if len(audio) else 0
        started = time.perf_counter()
        text = stt.transcribe(clip, language="sk")
        log(f"command audio {seconds:.1f} s, peak {peak}, saved {clip.name}; transcribed in {time.perf_counter() - started:.1f} s -> {text!r}")
        return text

    feedback = {"value": None}  # "ok", "retry" or None (no sound)

    def on_text(text):
        outcome = dialog.handle(text)
        feedback["value"] = "retry" if outcome.kind == "unknown" else ("ask" if outcome.kind == "ask" else None)
        feedback["speech"] = {"unknown": RETRY_SPEECH, "ask": outcome.speech}.get(outcome.kind)
        if outcome.kind == "execute" and outcome.intent is not None:
            try:
                result = asyncio.run(run_command(outcome.intent, send_api, channels))
                log(f"executed {outcome.intent.name} {outcome.intent.args} -> {result}")
                feedback["value"] = "ok"
                feedback["speech"] = result
            except Exception as error:  # a failed command must not stop the listener
                log(f"command failed {outcome.intent.name} {outcome.intent.args}: {error}")
                feedback["value"] = "retry"
                feedback["speech"] = FAILED_SPEECH
        else:
            question = f" (asks: {outcome.speech})" if outcome.kind == "ask" else ""
            log(f"parser={parse(text).name} -> {outcome.kind}{question}")

    frames = queue.Queue()

    def callback(indata, frames_count, time_info, status):
        frames.put(indata[:, 0].copy())

    detector = LoggingDetector(args.model, threshold=args.threshold)
    tv = None if args.no_mute else SystemMute()

    def on_wake():
        if not args.no_chime:
            play_chime()  # the chime is heard first
        if tv:
            tv.mute_for_command()  # then the speakers go silent
            time.sleep(MUTE_SETTLE_SECONDS)  # let the last split second of player audio finish
        # Recording starts only now: drop everything the mic heard during the chime and the settle time.
        while True:
            try:
                frames.get_nowait()
            except queue.Empty:
                break

    def on_done():
        asked = feedback["value"] == "ask"
        if tv:
            tv.restore()  # speakers come back first, so the sound below is audible
        if not args.no_chime and feedback["value"] in ("ok", "retry"):
            play_chime(OK_CHIME if feedback["value"] == "ok" else RETRY_CHIME)
        if not args.no_speech and feedback["value"] in ("ok", "retry", "ask") and feedback.get("speech"):
            speak(feedback["speech"])  # said after the speakers are back on, so it is audible
        if asked and tv:
            tv.mute_hold()  # keep the speakers muted so the yes or no answer is heard clearly
        feedback["value"] = None
        feedback.pop("speech", None)

    listener = Listener(detector=detector, transcribe=transcribe, on_text=on_text, config=ListenerConfig(),
                        on_wake=on_wake, on_done=on_done)

    print(f"listening (threshold {args.threshold}). Say 'Antik' then a command. Ctrl+C to stop.", flush=True)
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                        device=args.device, callback=callback):
        try:
            while True:
                listener.feed(frames.get())
                if busy["transcribed"]:
                    # Audio recorded during transcription is stale: drop it, so it cannot trigger false wake words.
                    busy["transcribed"] = False
                    dropped = 0
                    while True:
                        try:
                            frames.get_nowait()
                            dropped += 1
                        except queue.Empty:
                            break
                    detector.reset()
                    log(f"dropped {dropped} frames recorded during transcription")
        except KeyboardInterrupt:
            print("stopped", flush=True)


if __name__ == "__main__":
    main()
