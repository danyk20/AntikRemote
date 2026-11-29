"""Speech-to-text through the transcribe.cpp command-line tool (transcribe-cli) running Canary 1B v2."""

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
