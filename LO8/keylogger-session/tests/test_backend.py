import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from keyboard_session.backend import create_listener
from keyboard_session.recorder import BackendUnavailable


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {}, clear=False)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_unsupported_platform_does_not_import_pynput(self):
        with patch("keyboard_session.backend.platform.system", return_value="Linux"), patch("keyboard_session.backend.importlib.import_module") as loader:
            with self.assertRaises(BackendUnavailable):
                create_listener(Mock())
            loader.assert_not_called()

    def test_windows_constructs_unsuppressed_listener_without_starting(self):
        constructor = Mock()
        callback = Mock()
        with patch("keyboard_session.backend.platform.system", return_value="Windows"), patch("keyboard_session.backend.importlib.import_module", return_value=SimpleNamespace(Listener=constructor)):
            listener = create_listener(callback)
        constructor.assert_called_once_with(on_press=callback, suppress=False)
        listener.start.assert_not_called()
        self.assertEqual(os.environ["PYNPUT_BACKEND_KEYBOARD"], "win32")
        self.assertEqual(os.environ["PYNPUT_BACKEND_MOUSE"], "dummy")

    def test_macos_untrusted_permission_fails_closed(self):
        constructor = Mock()
        modules = {"pynput.keyboard": SimpleNamespace(Listener=constructor), "Quartz": SimpleNamespace(CGPreflightListenEventAccess=lambda: False)}
        with patch("keyboard_session.backend.platform.system", return_value="Darwin"), patch("keyboard_session.backend.importlib.import_module", side_effect=modules.__getitem__):
            with self.assertRaisesRegex(BackendUnavailable, "macOS"):
                create_listener(Mock())
        constructor.assert_not_called()

    def test_macos_trusted_permission_constructs_listener(self):
        constructor = Mock(IS_TRUSTED=False)
        callback = Mock()
        modules = {"pynput.keyboard": SimpleNamespace(Listener=constructor), "Quartz": SimpleNamespace(CGPreflightListenEventAccess=lambda: True)}
        with patch("keyboard_session.backend.platform.system", return_value="Darwin"), patch("keyboard_session.backend.importlib.import_module", side_effect=modules.__getitem__):
            create_listener(callback)
        constructor.assert_called_once_with(on_press=callback, suppress=False)
        self.assertEqual(os.environ["PYNPUT_BACKEND_KEYBOARD"], "darwin")

    def test_macos_without_permission_api_fails_closed(self):
        constructor = Mock()
        modules = {"pynput.keyboard": SimpleNamespace(Listener=constructor), "Quartz": SimpleNamespace()}
        with patch("keyboard_session.backend.platform.system", return_value="Darwin"), patch("keyboard_session.backend.importlib.import_module", side_effect=modules.__getitem__):
            with self.assertRaisesRegex(BackendUnavailable, "could not be checked"):
                create_listener(Mock())
        constructor.assert_not_called()

    def test_missing_dependency_gives_actionable_error_without_echoing_exception(self):
        with patch("keyboard_session.backend.platform.system", return_value="Windows"), patch("keyboard_session.backend.importlib.import_module", side_effect=ImportError("private detail")):
            with self.assertRaises(BackendUnavailable) as raised:
                create_listener(Mock())
        self.assertNotIn("private detail", str(raised.exception))
        self.assertIn("dependencies", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
