"""Control-flow tests use mock widgets; no GUI, permissions or hooks are opened."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from keyboard_session.app import SessionWindow


class Variable:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def snapshot(**changes):
    values = dict(state="stopped", count=2, elapsed_seconds=1, remaining_seconds=299,
                  reason="Stopped", error=None, ready_to_start=False, shutdown_pending=False)
    values.update(changes)
    return SimpleNamespace(**values)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.window = SessionWindow.__new__(SessionWindow)
        self.window.root = Mock()
        self.window.recorder = Mock()
        self.window.recorder.snapshot.return_value = snapshot()
        self.window.closed = False
        self.window.last_state = None
        self.window.last_status = None
        self.window.timer_id = None
        for name, value in (("consent", False), ("duration", "300"), ("status", ""), ("details", ""), ("notice", "")):
            setattr(self.window, name, Variable(value))
        for name in ("status_label", "start_button", "stop_button", "export_button", "clear_button", "consent_button", "duration_input"):
            setattr(self.window, name, Mock())
        self.dialogs = patch("keyboard_session.app.messagebox")
        self.dialogs.start()
        self.addCleanup(self.dialogs.stop)

    def test_start_without_consent_never_calls_recorder(self):
        self.window.start()
        self.window.recorder.start.assert_not_called()

    def test_invalid_duration_never_calls_recorder(self):
        self.window.consent.set(True)
        self.window.duration.set("not-a-number")
        self.window.start()
        self.window.recorder.start.assert_not_called()

    def test_visibility_is_established_before_start_and_consent_is_consumed(self):
        self.window.consent.set(True)
        order = []
        self.window.root.attributes.side_effect = lambda *args: order.append("indicator")
        self.window.recorder.start.side_effect = lambda **kwargs: order.append("capture")
        with patch("keyboard_session.app.is_window_visible", side_effect=lambda root: order.append("visibility") or True):
            self.window.start()
        self.assertEqual(order, ["indicator", "visibility", "capture"])
        self.assertFalse(self.window.consent.get())

    def test_invisible_window_cannot_start(self):
        self.window.consent.set(True)
        with patch("keyboard_session.app.is_window_visible", return_value=False):
            self.window.start()
        self.window.recorder.start.assert_not_called()
        self.assertFalse(self.window.consent.get())

    def test_unknown_visibility_cannot_start(self):
        self.window.consent.set(True)
        with patch("keyboard_session.app.is_window_visible", side_effect=RuntimeError("Visibility unavailable")):
            self.window.start()
        self.window.recorder.start.assert_not_called()

    def test_refresh_stops_when_window_becomes_hidden(self):
        self.window.recorder.snapshot.side_effect = [snapshot(state="recording", shutdown_pending=True), snapshot(reason="Window hidden")]
        with patch("keyboard_session.app.is_window_visible", return_value=False):
            self.window._refresh()
        self.window.recorder.stop.assert_called_once_with("Recording window is no longer visible")

    def test_refresh_stops_when_visibility_check_fails(self):
        self.window.recorder.snapshot.side_effect = [snapshot(state="recording", shutdown_pending=True), snapshot()]
        with patch("keyboard_session.app.is_window_visible", side_effect=RuntimeError("Visibility unavailable")):
            self.window._refresh()
        self.window.recorder.stop.assert_called_once_with("Visibility unavailable")

    def test_inactive_refresh_does_not_import_native_visibility_backend(self):
        with patch("keyboard_session.app.is_window_visible") as check:
            self.window._refresh()
        check.assert_not_called()

    def test_cleanup_error_is_shown_even_when_error_state_did_not_change(self):
        self.window.last_state = "error"
        self.window.last_status = ("error", "Startup failed", "Startup error", True)
        self.window.recorder.snapshot.return_value = snapshot(state="error", error="Cleanup error", shutdown_pending=True)
        self.window._refresh()
        self.assertEqual(self.window.notice.get(), "Cleanup error")
        self.window.export_button.configure.assert_called_with(state="disabled")

    def test_child_unmap_does_not_stop_but_root_unmap_does(self):
        self.window._on_unmap(SimpleNamespace(widget=Mock()))
        self.window.recorder.stop.assert_not_called()
        self.window._on_unmap(SimpleNamespace(widget=self.window.root))
        self.window.recorder.stop.assert_called_once_with("Window hidden or minimized")

    def test_callback_error_stops_before_quitting(self):
        order = []
        self.window.recorder.stop.side_effect = lambda reason: order.append("stop")
        self.window.root.quit.side_effect = lambda: order.append("quit")
        self.window._on_ui_error(ValueError, ValueError("sensitive"), None)
        self.assertEqual(order, ["stop", "quit"])

    def test_close_stops_recorder_and_cancels_refresh_once(self):
        self.window.timer_id = "timer"
        self.window.close()
        self.window.close()
        self.window.recorder.close.assert_called_once()
        self.window.root.after_cancel.assert_called_once_with("timer")
        self.window.root.destroy.assert_called_once()

    def test_export_cancel_never_writes_a_file(self):
        with patch("keyboard_session.app.filedialog.asksaveasfilename", return_value=""), patch("keyboard_session.app.export_json") as writer:
            self.window.export()
        writer.assert_not_called()

    def test_active_export_rejection_does_not_open_file_dialog(self):
        self.window.recorder.export_data.side_effect = RuntimeError("Stop first")
        with patch("keyboard_session.app.filedialog.asksaveasfilename") as dialog:
            self.window.export()
        dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
