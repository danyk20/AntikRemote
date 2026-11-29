import tempfile
import unittest
from pathlib import Path

import numpy as np

from antik_remote.voice import wakeword_training as wt


def tone(seconds, peak):
    samples = np.zeros(int(seconds * wt.RATE), dtype=np.int16)
    samples[::50] = peak
    return samples


class CheckTests(unittest.TestCase):
    def test_good_take_has_no_problems(self):
        seconds, peak, problems = wt.check_samples(tone(1.0, 8000))
        self.assertEqual(problems, [])

    def test_quiet_short_and_clipped_takes_are_flagged(self):
        self.assertIn("too quiet", " ".join(wt.check_samples(tone(1.0, 100))[2]))
        self.assertIn("too short", " ".join(wt.check_samples(tone(0.2, 8000))[2]))
        self.assertIn("clipped", " ".join(wt.check_samples(tone(1.0, 32767))[2]))


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / "takes"

    def tearDown(self):
        self.tmp.cleanup()

    def record_fake(self, count, peak=8000):
        answers = iter(range(count))
        said = []
        wt.record_takes(count, folder=self.folder, record=lambda seconds: tone(1.0, peak),
                        ask=lambda prompt: next(answers), say=said.append)
        return said

    def test_records_numbered_takes_and_manifest(self):
        self.record_fake(3)
        names = sorted(p.name for p in self.folder.glob("*.wav"))
        self.assertEqual(names, ["0001.wav", "0002.wav", "0003.wav"])
        entries = wt.load_manifest(self.folder)
        self.assertEqual([e["kind"] for e in entries], ["pos", "pos", "pos"])

    def test_status_counts_valid_takes_and_minimum(self):
        self.record_fake(3)
        report = wt.status(self.folder)
        self.assertEqual(report["takes"], 3)
        self.assertEqual(report["valid"], 3)
        self.assertFalse(report["ready"])
        self.assertEqual(report["still_needed"], wt.MIN_TAKES - 3)

    def test_ready_only_at_seventy_valid_takes(self):
        self.record_fake(wt.MIN_TAKES)
        report = wt.status(self.folder)
        self.assertTrue(report["ready"])
        self.assertEqual(report["still_needed"], 0)

    def test_bad_take_is_reported_and_not_counted(self):
        self.record_fake(2, peak=8000)
        self.record_fake(1, peak=100)  # quiet take
        report = wt.status(self.folder)
        self.assertEqual(report["takes"], 3)
        self.assertEqual(report["valid"], 2)
        self.assertEqual(len(report["problem_takes"]), 1)

    def test_redo_replaces_the_same_number(self):
        self.record_fake(2)
        answers = iter([""])
        wt.record_takes(1, folder=self.folder, redo=1, record=lambda s: tone(1.0, 8000),
                        ask=lambda p: next(answers), say=lambda m: None)
        entries = wt.load_manifest(self.folder)
        self.assertEqual(len(entries), 2)
        self.assertEqual(sorted(e["file"] for e in entries), ["0001.wav", "0002.wav"])


class TvSessionTests(unittest.TestCase):
    def test_only_tv_sessions_with_audio_are_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Path(tmp)
            for name in ("20260101-2000-tv", "20260102-2100-tv", "20260103-1900-wake"):
                (bench / name).mkdir()
            (bench / "20260102-2100-tv" / "mic.wav").write_bytes(b"x")
            (bench / "20260101-2000-tv" / "mic.wav").write_bytes(b"x")
            self.assertEqual(wt.tv_session_names(bench), ["20260101-2000-tv", "20260102-2100-tv"])
            self.assertEqual(wt.tv_session_names(bench / "missing"), [])


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / "takes"

    def tearDown(self):
        self.tmp.cleanup()

    def test_presets_grow_with_takes_and_training(self):
        fast, normal, precise = wt.PRESETS["fast"], wt.PRESETS["normal"], wt.PRESETS["precise"]
        self.assertLess(fast.takes, normal.takes)
        self.assertLess(normal.takes, precise.takes)
        self.assertLess(fast.steps, normal.steps)
        self.assertLess(normal.steps, precise.steps)
        self.assertEqual(normal.takes, wt.MIN_TAKES)

    def test_every_third_take_is_noisy_and_recorded_in_manifest(self):
        said = []
        wt.record_takes(3, folder=self.folder, record=lambda s: tone(1.0, 8000),
                        ask=lambda p: "", say=said.append)
        envs = [e["env"] for e in wt.load_manifest(self.folder)]
        self.assertEqual(envs, ["quiet", "quiet", "noisy"])
        self.assertTrue(any("WITH NOISE" in line for line in said))

    def test_minimum_depends_on_preset(self):
        wt.record_takes(40, folder=self.folder, record=lambda s: tone(1.0, 8000),
                        ask=lambda p: "", say=lambda m: None)
        self.assertTrue(wt.status(self.folder, wt.PRESETS["fast"].takes)["ready"])
        self.assertFalse(wt.status(self.folder, wt.PRESETS["normal"].takes)["ready"])

    def test_guided_records_missing_takes_trains_and_installs(self):
        calls = []

        def fake_train(folder, steps, variants, minimum):
            calls.append((steps, variants, minimum))
            wt.MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
            return 0

        old_train, old_dir, old_out = wt.train, wt.INSTALLED_DIR, wt.MODEL_OUT
        wt.train = fake_train
        wt.INSTALLED_DIR = Path(self.tmp.name) / "installed"
        try:
            wt.MODEL_OUT = Path(self.tmp.name) / "antik_v2.onnx"
            wt.MODEL_OUT.write_bytes(b"model")
            code = wt.guided("fast", folder=self.folder, record=lambda s: tone(1.0, 8000),
                             ask=lambda p: "", say=lambda m: None)
        finally:
            wt.train, wt.INSTALLED_DIR, wt.MODEL_OUT = old_train, old_dir, old_out
        self.assertEqual(code, 0)
        self.assertEqual(calls, [(wt.PRESETS["fast"].steps, wt.PRESETS["fast"].variants, wt.PRESETS["fast"].takes)])
        self.assertEqual(len(wt.load_manifest(self.folder)), wt.PRESETS["fast"].takes)
        self.assertTrue((Path(self.tmp.name) / "installed" / "antik_v2.onnx").exists())


if __name__ == "__main__":
    unittest.main()
