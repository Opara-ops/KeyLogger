"""Lifecycle tests use fake listeners exclusively; no keyboard hook is created."""

import json
import threading
import time
from types import SimpleNamespace
import unittest

from keyboard_session.recorder import BackendUnavailable, SessionRecorder


class FakeListener:
    def __init__(self, callback, ready=True):
        self.callback = callback
        self.ready = threading.Event()
        if ready:
            self.ready.set()
        self.alive = False
        self.start_calls = 0
        self.stop_calls = 0
        self.join_error = None
        self.stop_error = None
        self.stop_blocker = None

    def start(self):
        self.start_calls += 1
        self.alive = True

    def wait(self):
        self.ready.wait()

    def stop(self):
        self.stop_calls += 1
        if self.stop_blocker:
            self.stop_blocker.wait()
        if self.stop_error:
            raise self.stop_error
        self.alive = False
        self.ready.set()

    def join(self, timeout=None):
        if self.join_error:
            error, self.join_error = self.join_error, None
            raise error

    def is_alive(self):
        return self.alive

    def press(self, char=None, name=None, *extra):
        return self.callback(SimpleNamespace(char=char, name=name), *extra)


class FakeFactory:
    def __init__(self, ready=True):
        self.ready = ready
        self.listeners = []

    def __call__(self, callback):
        listener = FakeListener(callback, self.ready)
        self.listeners.append(listener)
        return listener


class FastRecorder(SessionRecorder):
    STARTUP_TIMEOUT = 0.10
    SHUTDOWN_TIMEOUT = 0.20
    POLL_INTERVAL = 0.001


