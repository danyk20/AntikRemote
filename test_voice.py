import stat
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

import bench_stt
from antik_voice import audio, models
from antik_voice.stt import TranscriptionError, WhisperCli


def fake_binary(directory: Path, body: str) -> Path:
    path = directory / "fake-whisper-cli"
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class SttTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.wav = self.root / "clip.wav"
        audio.write_wav(self.wav, np.zeros(1600, dtype=np.int16))

    def tearDown(self):
        self.directory.cleanup()

    def test_returns_normalized_text_and_passes_language_flags(self):
        args_file = self.root / "args.txt"
        binary = fake_binary(self.root, f'echo "$@" > "{args_file}"\necho "   Prepni   na\n Jednotku  "')
        text = WhisperCli(binary=str(binary), model=Path("m.bin")).transcribe(self.wav, language="sk")
        self.assertEqual(text, "Prepni na Jednotku")
        args = args_file.read_text()
        self.assertIn("-l sk", args)
        self.assertIn("-nt", args)

    def test_nonzero_exit_raises(self):
        binary = fake_binary(self.root, "echo boom >&2\nexit 3")
        with self.assertRaises(TranscriptionError) as raised:
            WhisperCli(binary=str(binary), model=Path("m.bin")).transcribe(self.wav)
        self.assertIn("exited 3", str(raised.exception))

    def test_timeout_raises(self):
        binary = fake_binary(self.root, "sleep 5")
        with self.assertRaises(TranscriptionError):
            WhisperCli(binary=str(binary), model=Path("m.bin"), timeout=0.2).transcribe(self.wav)

    def test_missing_binary_raises(self):
        with self.assertRaises(TranscriptionError):
            WhisperCli(binary=str(self.root / "nope"), model=Path("m.bin")).transcribe(self.wav)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.file = Path(self.directory.name) / "model.bin"
        self.file.write_bytes(b"model bytes")

    def tearDown(self):
        self.directory.cleanup()

    def test_refuses_when_no_checksum_is_pinned(self):
        with self.assertRaises(models.ModelError):
            models.verify(self.file, expected=None)

    def test_accepts_matching_checksum(self):
        models.verify(self.file, expected=models.sha256_file(self.file))

    def test_rejects_mismatch(self):
        with self.assertRaises(models.ModelError):
            models.verify(self.file, expected="0" * 64)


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
