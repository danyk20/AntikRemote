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


class BraveChoiceTests(unittest.TestCase):
    @patch("browser_choice.sys.platform", "darwin")
    @patch("browser_choice.https_handler", return_value="com.brave.Browser")
    def test_default_detects_brave(self, _):
        self.assertEqual(resolve_browser("default"), "brave")

    @patch("browser_choice.sys.platform", "darwin")
    def test_brave_uses_app_executable(self):
        from browser_choice import launch_options
        with patch("browser_choice.Path.is_file", return_value=True):
            options = launch_options("brave")
        self.assertEqual(options, {"executable_path": "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"})

    @patch("browser_choice.sys.platform", "darwin")
    @patch("browser_choice.https_handler", return_value="com.operasoftware.Opera")
    def test_default_detects_opera(self, _):
        self.assertEqual(resolve_browser("default"), "opera")

    @patch("browser_choice.sys.platform", "darwin")
    @patch("browser_choice.https_handler", return_value="com.vivaldi.Vivaldi")
    def test_default_detects_vivaldi(self, _):
        self.assertEqual(resolve_browser("default"), "vivaldi")

    @patch("browser_choice.sys.platform", "darwin")
    def test_vivaldi_uses_app_executable(self):
        from browser_choice import launch_options
        with patch("browser_choice.Path.is_file", return_value=True):
            options = launch_options("vivaldi")
        self.assertEqual(options, {"executable_path": "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi"})

    @patch("browser_choice.sys.platform", "darwin")
    def test_missing_brave_has_actionable_error(self):
        from browser_choice import chromium_executable
        with patch("browser_choice.Path.is_file", return_value=False):
            with self.assertRaisesRegex(BrowserSetupError, "Brave is not installed"):
                chromium_executable("brave")