def eventually(predicate, timeout=2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError("Expected asynchronous state was not reached.")


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.factory = FakeFactory()
        self.recorder = FastRecorder(self.factory)

    def tearDown(self):
        self.recorder.close()
        for listener in self.factory.listeners:
            if listener.stop_blocker:
                listener.stop_blocker.set()
            listener.stop_error = None
            listener.ready.set()

    def start(self, duration=300):
        self.recorder.start(consent=True, duration_seconds=duration)
        eventually(lambda: self.recorder.snapshot().state == "recording")
        return self.factory.listeners[-1]

    def stop(self):
        self.recorder.stop()
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)

    def test_construction_and_rejected_consent_do_not_create_a_listener(self):
        self.assertEqual(self.recorder.snapshot().state, "idle")
        for value in (False, None, 1, "yes"):
            with self.assertRaises(ValueError):
                self.recorder.start(consent=value)
        self.assertEqual(self.factory.listeners, [])

    def test_duration_validation_happens_before_startup(self):
        for duration in (29, 601, 30.0, True, "300"):
            with self.assertRaises(ValueError):
                self.recorder.start(consent=True, duration_seconds=duration)
        self.assertEqual(self.factory.listeners, [])

    def test_boundary_durations_are_accepted(self):
        for duration in (30, 600):
            self.start(duration)
            self.stop()
            self.recorder.clear()

    def test_starting_state_drops_input_until_ready(self):
        self.factory.ready = False
        self.recorder.start(consent=True)
        eventually(lambda: bool(self.factory.listeners))
        listener = self.factory.listeners[0]
        self.assertEqual(self.recorder.snapshot().state, "starting")
        self.assertIsNone(listener.press("before"))
        listener.ready.set()
        eventually(lambda: self.recorder.snapshot().state == "recording")
        listener.press("after")
        self.stop()
        self.assertEqual([e["key"] for e in self.recorder.export_data()["events"]], ["after"])

    def test_unicode_special_unknown_and_injected_events(self):
        listener = self.start()
        listener.press("é")
        listener.press("👩🏾‍💻", None, True)
        listener.press(None, "space")
        listener.press(None, "enter")
        listener.callback(None)
        self.stop()
        data = self.recorder.export_data()
        self.assertEqual([e["key"] for e in data["events"]],
                         ["é", "👩🏾‍💻", "space", "enter", "[unknown]"])
        self.assertEqual([e["sequence"] for e in data["events"]], [1, 2, 3, 4, 5])
        self.assertEqual(data["events"][0]["key_type"], "character")
        self.assertEqual(data["events"][2]["key_type"], "special")
        self.assertEqual(data["events"][4]["key_type"], "unknown")
        self.assertTrue(data["events"][1]["injected"])
        self.assertEqual(json.loads(json.dumps(data, ensure_ascii=False)), data)

    def test_unknown_object_is_never_stringified(self):
        class Unknown:
            def __str__(self):
                raise AssertionError("Do not stringify unknown input")
            __repr__ = __str__
        listener = self.start()
        listener.callback(Unknown())
        self.stop()
        self.assertEqual(self.recorder.export_data()["events"][0]["key"], "[unknown]")

    def test_event_values_are_bounded(self):
        listener = self.start()
        listener.press("x" * 1_000_000)
        listener.press(None, "x" * 1_000)
        self.stop()
        self.assertEqual([len(e["key"]) for e in self.recorder.export_data()["events"]], [64, 64])

    def test_stop_closes_gate_immediately_and_preserves_pending_input(self):
        listener = self.start()
        listener.press("before")
        self.recorder.stop()
        self.assertFalse(listener.press("after"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual([e["key"] for e in self.recorder.export_data()["events"]], ["before"])
        self.assertEqual(listener.stop_calls, 1)

    def test_escape_stops_without_becoming_a_saved_event(self):
        listener = self.start()
        listener.press("a")
        self.assertFalse(listener.press(None, "esc"))
        self.assertFalse(listener.press("late"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        data = self.recorder.export_data()
        self.assertEqual(data["stop_reason"], "Stopped with Escape")
        self.assertEqual([e["key"] for e in data["events"]], ["a"])

    def test_character_escape_also_stops(self):
        listener = self.start()
        self.assertFalse(listener.press("\x1b"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().count, 0)

    def test_timer_stops_without_any_keyboard_input(self):
        now = [100.0]
        self.recorder = FastRecorder(self.factory, clock=lambda: now[0])
        self.start(30)
        now[0] = 131.0
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        status = self.recorder.snapshot()
        self.assertEqual(status.reason, "Session time limit reached")
        self.assertEqual(status.elapsed_seconds, 30)
        self.assertEqual(status.remaining_seconds, 0)

    def test_callback_checks_deadline_before_enqueueing(self):
        now = [100.0]
        self.recorder = FastRecorder(self.factory, clock=lambda: now[0])
        listener = self.start(30)
        now[0] = 131.0
        self.assertFalse(listener.press("expired"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().count, 0)

    def test_event_limit_stops_and_never_overflows(self):
        self.recorder.MAX_EVENTS = 3
        listener = self.start()
        for char in "abcdefgh":
            listener.press(char)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        data = self.recorder.export_data()
        self.assertEqual(data["event_count"], 3)
        self.assertEqual(data["stop_reason"], "Session event limit reached")
        self.assertEqual([e["key"] for e in data["events"]], list("abc"))

    def test_queue_overflow_stops_instead_of_growing_memory(self):
        self.recorder.QUEUE_CAPACITY = 1
        listener = self.start()
        for _ in range(200):
            listener.press("a")
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().reason, "Input buffer capacity reached")
        self.assertLessEqual(self.recorder.snapshot().count, 200)

    def test_active_export_and_clear_and_second_start_are_rejected(self):
        self.start()
        with self.assertRaises(RuntimeError):
            self.recorder.export_data()
        with self.assertRaises(RuntimeError):
            self.recorder.clear()
        with self.assertRaises(RuntimeError):
            self.recorder.start(consent=True)

    def test_restart_requires_clear_and_old_callback_cannot_record(self):
        old = self.start()
        old.press("first")
        self.stop()
        with self.assertRaises(RuntimeError):
            self.recorder.start(consent=True)
        self.recorder.clear()
        self.assertEqual(self.recorder.snapshot().count, 0)
        new = self.start()
        self.assertIsNot(old, new)
        self.assertFalse(old.press("stale"))
        new.press("second")
        self.stop()
        self.assertEqual([e["key"] for e in self.recorder.export_data()["events"]], ["second"])

    def test_export_is_an_independent_copy(self):
        listener = self.start()
        listener.press("a")
        self.stop()
        data = self.recorder.export_data()
        data["events"][0]["key"] = "changed"
        data["events"].append({"key": "extra"})
        again = self.recorder.export_data()
        self.assertEqual(again["event_count"], 1)
        self.assertEqual(again["events"][0]["key"], "a")

    def test_export_without_session_is_rejected(self):
        with self.assertRaises(RuntimeError):
            self.recorder.export_data()

    def test_closed_recorder_cannot_restart(self):
        listener = self.start()
        self.recorder.close()
        self.assertFalse(listener.press("after-close"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertFalse(self.recorder.snapshot().ready_to_start)
        with self.assertRaises(RuntimeError):
            self.recorder.start(consent=True)

    def test_stop_during_startup_does_not_activate_recording(self):
        self.factory.ready = False
        self.recorder.start(consent=True)
        eventually(lambda: bool(self.factory.listeners))
        self.recorder.stop()
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().state, "stopped")
        self.assertFalse(self.factory.listeners[0].press("late"))
        self.assertEqual(self.recorder.snapshot().count, 0)

    def test_readiness_timeout_is_reported_and_cleans_up(self):
        self.factory.ready = False
        self.recorder.start(consent=True)
        eventually(lambda: self.recorder.snapshot().state == "error")
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertIn("ready", self.recorder.snapshot().error)
        self.assertFalse(self.factory.listeners[0].alive)

    def test_stuck_factory_times_out_and_late_result_is_not_started(self):
        release = threading.Event()
        listeners = []
        def delayed_factory(callback):
            release.wait()
            listener = FakeListener(callback)
            listeners.append(listener)
            return listener
        self.recorder = FastRecorder(delayed_factory)
        try:
            self.recorder.start(consent=True)
            eventually(lambda: self.recorder.snapshot().state == "error")
            self.assertTrue(self.recorder.snapshot().shutdown_pending)
        finally:
            release.set()
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(listeners[0].start_calls, 0)

    def test_backend_unavailable_message_is_preserved(self):
        def unavailable(callback):
            raise BackendUnavailable("Input permission is required.")
        self.recorder = FastRecorder(unavailable)
        self.recorder.start(consent=True)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().state, "error")
        self.assertEqual(self.recorder.snapshot().error, "Input permission is required.")

    def test_unexpected_backend_message_does_not_expose_input(self):
        def unavailable(callback):
            raise RuntimeError("sensitive input should not appear")
        self.recorder = FastRecorder(unavailable)
        self.recorder.start(consent=True)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().error, "Keyboard backend failed (RuntimeError).")

    def test_unexpected_listener_exit_is_reported(self):
        listener = self.start()
        listener.alive = False
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().state, "error")
        self.assertIn("unexpectedly", self.recorder.snapshot().error)

    def test_runtime_listener_exception_is_reported(self):
        listener = self.start()
        listener.join_error = ValueError("sensitive details")
        listener.alive = False
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().error, "Keyboard backend failed (ValueError).")

    def test_bad_input_stops_with_fixed_error_text(self):
        class BadKey:
            @property
            def char(self):
                raise ValueError("sensitive details")
        listener = self.start()
        self.assertFalse(listener.callback(BadKey()))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().state, "error")
        self.assertNotIn("sensitive", self.recorder.snapshot().error)

    def test_native_shutdown_failure_blocks_restart_and_export(self):
        listener = self.start()
        listener.stop_error = OSError("mock stop failure")
        self.recorder.stop()
        eventually(lambda: self.recorder.snapshot().state == "error")
        self.assertTrue(self.recorder.snapshot().shutdown_pending)
        self.assertFalse(listener.press("after-stop-error"))
        with self.assertRaises(RuntimeError):
            self.recorder.start(consent=True)
        with self.assertRaises(RuntimeError):
            self.recorder.export_data()

    def test_slow_cleanup_is_visible_and_stop_returns_promptly(self):
        listener = self.start()
        listener.stop_blocker = threading.Event()
        before = time.monotonic()
        self.recorder.stop()
        self.assertLess(time.monotonic() - before, 0.05)
        eventually(lambda: self.recorder.snapshot().state == "error")
        self.assertTrue(self.recorder.snapshot().shutdown_pending)
        self.assertFalse(listener.press("after-stop"))
        listener.stop_blocker.set()
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)

    def test_stop_during_normalization_rejects_the_in_flight_event(self):
        listener = self.start()
        normalizing, release = threading.Event(), threading.Event()
        results = []
        class PausedKey:
            @property
            def char(self):
                normalizing.set()
                release.wait()
                return "must-not-be-recorded"
        callback = threading.Thread(target=lambda: results.append(listener.callback(PausedKey())))
        callback.start()
        try:
            self.assertTrue(normalizing.wait(1))
            self.recorder.stop()
        finally:
            release.set()
            callback.join(1)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(results, [False])
        self.assertEqual(self.recorder.export_data()["event_count"], 0)

    def test_stop_cannot_return_between_gate_check_and_enqueue(self):
        listener = self.start()
        run = self.recorder._run
        enqueuing, release, stop_returned = (threading.Event() for _ in range(3))
        original_put = run.queue.put_nowait
        def paused_put(event):
            enqueuing.set()
            release.wait()
            original_put(event)
        run.queue.put_nowait = paused_put
        callback = threading.Thread(target=lambda: listener.press("accepted-before-stop"))
        def stop():
            self.recorder.stop()
            stop_returned.set()
        stopper = threading.Thread(target=stop)
        callback.start()
        try:
            self.assertTrue(enqueuing.wait(1))
            stopper.start()
            self.assertFalse(stop_returned.wait(0.03))
        finally:
            release.set()
            callback.join(1)
            if stopper.ident is not None:
                stopper.join(1)
        self.assertTrue(stop_returned.is_set())
        self.assertFalse(listener.press("after-stop"))
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual([e["key"] for e in self.recorder.export_data()["events"]],
                         ["accepted-before-stop"])

    def test_gate_contention_never_blocks_the_native_callback(self):
        listener = self.start()
        run = self.recorder._run
        returned, results = threading.Event(), []
        def press():
            results.append(listener.press("contended"))
            returned.set()
        with run.gate:
            callback = threading.Thread(target=press)
            callback.start()
            self.assertTrue(returned.wait(0.10), "Native callback waited for the acceptance gate")
        callback.join(1)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(results, [False])
        self.assertEqual(self.recorder.snapshot().count, 0)
        self.assertEqual(self.recorder.snapshot().reason, "Input processing could not keep up")

    def test_concurrent_stop_request_keeps_the_first_reason_and_error(self):
        self.start()
        run = self.recorder._run
        first_has_gate, release = threading.Event(), threading.Event()
        original_clock = self.recorder._clock
        def paused_clock():
            if threading.current_thread().name == "first-stop-test":
                first_has_gate.set()
                release.wait()
            return original_clock()
        self.recorder._clock = paused_clock
        first = threading.Thread(
            target=lambda: self.recorder._request_stop(run, "First stop", "First error"),
            name="first-stop-test")
        second = threading.Thread(
            target=lambda: self.recorder._request_stop(run, "Second stop", "Second error"))
        first.start()
        try:
            self.assertTrue(first_has_gate.wait(1))
            second.start()
        finally:
            release.set()
            first.join(1)
            if second.ident is not None:
                second.join(1)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        self.assertEqual(self.recorder.snapshot().reason, "First stop")
        self.assertEqual(self.recorder.snapshot().error, "First error")

    def test_partially_failed_native_start_is_stopped_and_joined(self):
        class PartialStartFailure(FakeListener):
            def start(self):
                super().start()
                raise RuntimeError("failure after creating a native thread")
        def factory(callback):
            listener = PartialStartFailure(callback)
            self.factory.listeners.append(listener)
            return listener
        self.recorder = FastRecorder(factory)
        self.recorder.start(consent=True)
        eventually(lambda: not self.recorder.snapshot().shutdown_pending)
        listener = self.factory.listeners[0]
        self.assertEqual(listener.start_calls, 1)
        self.assertEqual(listener.stop_calls, 1)
        self.assertFalse(listener.alive)
        self.assertEqual(self.recorder.snapshot().state, "error")
        self.assertEqual(self.recorder.snapshot().count, 0)


if __name__ == "__main__":
    unittest.main()
