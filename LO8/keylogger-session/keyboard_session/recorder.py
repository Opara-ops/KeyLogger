"""Bounded, explicitly started recording sessions, independent of GUI and OS.

This module does not import pynput, install hooks, or write captured input. Native
callbacks only normalize an event and enqueue it; a coordinator owns the buffer.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from queue import Empty, Full, Queue
import threading
import time
from typing import Any, Callable, Dict, List, Optional


class BackendUnavailable(RuntimeError):
    """An adapter's deliberate, user-safe explanation of a startup failure."""


@dataclass(frozen=True)
class Snapshot:
    state: str
    count: int
    elapsed_seconds: float
    remaining_seconds: float
    reason: str
    error: Optional[str]
    ready_to_start: bool
    shutdown_pending: bool


@dataclass
class _Run:
    duration: int
    queue: Queue
    startup_at: float
    stop_event: threading.Event = field(default_factory=threading.Event)
    ready: threading.Event = field(default_factory=threading.Event)
    bootstrap_done: threading.Event = field(default_factory=threading.Event)
    listener_started: threading.Event = field(default_factory=threading.Event)
    cleanup_done: threading.Event = field(default_factory=threading.Event)
    gate: Any = field(default_factory=threading.Lock)
    listener: Any = None
    start_attempted: bool = False
    callback_contention: bool = False
    accepting: bool = False
    recording_at: Optional[float] = None
    stopping_at: Optional[float] = None
    started_at: Optional[str] = None
    stopped_at: Optional[str] = None
    reason: str = ""
    error: Optional[str] = None
    cleanup_error: Optional[str] = None
    events: List[Dict[str, Any]] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, BackendUnavailable):
        return str(exc)[:500]
    return "Keyboard backend failed ({}).".format(type(exc).__name__)


