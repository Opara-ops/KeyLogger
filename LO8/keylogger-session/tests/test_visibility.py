"""Visibility checks with simulated Tk/AppKit objects only."""

import importlib
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from keyboard_session import visibility


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.root.state.return_value = "normal"
        self.root.winfo_viewable.return_value = 1
        self.application = Mock()
        self.application.isHidden.return_value = False
        self.application.occlusionState.return_value = 2
        self.appkit = SimpleNamespace(
            NSApplication=SimpleNamespace(sharedApplication=lambda: self.application),
            NSApplicationOcclusionStateVisible=2,
        )

    def check(self, platform="darwin"):
        with patch.object(visibility.sys, "platform", platform), patch.object(
            visibility.importlib, "import_module", return_value=self.appkit
        ) as load:
            result = visibility.is_window_visible(self.root)
            return result, load

    def test_import_is_lazy(self):
        with patch.object(importlib, "import_module", side_effect=AssertionError("Native import")):
            importlib.reload(visibility)

    def test_windows_visible_without_native_import_or_focus_check(self):
        self.root.focus_get.side_effect = AssertionError("Focus is not visibility")
        result, load = self.check("win32")
        self.assertTrue(result)
        load.assert_not_called()

    def test_windows_zoomed_is_visible(self):
        self.root.state.return_value = "zoomed"
        self.assertTrue(self.check("win32")[0])

    def test_hidden_tk_states_stop_before_appkit_import(self):
        for state in ("iconic", "withdrawn", "unknown"):
            with self.subTest(state=state):
                self.root.state.return_value = state
                result, load = self.check()
                self.assertFalse(result)
                load.assert_not_called()

    def test_unmapped_tk_window_is_not_visible(self):
        self.root.winfo_viewable.return_value = 0
        result, load = self.check()
        self.assertFalse(result)
        load.assert_not_called()

    def test_tk_failure_is_fail_closed(self):
        self.root.state.side_effect = ValueError("private path must not appear")
        with patch.object(visibility.sys, "platform", "win32"):
            with self.assertRaisesRegex(RuntimeError, "Cannot verify the recording window") as caught:
                visibility.is_window_visible(self.root)
        self.assertNotIn("private path", str(caught.exception))

    def test_macos_hidden_stops_even_with_visible_flag(self):
        self.application.isHidden.return_value = True
        self.assertFalse(self.check()[0])
        self.application.occlusionState.assert_not_called()

    def test_macos_occluded_stops(self):
        self.application.occlusionState.return_value = 0
        self.assertFalse(self.check()[0])

    def test_macos_visible_without_focus(self):
        self.root.focus_get.side_effect = AssertionError("Focus is not visibility")
        self.application.isActive.side_effect = AssertionError("App activation is not visibility")
        result, load = self.check()
        self.assertTrue(result)
        load.assert_called_once_with("AppKit")

    def test_macos_visibility_is_a_bitmask(self):
        self.application.occlusionState.return_value = 2 | 8
        self.assertTrue(self.check()[0])

    def test_macos_missing_appkit_is_fail_closed(self):
        with patch.object(visibility.sys, "platform", "darwin"), patch.object(
            visibility.importlib, "import_module", side_effect=ImportError("private path")
        ):
            with self.assertRaisesRegex(RuntimeError, "Cannot verify macOS application visibility") as caught:
                visibility.is_window_visible(self.root)
        self.assertNotIn("private path", str(caught.exception))

    def test_macos_missing_application_is_fail_closed(self):
        self.appkit.NSApplication.sharedApplication = lambda: None
        with self.assertRaisesRegex(RuntimeError, "Cannot verify macOS application visibility"):
            self.check()

    def test_macos_query_failure_is_fail_closed(self):
        self.application.occlusionState.side_effect = ValueError("native failure")
        with self.assertRaisesRegex(RuntimeError, "Cannot verify macOS application visibility"):
            self.check()

    def test_unsupported_os_is_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError, "Windows and macOS only"):
            self.check("linux")


if __name__ == "__main__":
    unittest.main()
