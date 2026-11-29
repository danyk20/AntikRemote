import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from antik_remote.voice.stt import CanaryServer, TranscriptionError

# A stand-in for transcribe-server: prints READY, then one answer per request line.
FAKE_SERVER = textwrap.dedent(f"""\
    #!{sys.executable}
    import sys
    print("READY", flush=True)
    for line in sys.stdin:
        language, wav = line.rstrip("\\n").split("\\t", 1)
        if wav.endswith("bad.wav"):
            print("ERR WAV must be 16 kHz mono 16-bit PCM", flush=True)
        else:
            print(f"OK vypni  televizor {{language}}", flush=True)
""")


class FakeCli:
    def __init__(self):
        self.calls = []

    def transcribe(self, wav, language="sk"):
        self.calls.append(str(wav))
        return "from cli"


class CanaryServerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.server_path = Path(self.dir.name) / "fake-server"
        self.server_path.write_text(FAKE_SERVER, encoding="utf-8")
        self.server_path.chmod(self.server_path.stat().st_mode | stat.S_IXUSR)
        self.cli = FakeCli()
        self.server = CanaryServer(binary=self.server_path, model=Path("model.gguf"), fallback=self.cli)

    def tearDown(self):
        self.server.close()
        self.dir.cleanup()

    def test_answers_come_from_the_server_and_are_tidied(self):
        self.assertEqual(self.server.transcribe(Path("clip.wav"), "sk"), "vypni televizor sk")
        self.assertEqual(self.cli.calls, [])

    def test_the_same_process_serves_several_clips(self):
        self.server.transcribe(Path("a.wav"))
        first = self.server._proc
        self.server.transcribe(Path("b.wav"))
        self.assertIs(self.server._proc, first)

    def test_a_clip_the_server_cannot_read_goes_to_the_cli(self):
        self.assertEqual(self.server.transcribe(Path("bad.wav")), "from cli")
        self.assertEqual(self.cli.calls, ["bad.wav"])

    def test_the_server_starts_again_after_it_stops(self):
        self.server.transcribe(Path("a.wav"))
        self.server._proc.kill()
        self.server._proc.wait()
        self.assertEqual(self.server.transcribe(Path("b.wav")), "vypni televizor sk")

    def test_start_loads_the_model_before_the_first_clip(self):
        self.server.start()
        loaded = self.server._proc
        self.assertIsNotNone(loaded)
        self.assertEqual(self.server.transcribe(Path("a.wav")), "vypni televizor sk")
        self.assertIs(self.server._proc, loaded)

    def test_a_missing_server_falls_back_to_the_cli(self):
        broken = CanaryServer(binary=Path(self.dir.name) / "missing", model=Path("m.gguf"), fallback=self.cli)
        self.assertEqual(broken.transcribe(Path("c.wav")), "from cli")


if __name__ == "__main__":
    unittest.main()
