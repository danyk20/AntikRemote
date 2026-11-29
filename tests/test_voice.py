import stat
import tempfile
import unittest
import wave
from pathlib import Path

import bench_stt
import numpy as np

from antik_remote.voice import audio
from antik_remote.voice.stt import CanaryCli, TranscriptionError


def fake_binary(directory: Path, body: str) -> Path:
    path = directory / "fake-transcribe-cli"
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class CanaryCliTests(unittest.TestCase):
    def test_reads_text_lines_from_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp), 'echo "run: ok"\necho "text: Prepni   na jednotku."\necho "realtime: 3x"')
            stt = CanaryCli(binary=str(binary), model=Path("model.gguf"))
            self.assertEqual(stt.transcribe(Path("clip.wav")), "Prepni na jednotku.")

    def test_nonzero_exit_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_binary(Path(tmp), "echo broken >&2\nexit 3")
            stt = CanaryCli(binary=str(binary), model=Path("model.gguf"))
            with self.assertRaises(TranscriptionError):
                stt.transcribe(Path("clip.wav"))


class AudioTests(unittest.TestCase):
    def test_wav_roundtrip_keeps_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.wav"
            samples = np.arange(800, dtype=np.int16)
            audio.write_wav(path, samples)
            with wave.open(str(path)) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))
                self.assertEqual(np.frombuffer(wav.readframes(800), dtype=np.int16).tolist(), samples.tolist())

    def test_rejects_non_int16(self):
        with self.assertRaises(ValueError):
            audio.write_wav(Path("unused.wav"), np.zeros(4, dtype=np.float32))


class BenchmarkTests(unittest.TestCase):
    def test_normalize_strips_accents_case_and_punctuation(self):
        self.assertEqual(bench_stt.normalize("Markíza, Jednotka!"), ["markiza", "jednotka"])

    def test_word_errors_counts_substitutions_and_deletions(self):
        self.assertEqual(bench_stt.word_errors(["a", "b", "c"], ["a", "x"]), 2)


if __name__ == "__main__":
    unittest.main()
