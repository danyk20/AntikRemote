import tempfile
import unittest
from pathlib import Path

from antik_voice import models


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


if __name__ == "__main__":
    unittest.main()
