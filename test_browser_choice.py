import unittest
from unittest.mock import patch

from browser_choice import BrowserSetupError, resolve_browser


class BrowserChoiceTests(unittest.TestCase):
    @patch("browser_choice.sys.platform", "darwin")
    @patch("browser_choice.https_handler")
    def test_default_follows_os_changes(self, handler):
        handler.side_effect = ["com.apple.Safari", "com.google.Chrome"]
        self.assertEqual(resolve_browser("default"), "safari")
        self.assertEqual(resolve_browser("default"), "chrome")

    @patch("browser_choice.https_handler")
    def test_explicit_choice_skips_detection(self, handler):
        self.assertEqual(resolve_browser("edge"), "edge")
        handler.assert_not_called()

    @patch("browser_choice.https_handler", return_value="example.unsupported")
    def test_unsupported_handler_has_actionable_error(self, _):
        with self.assertRaisesRegex(BrowserSetupError, "example.unsupported"):
            resolve_browser("default")
