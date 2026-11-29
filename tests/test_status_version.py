import tempfile
import unittest
from pathlib import Path

import antik_remote
from antik_remote.api import PlaybackStatus, create_app


class StatusVersionTests(unittest.TestCase):
    def test_status_model_reports_package_version(self):
        status = PlaybackStatus(state="idle")
        self.assertEqual(status.version, antik_remote.__version__)
        self.assertEqual(antik_remote.__version__, "1.0.0")

    def test_status_openapi_schema_includes_version_additively(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory), browser="safari")
            schema = app.openapi()["components"]["schemas"]["PlaybackStatus"]
            self.assertIn("version", schema["properties"])
            self.assertIn("state", schema["properties"])
            self.assertIn("timer", schema["properties"])
            self.assertNotIn("version", schema.get("required", []) or [])
