"""Trial run: listen on the microphone, detect 'Antik', transcribe the command, and show what it would do.

No action is executed. This checks the wake word, the recording window, and transcription together.
Run in Terminal on the iMac:
  ~/oww-venv/bin/python -m antik_voice.trial --model .antik-remote/wakeword/model/antik_v2.onnx --threshold 0.8
"""

import argparse
import queue
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from antik_voice import audio as audio_io
from antik_voice.dialog import Dialog
from antik_voice.intents import is_complete_command, parse
from catalog import load_channels
from antik_voice.listener import FRAME_SECONDS, Listener, ListenerConfig
from antik_voice.stt import FallbackSpeech, WhisperCli, WhisperServer
from antik_voice.grammar import build_grammar
from antik_voice.tv import TvAudio
from antik_voice.wakeword import OpenWakeWordDetector

RATE = 16000
FRAME = int(RATE * FRAME_SECONDS)  # 1280 samples, what openWakeWord expects


LOG_FILE = Path(".antik-remote/trial-commands/trial.log")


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.35)
    parser.add_argument("--whisper", default=str(Path.home() / "Documents/Projects/whisper.cpp/build-cpu/bin/whisper-cli"))
    parser.add_argument("--whisper-model", type=Path, default=Path(".antik-remote/models/ggml-small.bin"))
    parser.add_argument("--device", default=None)
    parser.add_argument("--no-mute", action="store_true", help="do not mute the TV while listening")
    parser.add_argument("--api", default="http://127.0.0.1:8787")
    parser.add_argument("--stt-server", default=None, help="URL of a running whisper-server, e.g. http://127.0.0.1:8080")
    args = parser.parse_args()

    if args.stt_server:
        grammar_stt = WhisperServer(args.stt_server, grammar=build_grammar())
        free_stt = WhisperServer(args.stt_server)  # same server, no grammar
        channels = load_channels()
        # A grammar result is used only if it is a complete command; otherwise the clip is transcribed again without the grammar.
        stt = FallbackSpeech(grammar_stt, free_stt, accept=lambda text: is_complete_command(text, channels))
        log(f"speech: whisper server {args.stt_server} with command grammar, free-text fallback")
    else:
        stt = WhisperCli(binary=args.whisper, model=args.whisper_model)
    dialog = Dialog(model=None)  # the LLM fallback is not connected in this trial

    folder = Path(".antik-remote/trial-commands")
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
        note = " (free-text fallback)" if getattr(stt, "last_used_fallback", False) else ""
        log(f"command audio {seconds:.1f} s, peak {peak}, saved {clip.name}; transcribed in {time.perf_counter() - started:.1f} s{note} -> {text!r}")
        return text

    def on_text(text):
        outcome = dialog.handle(text)
        log(f"parser={parse(text).name} -> {outcome.kind}")

    frames = queue.Queue()

    def callback(indata, frames_count, time_info, status):
        frames.put(indata[:, 0].copy())

    detector = LoggingDetector(args.model, threshold=args.threshold)
    tv = None if args.no_mute else TvAudio(args.api)

    def on_wake():
        if tv:
            tv.mute_for_command()

    def on_done():
        if tv:
            tv.restore()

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
