import tempfile
import time
import unittest
from pathlib import Path

from antik_remote.voice import models


class ManifestTests(unittest.TestCase):
    def test_default_speech_model_is_slovak_and_english_option_is_listed(self):
        names = [m.name for m in models.MANIFEST]
        self.assertIn("canary-1b-v2-sk-F32.gguf", names)
        self.assertIn("canary-1b-v2-F16.gguf", names)
        self.assertIn("gemma-4-E4B-it-UD-Q2_K_XL.gguf", names)

    def test_install_skips_model_without_pinned_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = models.ModelFile("x.gguf", "test", sha256=None, url=None)
            self.assertEqual(models.install(model, Path(tmp)), "skipped: source or checksum not pinned")

    def test_present_model_with_matching_checksum_is_not_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.gguf"
            path.write_bytes(b"abc")
            model = models.ModelFile("x.gguf", "test", sha256=models.sha256_file(path), url="http://invalid")
            self.assertEqual(models.install(model, Path(tmp)), "present")


class SpeechModelChoiceTests(unittest.TestCase):
    def test_prefers_slovak_then_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "canary-1b-v2-F16.gguf").write_bytes(b"e")
            self.assertEqual(models.resolve_speech_model(directory).name, "canary-1b-v2-F16.gguf")
            (directory / "canary-1b-v2-sk-F32.gguf").write_bytes(b"s")
            self.assertEqual(models.resolve_speech_model(directory).name, "canary-1b-v2-sk-F32.gguf")

    def test_missing_everything_says_what_to_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                models.resolve_speech_model(Path(tmp))


class WakewordManifestTests(unittest.TestCase):
    def test_wakeword_files_are_in_manifest_with_their_data_file(self):
        names = [m.name for m in models.MANIFEST]
        self.assertIn("wakeword/antik_v2.onnx", names)
        self.assertIn("wakeword/antik_v2.onnx.data", names)

    def test_resolver_finds_installed_wakeword_in_subfolder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "wakeword"
            folder.mkdir()
            (folder / "antik_v2.onnx").write_bytes(b"w")
            self.assertEqual(models.resolve_wakeword_model(Path(tmp)), Path(tmp) / "wakeword/antik_v2.onnx")


class SetupOnceTests(unittest.TestCase):
    def test_skips_when_already_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / "done"
            mark.write_text("x")
            self.assertEqual(models.run_setup_once(script=Path("/nonexistent.sh"), mark=mark, log=Path(tmp) / "log"), "present")


class RetentionTests(unittest.TestCase):
    def test_deletes_only_recordings_older_than_a_day(self):
        import os

        from antik_remote.voice import retention

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            old, new, note = folder / "old.wav", folder / "new.wav", folder / "note.txt"
            for path in (old, new, note):
                path.write_bytes(b"x")
            now = time.time()
            os.utime(old, (now - 25 * 3600, now - 25 * 3600))
            os.utime(new, (now - 3600, now - 3600))
            os.utime(note, (now - 99 * 3600, now - 99 * 3600))
            self.assertEqual(retention.prune_old_recordings([folder], now=now), 1)
            self.assertFalse(old.exists())
            self.assertTrue(new.exists())
            self.assertTrue(note.exists())  # only .wav recordings are removed


class LogRotationTests(unittest.TestCase):
    def test_rotates_big_log_and_keeps_numbered_backups(self):
        from antik_remote.voice import logs

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "voice.log"
            log.write_bytes(b"x" * 100)
            self.assertFalse(logs.rotate_file(log, max_bytes=200, keep=2))  # small enough, left alone
            log.write_bytes(b"a" * 300)
            self.assertTrue(logs.rotate_file(log, max_bytes=200, keep=2))
            self.assertEqual(log.stat().st_size, 0)
            self.assertEqual(Path(f"{log}.1").read_bytes(), b"a" * 300)
            log.write_bytes(b"b" * 300)
            logs.rotate_file(log, max_bytes=200, keep=2)
            self.assertEqual(Path(f"{log}.1").read_bytes(), b"b" * 300)
            self.assertEqual(Path(f"{log}.2").read_bytes(), b"a" * 300)
            log.write_bytes(b"c" * 300)
            logs.rotate_file(log, max_bytes=200, keep=2)
            self.assertFalse(Path(f"{log}.3").exists())  # only `keep` backups


if __name__ == "__main__":
    unittest.main()