class SessionRecorder:
    """Own one session at a time; never start recording implicitly.

    ``listener_factory(on_press)`` must return a listener implementing start,
    wait, stop, join(timeout), and is_alive. It is called only after consent.
    A fresh listener is created for every session. ``stop`` immediately closes
    the acceptance gate; asynchronous native cleanup remains visible in status.
    """

    MAX_EVENTS = 10_000
    QUEUE_CAPACITY = 2_048
    STARTUP_TIMEOUT = 5.0
    SHUTDOWN_TIMEOUT = 2.0
    POLL_INTERVAL = 0.01

    def __init__(self, listener_factory: Callable[..., Any], *, clock=time.monotonic):
        self._factory = listener_factory
        self._clock = clock
        self._lock = threading.RLock()
        self._run = None  # type: Optional[_Run]
        self._state = "idle"
        self._pending = False
        self._closed = False

    def start(self, consent: bool, duration_seconds: int = 300) -> None:
        if consent is not True:
            raise ValueError("Confirm consent before starting each session.")
        if type(duration_seconds) is not int or not 30 <= duration_seconds <= 600:
            raise ValueError("Session duration must be 30 to 600 whole seconds.")
        with self._lock:
            if self._closed:
                raise RuntimeError("This recorder has been closed.")
            if self._pending or self._state in ("starting", "recording"):
                raise RuntimeError("A session is already active or still stopping.")
            if self._run is not None and self._run.events:
                raise RuntimeError("Clear the previous session before starting another.")
            run = _Run(duration_seconds, Queue(self.QUEUE_CAPACITY), self._clock())
            self._run = run
            self._state = "starting"
            self._pending = True
            # The supervisor starts first so a stuck factory also times out.
            threading.Thread(target=self._monitor, args=(run,), daemon=True,
                             name="keyboard-session-supervisor").start()
            threading.Thread(target=self._bootstrap, args=(run,), daemon=True,
                             name="keyboard-session-startup").start()

    def _request_stop(self, run: _Run, reason: str, error: Optional[str] = None) -> None:
        with run.gate:
            self._request_stop_locked(run, reason, error)

    def _request_stop_locked(self, run: _Run, reason: str, error: Optional[str] = None) -> None:
        # Called with the small acceptance gate held. The first stop reason wins.
        run.accepting = False
        if not run.stop_event.is_set():
            run.reason = reason
            run.error = error
            run.stopping_at = self._clock()
            run.stopped_at = _utc_now()
            run.stop_event.set()

    def stop(self, reason: str = "Stopped by user") -> None:
        with self._lock:
            if self._run is not None and self._pending:
                self._request_stop(self._run, reason)
                self._state = "stopped"

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self.stop("Application closed")

    def clear(self) -> None:
        with self._lock:
            if self._pending or self._state in ("starting", "recording"):
                raise RuntimeError("Stop the session and wait for cleanup before clearing.")
            if self._run is not None:
                self._run.events.clear()
            self._run = None
            self._state = "idle"

    def snapshot(self) -> Snapshot:
        with self._lock:
            run = self._run
            state = self._state
            if run is not None and run.stop_event.is_set() and state in ("starting", "recording"):
                state = "error" if run.error else "stopped"
            elapsed = 0.0
            if run is not None and run.recording_at is not None:
                end = run.stopping_at if run.stopping_at is not None else self._clock()
                elapsed = max(0.0, min(run.duration, end - run.recording_at))
            count = len(run.events) if run is not None else 0
            return Snapshot(
                state=state,
                count=count,
                elapsed_seconds=elapsed,
                remaining_seconds=max(0.0, run.duration - elapsed) if run else 0.0,
                reason=run.reason if run else "",
                error=run.error if run else None,
                ready_to_start=(not self._closed and not self._pending
                                and state not in ("starting", "recording") and count == 0),
                shutdown_pending=self._pending,
            )

    def export_data(self) -> Dict[str, Any]:
        """Return an independent JSON-compatible copy after native cleanup."""
        with self._lock:
            if self._run is None:
                raise RuntimeError("There is no session to export.")
            if self._pending or self._state in ("starting", "recording"):
                raise RuntimeError("Stop the session and wait for cleanup before exporting.")
            run = self._run
            return {
                "schema_version": 1,
                "application": "Keyboard Session",
                "scope": "system-wide, explicitly started session",
                "started_at": run.started_at,
                "stopped_at": run.stopped_at,
                "duration_limit_seconds": run.duration,
                "event_limit": self.MAX_EVENTS,
                "stop_reason": run.reason,
                "error": run.error,
                "event_count": len(run.events),
                "events": [dict(event) for event in run.events],
            }

    def _on_press(self, run: _Run, key: Any, *extra: Any) -> Optional[bool]:
        if not run.accepting:
            return False if run.stop_event.is_set() else None
        now = self._clock()
        stop_reason, error, event = None, None, None
        try:
            char = getattr(key, "char", None)
            name = getattr(key, "name", None)
            if name == "esc" or char == "\x1b":
                stop_reason = "Stopped with Escape"
            elif isinstance(char, str) and char:
                key_type, value = "character", char[:64]
            elif isinstance(name, str) and name:
                key_type, value = "special", name[:64]
            else:
                key_type, value = "unknown", "[unknown]"
            if not stop_reason:
                event = {
                    "timestamp": _utc_now(),
                    "elapsed_ms": max(0, round((now - run.recording_at) * 1000)),
                    "key_type": key_type,
                    "key": value,
                }
                if extra and isinstance(extra[0], bool):
                    event["injected"] = extra[0]
        except Exception:
            stop_reason = "Input could not be processed"
            error = "An input event could not be processed; recording stopped."
        # The callback never waits for another thread. Contention fails closed;
        # the supervisor makes this visible instead of silently losing input.
        if not run.gate.acquire(blocking=False):
            run.callback_contention = True
            return False
        try:
            if not run.accepting:
                return False if run.stop_event.is_set() else None
            if self._clock() >= run.recording_at + run.duration:
                stop_reason = "Session time limit reached"
            if stop_reason:
                self._request_stop_locked(run, stop_reason, error)
                return False
            try:
                run.queue.put_nowait(event)
            except Full:
                self._request_stop_locked(run, "Input buffer capacity reached")
                return False
            return None
        finally:
            run.gate.release()

    def _bootstrap(self, run: _Run) -> None:
        try:
            listener = self._factory(lambda key, *args: self._on_press(run, key, *args))
            run.listener = listener
            if run.stop_event.is_set():
                return
            run.start_attempted = True
            listener.start()
            run.listener_started.set()
            if run.stop_event.is_set():
                return
            listener.wait()
            if not run.stop_event.is_set():
                run.ready.set()
        except Exception as exc:
            self._request_stop(run, "Could not start keyboard monitoring", _safe_error(exc))
        finally:
            run.bootstrap_done.set()

    def _drain(self, run: _Run) -> None:
        # Each turn is bounded so timers and shutdown cannot be starved by input.
        for _ in range(256):
            try:
                event = run.queue.get_nowait()
            except Empty:
                return
            with self._lock:
                if len(run.events) >= self.MAX_EVENTS:
                    self._request_stop(run, "Session event limit reached")
                    return
                event["sequence"] = len(run.events) + 1
                run.events.append(event)
                if len(run.events) == self.MAX_EVENTS:
                    self._request_stop(run, "Session event limit reached")
                    return

    def _monitor(self, run: _Run) -> None:
        try:
            while not run.stop_event.is_set():
                if run.ready.is_set():
                    with self._lock:
                        with run.gate:
                            if run.stop_event.is_set():
                                break
                            run.recording_at = self._clock()
                            run.started_at = _utc_now()
                            self._state = "recording"
                            run.accepting = True
                    break
                if self._clock() - run.startup_at >= self.STARTUP_TIMEOUT:
                    self._request_stop(run, "Keyboard monitoring startup timed out",
                                       "Keyboard monitoring did not become ready in time.")
                    break
                run.stop_event.wait(self.POLL_INTERVAL)

            while not run.stop_event.is_set():
                if run.callback_contention:
                    self._request_stop(run, "Input processing could not keep up",
                                       "Input processing was interrupted; recording stopped.")
                    break
                if self._clock() >= run.recording_at + run.duration:
                    self._request_stop(run, "Session time limit reached")
                    break
                if not run.listener.is_alive():
                    try:
                        run.listener.join(timeout=0)
                    except Exception as exc:
                        self._request_stop(run, "Keyboard monitoring stopped unexpectedly", _safe_error(exc))
                    else:
                        self._request_stop(run, "Keyboard monitoring stopped unexpectedly",
                                           "The keyboard listener ended unexpectedly.")
                    break
                self._drain(run)
                run.stop_event.wait(self.POLL_INTERVAL)
        except Exception as exc:
            self._request_stop(run, "Keyboard monitoring failed", _safe_error(exc))
        finally:
            with run.gate:
                run.accepting = False
            # Keep events accepted before Stop; never exceed the session cap.
            while not run.queue.empty() and len(run.events) < self.MAX_EVENTS:
                self._drain(run)
            threading.Thread(target=self._cleanup, args=(run,), daemon=True,
                             name="keyboard-session-cleanup").start()
            if not run.cleanup_done.wait(self.SHUTDOWN_TIMEOUT):
                with self._lock:
                    if self._run is run:
                        run.error = "Keyboard monitoring has not finished stopping. Close this app before another session."
                        self._state = "error"
                        # Remain pending. A late cleanup can clear it safely.

    def _cleanup(self, run: _Run) -> None:
        try:
            # A factory may still be starting after timeout. This daemon waits
            # for it so any late listener is stopped before another session.
            while not run.listener_started.is_set() and not run.bootstrap_done.is_set():
                run.bootstrap_done.wait(self.POLL_INTERVAL)
            listener = run.listener
            if listener is not None and (run.listener_started.is_set()
                                         or (run.start_attempted and listener.is_alive())):
                listener.stop()
                listener.join(timeout=self.SHUTDOWN_TIMEOUT / 2)
                if listener.is_alive():
                    raise RuntimeError("listener still alive")
            if not run.bootstrap_done.wait(self.SHUTDOWN_TIMEOUT / 2):
                raise RuntimeError("startup still waiting")
        except Exception as exc:
            run.cleanup_error = "Keyboard monitoring did not shut down cleanly ({}). Close this app before another session.".format(type(exc).__name__)
        finally:
            with self._lock:
                if self._run is run:
                    if run.cleanup_error:
                        run.error = run.cleanup_error
                        self._state = "error"
                        self._pending = True
                    else:
                        self._state = "error" if run.error else "stopped"
                        self._pending = False
            run.cleanup_done.set()
