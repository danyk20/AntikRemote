"""Voice service: listens for "Antik", transcribes the command, and runs it through the ANTIK API.

Run it with `uv run --locked python -m antik_voice` from the project folder. Use `--check` to verify the
models and tools without listening. Logs go to stderr and to `.antik-remote/voice.log`.
Audio clips are deleted after transcription unless `--keep-clips` is given. Kept clips are deleted after 24 hours.
"""

import argparse
import asyncio
import logging
import os
import queue
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from antik_remote.catalog import load_channels
from antik_remote.client import call, make_client
from antik_remote.config import API_URL, LLM_URL, transcribe_cli
from antik_remote.paths import DATA_DIR
from antik_remote.voice import audio as audio_io
from antik_remote.voice import logs
from antik_remote.voice.dialog import Dialog
from antik_remote.voice.executor import run as run_command
from antik_remote.voice.screen import Screen
from antik_remote.voice.intents import parse
from antik_remote.voice.listener import FRAME_SECONDS, Listener, ListenerConfig
from antik_remote.voice.llm_backend import RemoteBackend
from antik_remote.voice.models import resolve_speech_model, resolve_wakeword_model
from antik_remote.voice.retention import prune_old_recordings, start_periodic_prune
from antik_remote.voice.stt import CanaryCli
from antik_remote.voice.tv import SystemMute, TvAudio
from antik_remote.voice.wakeword import OpenWakeWordDetector

RATE = 16000
FRAME = int(RATE * FRAME_SECONDS)  # 1280 samples, what openWakeWord expects
DEFAULT_CANARY_CLI = transcribe_cli()
CLIPS = DATA_DIR / "clips"
LOG_FILE = DATA_DIR / "voice.log"

RETRY_SPEECH = "Nerozumiem, zopakuj to prosím."
FAILED_SPEECH = "Príkaz sa nepodarilo vykonať."
CHIME = Path("/System/Library/Sounds/Tink.aiff")  # wake word heard
OK_CHIME = Path("/System/Library/Sounds/Glass.aiff")  # command carried out
RETRY_CHIME = Path("/System/Library/Sounds/Sosumi.aiff")  # not understood or failed

log = logging.getLogger("antik_voice")


