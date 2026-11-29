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
from antik_remote.config import API_URL, LLM_URL, transcribe_cli, transcribe_server
from antik_remote.paths import DATA_DIR
from antik_remote.voice import audio as audio_io
from antik_remote.voice import logs
from antik_remote.voice.aec import make_canceller
from antik_remote.voice.dialog import Dialog
from antik_remote.voice.executor import run as run_command
from antik_remote.voice.frontend import Frontend, FrontendConfig
from antik_remote.voice.intents import parse
from antik_remote.voice.listener import FRAME_SECONDS, Detector, Listener, ListenerConfig
from antik_remote.voice.llm_backend import RemoteBackend
from antik_remote.voice.models import resolve_speech_model, resolve_wakeword_model
from antik_remote.voice.retention import prune_old_recordings, start_periodic_prune
from antik_remote.voice.screen import Screen
from antik_remote.voice.stt import CanaryCli, CanaryServer
from antik_remote.voice.tv import SystemMute, TvAudio
from antik_remote.voice.tv_guard import TvGuard
from antik_remote.voice.tv_reference import LoopbackReceiver, ReferenceBuffer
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
    status = None  # optional callable returning extra text for the log line (the TV guard and echo cancellation)

    def reset(self):
        reset = getattr(self._model, "reset", None)
        if reset:
            reset()

    def detect(self, frame):
        fired = super().detect(frame)
        if fired:
            log.info("wake word score=%.2f%s", self.last_score, self.status() if self.status else "")
        return fired


