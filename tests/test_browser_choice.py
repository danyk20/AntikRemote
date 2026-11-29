import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from antik_remote.browser_choice import BrowserSetupError, load_selection, resolve_browser, save_selection


class BrowserSelectionTests(unittest.TestCase):
    def test_saved_selection_survives_restart_and_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.sqlite3"
            self.assertIsNone(load_selection(path))
            save_selection(path, "safari")
            save_selection(path, "chrome")
            self.assertEqual(load_selection(path), "chrome")
            save_selection(path, "default")
            self.assertEqual(load_selection(path), "default")

    def test_rejects_unknown_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.sqlite3"
            with self.assertRaises(BrowserSetupError):
                save_selection(path, "netscape")
            self.assertIsNone(load_selection(path))


class BrowserChoiceTests(unittest.TestCase):
    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    @patch("antik_remote.browser_choice.https_handler")
    def test_default_follows_os_changes(self, handler):
        handler.side_effect = ["com.apple.Safari", "com.google.Chrome"]
        self.assertEqual(resolve_browser("default"), "safari")
        self.assertEqual(resolve_browser("default"), "chrome")

    @patch("antik_remote.browser_choice.https_handler")
    def test_explicit_choice_skips_detection(self, handler):
        self.assertEqual(resolve_browser("edge"), "edge")
        handler.assert_not_called()

    @patch("antik_remote.browser_choice.https_handler", return_value="example.unsupported")
    def test_unsupported_handler_has_actionable_error(self, _):
        with self.assertRaisesRegex(BrowserSetupError, "example.unsupported"):
            resolve_browser("default")


class BraveChoiceTests(unittest.TestCase):
    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    @patch("antik_remote.browser_choice.https_handler", return_value="com.brave.Browser")
    def test_default_detects_brave(self, _):
        self.assertEqual(resolve_browser("default"), "brave")

    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    def test_brave_uses_app_executable(self):
        from antik_remote.browser_choice import launch_options
        with patch("antik_remote.browser_choice.Path.is_file", return_value=True):
            options = launch_options("brave")
        self.assertEqual(options, {"executable_path": "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"})

    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    @patch("antik_remote.browser_choice.https_handler", return_value="com.operasoftware.Opera")
    def test_default_detects_opera(self, _):
        self.assertEqual(resolve_browser("default"), "opera")

    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    @patch("antik_remote.browser_choice.https_handler", return_value="com.vivaldi.Vivaldi")
    def test_default_detects_vivaldi(self, _):
        self.assertEqual(resolve_browser("default"), "vivaldi")

    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    def test_vivaldi_uses_app_executable(self):
        from antik_remote.browser_choice import launch_options
        with patch("antik_remote.browser_choice.Path.is_file", return_value=True):
            options = launch_options("vivaldi")
        self.assertEqual(options, {"executable_path": "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi"})

    @patch("antik_remote.browser_choice.sys.platform", "darwin")
    def test_missing_brave_has_actionable_error(self):
        from antik_remote.browser_choice import chromium_executable
        with patch("antik_remote.browser_choice.Path.is_file", return_value=False):
            with self.assertRaisesRegex(BrowserSetupError, "Brave is not installed"):
                chromium_executable("brave")
