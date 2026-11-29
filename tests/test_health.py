import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import antik_remote
from antik_remote.api import create_app


class HealthTests(unittest.TestCase):
    def test_health_is_open_and_reports_only_status_and_version(self):
        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(Path(directory), browser="safari")) as client:
                response = client.get("/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "version": antik_remote.__version__})
        self.assertEqual(set(response.json()), {"status", "version"})

    def test_protected_route_still_requires_token(self):
        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(Path(directory), browser="safari")) as client:
                missing = client.get("/v1/status")
                wrong = client.get("/v1/status", headers={"Authorization": "Bearer nope"})
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong.status_code, 401)