def speak(text, voice="Laura"):
    """Say the result with the macOS Slovak voice. Silently skipped if unavailable."""
    try:
        subprocess.run(["say", "-v", voice, text], timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def play_chime(sound=CHIME):
    if sound.exists():
        try:
            subprocess.run(["afplay", str(sound)], timeout=2, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


def preflight(wakeword: Path, speech: Path, canary_cli: str, api: str) -> list[str]:
    """Return the problems that stop the service from working. An empty list means ready."""
    problems = []
    if not wakeword.exists():
        problems.append(f"wake-word model missing: {wakeword}")
    if not speech.exists():
        problems.append(f"speech model missing: {speech}")
    if not (Path(canary_cli).exists() or shutil.which(canary_cli)):
        problems.append(f"transcribe-cli not found: {canary_cli} (run scripts/setup_voice.sh)")
    return problems


def api_reachable(api: str) -> bool:
    import httpx

    from antik_remote.client import token

    try:
        response = httpx.get(f"{api}/v1/status", headers={"Authorization": f"Bearer {token()}"}, timeout=3)
        return response.is_success
    except (httpx.HTTPError, RuntimeError):
        return False


class LoggingDetector(OpenWakeWordDetector):
    def reset(self):
        reset = getattr(self._model, "reset", None)
        if reset:
            reset()

    def detect(self, frame):
        fired = super().detect(frame)
        if fired:
            log.info("wake word score=%.2f", self.last_score)
        return fired


def build_parser():
    parser = argparse.ArgumentParser(prog="antik_voice", description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="verify models and tools, then exit")
    parser.add_argument("--model", type=Path, default=None, help="wake-word model (default: installed antik_v2.onnx)")
    parser.add_argument("--speech-model", type=Path, default=None,
                        help="speech model (default: ANTIK_SPEECH_MODEL, else Slovak, else English-tuned)")
    parser.add_argument("--canary-cli", default=str(DEFAULT_CANARY_CLI))
    parser.add_argument("--threshold", type=float, default=0.35)
    parser.add_argument("--device", default=None, help="microphone device")
    parser.add_argument("--api", default=API_URL)
    parser.add_argument("--llm-url", default=LLM_URL, help="Gemma command service")
    parser.add_argument("--no-llm", action="store_true", help="do not use the Gemma command model")
    parser.add_argument("--no-mute", action="store_true", help="do not mute the TV while listening")
    parser.add_argument("--no-speech", action="store_true", help="do not say results aloud")
    parser.add_argument("--no-chime", action="store_true", help="do not play sounds")
    parser.add_argument("--keep-clips", action="store_true", help="keep recorded command clips in .antik-remote/clips")
    parser.add_argument("--log-file", type=Path, default=LOG_FILE)
    return parser


def configure_logging(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handlers = [logging.StreamHandler(sys.stderr), logs.file_handler(path)]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)


def main(argv=None):
    args = build_parser().parse_args(argv)
    configure_logging(args.log_file)

    try:
        wakeword = args.model or resolve_wakeword_model()
        speech = args.speech_model or (Path(os.environ["ANTIK_SPEECH_MODEL"]) if os.environ.get("ANTIK_SPEECH_MODEL")
                                       else resolve_speech_model())
    except FileNotFoundError as error:
        log.error("%s", error)
        return 2
    problems = preflight(wakeword, speech, args.canary_cli, args.api)
    if problems:
        for problem in problems:
            log.error(problem)
        return 2
    if args.check:
        log.info("ready: wake word %s, speech %s", wakeword, speech)
        return 0
    if not api_reachable(args.api):
        log.warning("ANTIK API not reachable at %s; commands will fail until it is running", args.api)

    removed = prune_old_recordings()
    if removed:
        log.info("deleted %d recordings older than 24 hours", removed)
    start_periodic_prune()  # recordings older than 24 hours are deleted hourly while the service runs
    logs.start_periodic_rotation()  # logs over 5 MB are rotated hourly, keeping 5 backups

    stt = CanaryCli(binary=args.canary_cli, model=speech)
    dialog = Dialog(model=None if args.no_llm else RemoteBackend(args.llm_url))
    channels = load_channels()
    screen = Screen()

    async def send_api(method, path, body):
        async with make_client(args.api) as client:
            return await call(client, method, path, **({"json": body} if body is not None else {}))

    CLIPS.mkdir(parents=True, exist_ok=True)
    busy = {"transcribed": False}

    def transcribe(audio):
        busy["transcribed"] = True
        clip = CLIPS / f"cmd_{time.strftime('%H%M%S')}.wav"
        audio_io.write_wav(clip, audio.astype(np.int16))
        started = time.perf_counter()
        try:
            text = stt.transcribe(clip, language="sk")
        finally:
            if not args.keep_clips:
                clip.unlink(missing_ok=True)
        log.info("command %.1f s transcribed in %.1f s: %r", len(audio) / RATE, time.perf_counter() - started, text)
        return text

    feedback = {"value": None, "speech": None}

    def on_text(text):
        outcome = dialog.handle(text)
        feedback["value"] = "retry" if outcome.kind == "unknown" else ("ask" if outcome.kind == "ask" else None)
        feedback["speech"] = {"unknown": RETRY_SPEECH, "ask": outcome.speech}.get(outcome.kind)
        if outcome.kind == "execute" and outcome.intent is not None:
            try:
                result = asyncio.run(run_command(outcome.intent, send_api, channels, screen))
                log.info("executed %s %s -> %s", outcome.intent.name, outcome.intent.args, result)
                feedback["value"], feedback["speech"] = "ok", result
            except Exception as error:  # a failed command must not stop the listener
                log.error("command failed %s %s: %s", outcome.intent.name, outcome.intent.args, error)
                feedback["value"], feedback["speech"] = "retry", FAILED_SPEECH
        else:
            log.info("parser=%s -> %s", parse(text).name, outcome.kind)

    frames = queue.Queue()

    def callback(indata, frames_count, time_info, status):
        frames.put(indata[:, 0].copy())

    detector = LoggingDetector(wakeword, threshold=args.threshold)
    tv = None if args.no_mute else SystemMute()  # the whole system while a command is heard
    player = None if args.no_mute else TvAudio(args.api)  # only the web TV, while a question is asked
    awaiting = {"answer": False}

    def drain():
        dropped = 0
        while True:
            try:
                frames.get_nowait()
                dropped += 1
            except queue.Empty:
                return dropped

    def on_wake():
        if not args.no_chime:
            play_chime()
        if tv:
            tv.mute_for_command()
        drain()  # recording starts after the chime and mute, so drop what the mic heard meanwhile

    def on_done():
        if feedback["value"] == "ask" and not awaiting["answer"]:
            # A question: mute only the web TV, keep the speakers on, say the question, then listen for yes or no.
            if player:
                player.mute_for_command()
            if tv:
                tv.unmute_for_speech()
            if not args.no_speech and feedback["speech"]:
                speak(feedback["speech"])
            listener.listen_now()
            awaiting["answer"] = True
            feedback["value"], feedback["speech"] = None, None
            return
        if awaiting["answer"] and feedback["value"] is None:
            dialog.pending = None  # no yes or no was heard: drop the question
        if tv:
            tv.restore()
        if awaiting["answer"]:
            awaiting["answer"] = False
            if player:
                player.restore()  # the TV goes back to its previous sound state
        if not args.no_chime and feedback["value"] in ("ok", "retry"):
            play_chime(OK_CHIME if feedback["value"] == "ok" else RETRY_CHIME)
        if not args.no_speech and feedback["value"] in ("ok", "retry") and feedback["speech"]:
            speak(feedback["speech"])
        feedback["value"], feedback["speech"] = None, None

    listener = Listener(detector=detector, transcribe=transcribe, on_text=on_text, config=ListenerConfig(),
                        on_wake=on_wake, on_done=on_done)

    log.info("listening (threshold %.2f); say 'Antik' then a command. Ctrl+C to stop.", args.threshold)
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                        device=args.device, callback=callback):
        try:
            while True:
                listener.feed(frames.get())
                if busy["transcribed"]:
                    # Audio recorded during transcription is stale: drop it so it cannot trigger a false wake.
                    busy["transcribed"] = False
                    dropped = drain()
                    detector.reset()
                    log.debug("dropped %d frames recorded during transcription", dropped)
        except KeyboardInterrupt:
            log.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