class GuardedDetector(Detector):
    """The wake-word detector, but a trigger the TV itself caused (see tv_guard.py) does not count."""

    def __init__(self, inner, frontend, guard):
        self.inner = inner
        self.frontend = frontend
        self.guard = guard

    def detect(self, frame):
        if not self.inner.detect(frame):
            return False
        if self.frontend.reject_wake():
            log.info("wake rejected: TV said it (mic score=%.2f, tv score=%.2f)", self.inner.last_score,
                     self.guard.peak())
            return False
        return True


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
    parser.add_argument("--no-tv-reference", action="store_true",
                        help="do not read the TV sound from BlackHole (no echo cancellation, no TV guard)")
    parser.add_argument("--no-aec", action="store_true", help="do not remove the TV sound from the microphone")
    parser.add_argument("--no-tv-guard", action="store_true", help="do not ignore wake words that the TV said")
    parser.add_argument("--tv-guard-threshold", type=float, default=0.3, help="score that counts as the TV saying it")
    parser.add_argument("--tv-device", default=None, help="loopback input with the TV sound (default: BlackHole)")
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

    cli = CanaryCli(binary=args.canary_cli, model=speech)
    if transcribe_server().exists():
        stt = CanaryServer(binary=transcribe_server(), model=speech, fallback=cli)  # the model stays loaded
        stt.start()  # load it now, so the first command does not wait for it
        log.info("speech model kept loaded by %s", transcribe_server())
    else:
        stt = cli  # no transcribe-server built yet: every clip loads the model again
        log.info("transcribe-server not found (run scripts/build_transcribe_server.sh): using transcribe-cli")
    dialog = Dialog(model=None if args.no_llm else RemoteBackend(args.llm_url))
    channels = load_channels()
    screen = Screen()

    async def send_api(method, path, body):
        if method == "PATCH" and path == "/v1/audio" and player:
            player.forget()  # the command sets the TV sound itself: do not restore the state saved before it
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

    # TV reference: what the speakers play, read back from BlackHole. Without it the front end passes the mic through.
    reference, receiver = None, None
    if not args.no_tv_reference:
        receiver = LoopbackReceiver(ReferenceBuffer(), device=args.tv_device).start()
        reference = receiver.buffer if receiver.running() else None
        if reference is None:
            receiver = None
    canceller = make_canceller(reference is not None and not args.no_aec)
    guard = TvGuard(OpenWakeWordDetector(wakeword, threshold=args.tv_guard_threshold),
                    threshold=args.tv_guard_threshold) if reference and not args.no_tv_guard else None
    frontend = Frontend(FrontendConfig(aec=canceller is not None, guard=guard is not None,
                                       guard_threshold=args.tv_guard_threshold), canceller, guard)
    if reference:
        log.info("TV reference from %s; echo cancellation %s; TV guard %s", receiver.name,
                 "on" if canceller else "off", "on" if guard else "off")

    detector = LoggingDetector(wakeword, threshold=args.threshold)
    detector.status = lambda: (f" tv={guard.peak():.2f}" if guard else "") + (
        f" aec={'on' if canceller else 'off'} delay={frontend.delay_ms or 0:.0f}ms"
        f" erle={frontend.erle_db or 0:.1f}dB" if reference else "")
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
        if tv and not tv.mute_for_command() and player:
            player.mute_for_command()  # no system mute (Multi-Output Device): mute the web TV instead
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
        awaiting["answer"] = False
        if player:
            player.restore()  # the web TV goes back to its previous sound state (no-op if it was not muted here)
        if not args.no_chime and feedback["value"] in ("ok", "retry"):
            play_chime(OK_CHIME if feedback["value"] == "ok" else RETRY_CHIME)
        if not args.no_speech and feedback["value"] in ("ok", "retry") and feedback["speech"]:
            speak(feedback["speech"])
        feedback["value"], feedback["speech"] = None, None

    listener = Listener(detector=GuardedDetector(detector, frontend, guard) if guard else detector,
                        transcribe=transcribe, on_text=on_text, config=ListenerConfig(),
                        on_wake=on_wake, on_done=on_done)

    log.info("listening (threshold %.2f); say 'Antik' then a command. Ctrl+C to stop.", args.threshold)
    next_status = time.monotonic() + 5  # first status line soon after start, then once a minute
    ref_power, ref_frames = 0.0, 0  # loudness of the TV reference since the last status line
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                        device=args.device, callback=callback):
        try:
            while True:
                mic = frames.get()
                ref = None
                if reference is not None:
                    if reference.active():
                        ref = reference.read(FRAME)
                    else:
                        reference.read(reference.buffered())  # stale TV audio would be out of step: drop it
                if ref is not None:
                    ref_power += float(np.mean(ref.astype(np.float64) ** 2))
                    ref_frames += 1
                listener.feed(frontend.process(mic, ref))
                if reference is not None and frontend.pending_shift is not None:
                    reference.shift(frontend.pending_shift)  # line the TV reference up with the microphone
                    frontend.pending_shift = None
                if busy["transcribed"]:
                    # Audio recorded during transcription is stale: drop it so it cannot trigger a false wake.
                    busy["transcribed"] = False
                    dropped = drain()
                    detector.reset()
                    if reference is not None:
                        reference.read(reference.buffered())  # keep the TV reference in step with the microphone
                    log.debug("dropped %d frames recorded during transcription", dropped)
                if receiver is not None and time.monotonic() >= next_status:
                    next_status = time.monotonic() + 60
                    level = float(np.sqrt(ref_power / ref_frames)) if ref_frames else 0.0
                    ref_power, ref_frames = 0.0, 0
                    if not reference.active():
                        log.info("TV reference: no audio from %s", receiver.name)
                    elif level < 30:
                        log.info("TV reference silent (level %.0f): if the TV is playing, set the Mac's sound output "
                                 "to the Multi-Output Device that includes BlackHole", level)
                    else:
                        log.info("TV reference level %.0f, buffered %d ms, delay %.0f ms, ERLE %.1f dB", level,
                                 reference.buffered() * 1000 // RATE, frontend.delay_ms or 0, frontend.erle_db or 0)
        except KeyboardInterrupt:
            log.info("stopped")
        finally:
            if receiver is not None:
                receiver.stop()
            if isinstance(stt, CanaryServer):
                stt.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
