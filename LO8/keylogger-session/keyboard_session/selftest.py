"""Synthetic package smoke test, safe to run without OS monitoring access."""

import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace

from .recorder import SessionRecorder
from .storage import export_json


class SyntheticListener:
    """Implements only the backend protocol; never imports pynput."""

    def __init__(self, on_press):
        self.on_press = on_press
        self.ready = threading.Event()
        self.alive = False

    def start(self):
        self.alive = True
        self.ready.set()

    def wait(self):
        self.ready.wait()

    def stop(self):
        self.alive = False

    def join(self, timeout=None):
        return None

    def is_alive(self):
        return self.alive

    def emit(self, key):
        if self.on_press(key) is False:
            self.alive = False


def await_condition(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise RuntimeError("Synthetic session did not reach its expected state.")


def run():
    listeners = []

    def factory(callback):
        listener = SyntheticListener(callback)
        listeners.append(listener)
        return listener

    recorder = SessionRecorder(factory)
    try:
        try:
            recorder.start(consent=False)
        except (ValueError, RuntimeError, PermissionError):
            pass
        else:
            raise RuntimeError("Consent check failed.")
        if listeners:
            raise RuntimeError("Backend was constructed without consent.")
        recorder.start(consent=True)
        await_condition(lambda: recorder.snapshot().state == "recording")
        listeners[-1].emit(SimpleNamespace(char="é"))
        listeners[-1].emit(SimpleNamespace(name="space"))
        await_condition(lambda: recorder.snapshot().count == 2)
        recorder.stop("Synthetic test complete")
        await_condition(lambda: not recorder.snapshot().shutdown_pending)
        listeners[-1].emit(SimpleNamespace(char="ignored"))
        data = recorder.export_data()
        if len(data["events"]) != 2:
            raise RuntimeError("Capture boundaries failed.")
        with tempfile.TemporaryDirectory(prefix="keyboard-session-selftest-") as folder:
            destination = export_json(data, Path(folder) / "synthetic.json")
            restored = json.loads(destination.read_text(encoding="utf-8"))
            if restored != data:
                raise RuntimeError("Export round trip failed.")
        recorder.clear()
        if recorder.snapshot().count != 0:
            raise RuntimeError("Clear failed.")
    finally:
        recorder.close()
