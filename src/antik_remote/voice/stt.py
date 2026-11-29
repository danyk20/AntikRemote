"""Speech-to-text with Canary 1B v2 through transcribe.cpp.

CanaryServer keeps the model loaded in transcribe-server. CanaryCli runs transcribe-cli, which loads the
whole model for every clip; it is the fallback for clips the server cannot read.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path


class TranscriptionError(RuntimeError):
    pass


@dataclass(frozen=True)
class CanaryCli:
    """Canary 1B v2 through the transcribe.cpp command-line tool. The model is multilingual and runs about a second per clip."""

    binary: str
    model: Path
    timeout: float = 60.0

    def transcribe(self, wav: Path, language: str = "sk") -> str:
        command = [self.binary, "-m", str(self.model), "-l", language, str(wav)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=self.timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise TranscriptionError(f"transcribe-cli timed out after {self.timeout} s") from error
        except OSError as error:
            raise TranscriptionError(f"cannot run {self.binary}: {error}") from error
        if result.returncode != 0:
            raise TranscriptionError(f"transcribe-cli exited {result.returncode}: {result.stderr.strip()}")
        lines = [line[len("text: "):] for line in result.stdout.splitlines() if line.startswith("text: ")]
        return " ".join(" ".join(lines).split())


class CanaryServer:
    """Canary kept loaded in transcribe-server: the model is read once, then each clip is one request line.

    A clip the server cannot read (for example, not 16 kHz) goes to the CLI fallback. If the server has
    stopped, it is started again on the next clip.
    """

    def __init__(self, binary: str | Path, model: Path, fallback: CanaryCli):
        self.binary = str(binary)
        self.model = model
        self.fallback = fallback
        self._proc: subprocess.Popen | None = None

    def _start(self) -> None:
        self._proc = subprocess.Popen([self.binary, str(self.model)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, bufsize=1)
        if self._proc.stdout.readline().strip() != "READY":
            self._stop()
            raise TranscriptionError("transcribe-server did not start")

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()
            proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()

    def transcribe(self, wav: Path, language: str = "sk") -> str:
        for _ in range(2):
            try:
                if self._proc is None or self._proc.poll() is not None:
                    self._start()
                self._proc.stdin.write(f"{language}\t{wav}\n")
                self._proc.stdin.flush()
                answer = self._proc.stdout.readline()
            except (OSError, TranscriptionError):
                self._stop()
                continue
            if not answer:  # the server exited mid-request
                self._stop()
                continue
            answer = answer.rstrip("\n")
            if answer.startswith("OK"):
                return " ".join(answer[2:].split())
            break  # ERR: this clip is not one the server reads; the CLI decides
        return self.fallback.transcribe(wav, language=language)

    def start(self) -> None:
        """Load the model now, so the first command does not wait for it. If that fails, clips go to the CLI."""
        if self._proc is None or self._proc.poll() is not None:
            try:
                self._start()
            except (OSError, TranscriptionError):
                self._stop()

    def close(self) -> None:
        self._stop()
