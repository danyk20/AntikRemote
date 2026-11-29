"""Speech-to-text through the whisper.cpp command-line tool (whisper-cli), CPU only."""

import subprocess
from dataclasses import dataclass
from pathlib import Path


class TranscriptionError(RuntimeError):
    pass


@dataclass(frozen=True)
class WhisperCli:
    binary: str
    model: Path
    timeout: float = 30.0

    def transcribe(self, wav: Path, language: str = "sk") -> str:
        command = [
            self.binary,
            "-m", str(self.model),
            "-f", str(wav),
            "-l", language,
            "-nt",  # no timestamps
            "-np",  # no progress or system messages
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=self.timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise TranscriptionError(f"whisper-cli timed out after {self.timeout} s") from error
        except OSError as error:
            raise TranscriptionError(f"cannot run {self.binary}: {error}") from error
        if result.returncode != 0:
            raise TranscriptionError(f"whisper-cli exited {result.returncode}: {result.stderr.strip()}")
        return " ".join(result.stdout.split())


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


class FallbackSpeech:
    """Transcribe with the grammar first. If the text is not accepted, retry the same clip without the grammar.

    The grammar only allows the commands in grammar.py, so a command outside it comes back empty or
    as a fragment. The free transcript can still hold it, and `accept` decides whether to use it.
    """

    def __init__(self, primary, fallback, accept):
        self.primary = primary
        self.fallback = fallback
        self.accept = accept
        self.last_used_fallback = False

    def transcribe(self, wav: Path, language: str = "sk") -> str:
        self.last_used_fallback = False
        text = self.primary.transcribe(wav, language=language)
        if self.accept(text):
            return text
        free_text = self.fallback.transcribe(wav, language=language)
        if self.accept(free_text):
            self.last_used_fallback = True
            return free_text
        return text


class WhisperServer:
    """Client for whisper.cpp's server, which keeps the model loaded. Sends the command grammar with each request."""

    def __init__(self, url: str, grammar: str | None = None, timeout: float = 120.0):
        self.url = url.rstrip("/") + "/inference"
        self.grammar = grammar
        self.timeout = timeout

    def transcribe(self, wav: Path, language: str = "sk") -> str:
        import uuid
        import urllib.request

        boundary = uuid.uuid4().hex
        fields = {"response_format": "json", "language": language}
        if self.grammar:
            fields.update({"grammar": self.grammar, "grammar_rule": "root"})
        body = b""
        for key, value in fields.items():
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8")
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="command.wav"\r\n'
                 f"Content-Type: audio/wav\r\n\r\n").encode() + Path(wav).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        request = urllib.request.Request(self.url, data=body,
                                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                import json
                return " ".join(json.loads(response.read())["text"].split())
        except OSError as error:
            raise TranscriptionError(f"whisper server failed: {error}") from error
