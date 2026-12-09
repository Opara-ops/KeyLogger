"""Desktop controls; no native keyboard listener is created at import time."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .backend import create_listener
from .recorder import SessionRecorder
from .storage import export_json
from .visibility import is_window_visible


class SessionWindow:
    def __init__(self, root, recorder=None):
        self.root = root
        self.recorder = recorder if recorder is not None else SessionRecorder(create_listener)
        self.closed = False
        self.last_state = None
        self.last_status = None
        self.timer_id = None
        self.consent = tk.BooleanVar(value=False)
        self.duration = tk.StringVar(value="300")
        self.status = tk.StringVar(value="Ready — recording is off")
        self.details = tk.StringVar(value="0 events · stored in memory only")
        self.notice = tk.StringVar(value="Choose a time limit and agree before starting.")
        root.title("Keyboard Session — recording off")
        root.minsize(640, 500)
        root.geometry("710x560")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self._on_ui_error
        root.bind("<Unmap>", self._on_unmap, add="+")
        root.bind("<Escape>", self._on_escape, add="+")

        frame = ttk.Frame(root, padding=24)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Keyboard Session", font=("TkDefaultFont", 22, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Visible keyboard testing for Windows and macOS").pack(anchor="w", pady=(4, 18))
        self.status_label = ttk.Label(frame, textvariable=self.status, font=("TkDefaultFont", 14, "bold"))
        self.status_label.pack(anchor="w")
        ttk.Label(frame, textvariable=self.details).pack(anchor="w", pady=(8, 14))
        ttk.Label(
            frame,
            text=("An active session records keys across applications, including sensitive text. "
                  "Use test text only. Press Escape anywhere or Stop here to end the session. "
                  "Minimizing or closing this window stops recording."),
            wraplength=650, justify="left",
        ).pack(anchor="w", fill="x")

        options = ttk.Frame(frame)
        options.pack(anchor="w", pady=(18, 12))
        ttk.Label(options, text="Session limit (seconds):").pack(side="left")
        self.duration_input = ttk.Spinbox(options, from_=30, to=600, increment=30, width=7, textvariable=self.duration)
        self.duration_input.pack(side="left", padx=10)
        ttk.Label(options, text="30–600 · default 300").pack(side="left")
        self.consent_button = ttk.Checkbutton(
            frame,
            text="I am using this computer and consent to recording my keys for this session.",
            variable=self.consent,
        )
        self.consent_button.pack(anchor="w", pady=(0, 16))
        controls = ttk.Frame(frame)
        controls.pack(anchor="w")
        self.start_button = ttk.Button(controls, text="Start session", command=self.start)
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop)
        self.export_button = ttk.Button(controls, text="Export JSON…", command=self.export)
        self.clear_button = ttk.Button(controls, text="Clear session", command=self.clear)
        for button in (self.start_button, self.stop_button, self.export_button, self.clear_button):
            button.pack(side="left", padx=(0, 10))
        ttk.Label(frame, textvariable=self.notice, wraplength=650, justify="left").pack(anchor="w", fill="x", pady=(18, 12))
        ttk.Separator(frame).pack(fill="x", pady=(8, 10))
        ttk.Label(
            frame, text=("No files are saved until you choose Export. Exports contain plain text keys.\n"
                         "Clear removes this session from the app; delete exported files separately."),
            wraplength=650, justify="left",
        ).pack(anchor="w")
        ttk.Label(frame, text="Version " + __version__).pack(anchor="w", pady=(12, 0))
        self._refresh()

    def start(self):
        try:
            seconds = int(self.duration.get())
        except ValueError:
            messagebox.showerror("Invalid session limit", "Enter a whole number between 30 and 600 seconds.", parent=self.root)
            return
        if not self.consent.get():
            messagebox.showinfo("Consent required", "Read and select the consent checkbox before each session.", parent=self.root)
            return
        try:
            # Establish the visible indicator before any native listener starts.
            self.root.attributes("-topmost", True)
            self.root.deiconify()
            self.root.lift()
            self.root.title("Keyboard Session — STARTING")
            self.status.set("STARTING — keep this window visible")
            self.root.update_idletasks()
            if not is_window_visible(self.root):
                raise RuntimeError("Keep the recording window visible before starting.")
            self.recorder.start(consent=True, duration_seconds=seconds)
            self.notice.set("The session ends automatically at its time limit or 10,000 events.")
        except (ValueError, RuntimeError, tk.TclError) as exc:
            self.recorder.stop("Unable to start")
            self.root.attributes("-topmost", False)
            messagebox.showerror("Session not started", str(exc), parent=self.root)
        finally:
            self.consent.set(False)

    def stop(self):
        self.recorder.stop("Stopped by user")

    def _on_escape(self, _event):
        self.recorder.stop("Stopped with Escape")

    def _on_unmap(self, event):
        if event.widget is self.root:
            self.recorder.stop("Window hidden or minimized")

    def _on_ui_error(self, _exception_type, _value, _traceback):
        # Tk normally prints callback exceptions and leaves its event loop
        # running. Stop the session and exit instead of leaving a broken UI.
        self.recorder.stop("Interface error; session stopped")
        self.root.quit()

    def clear(self):
        try:
            self.recorder.clear()
            self.notice.set("Session cleared. Exported files, if any, remain where you saved them.")
            self.consent.set(False)
        except RuntimeError as exc:
            messagebox.showerror("Cannot clear yet", str(exc), parent=self.root)

    def export(self):
        try:
            data = self.recorder.export_data()
        except RuntimeError as exc:
            messagebox.showerror("Cannot export yet", str(exc), parent=self.root)
            return
        destination = filedialog.asksaveasfilename(
            parent=self.root, title="Save session keys as plain text JSON",
            defaultextension=".json", initialfile="keyboard-session.json",
            filetypes=[("JSON session", "*.json")], confirmoverwrite=True,
        )
        if not destination:
            return
        try:
            path = export_json(data, destination)
        except (OSError, ValueError, TypeError) as exc:
            # No key content or serialized payload goes into diagnostics.
            messagebox.showerror("Export failed", "The file could not be saved (" + type(exc).__name__ + "). Choose a writable local folder and try again.", parent=self.root)
        else:
            self.notice.set("Export saved to " + str(path))

    def _refresh(self):
        if self.closed:
            return
        snapshot = self.recorder.snapshot()
        active = snapshot.state in ("starting", "recording")
        if active:
            try:
                visible = is_window_visible(self.root)
            except RuntimeError as exc:
                self.recorder.stop(str(exc))
            else:
                if not visible:
                    self.recorder.stop("Recording window is no longer visible")
            snapshot = self.recorder.snapshot()
            active = snapshot.state in ("starting", "recording")
        pending = snapshot.shutdown_pending
        status_token = (snapshot.state, snapshot.reason, snapshot.error, pending)
        if snapshot.state == "recording":
            self.status.set("RECORDING — Escape or Stop ends this session")
            self.status_label.configure(foreground="#a11a1a")
            self.root.title("Keyboard Session — RECORDING")
        elif snapshot.state == "starting":
            self.status.set("STARTING — waiting for keyboard access")
            self.status_label.configure(foreground="#7a4c00")
            self.root.title("Keyboard Session — STARTING")
        else:
            self.status.set("Recording is off" + (" — finishing cleanup" if pending else ""))
            self.status_label.configure(foreground="#24613d")
            self.root.title("Keyboard Session — recording off")
            self.root.attributes("-topmost", False)
            if status_token != self.last_status:
                self.consent.set(False)
                self.notice.set(snapshot.error or snapshot.reason or "Choose a time limit and agree before starting.")
        self.details.set(
            "{} / 10,000 events · {:.0f}s elapsed · {:.0f}s remaining".format(
                snapshot.count, snapshot.elapsed_seconds, snapshot.remaining_seconds
            )
        )
        self.start_button.configure(state="normal" if snapshot.ready_to_start and self.consent.get() else "disabled")
        self.stop_button.configure(state="normal" if active else "disabled")
        self.export_button.configure(state="normal" if not active and not pending and snapshot.count else "disabled")
        self.clear_button.configure(state="normal" if not active and not pending else "disabled")
        self.consent_button.configure(state="normal" if snapshot.ready_to_start else "disabled")
        self.duration_input.configure(state="disabled" if active or pending else "normal")
        self.last_state = snapshot.state
        self.last_status = status_token
        self.timer_id = self.root.after(100, self._refresh)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.timer_id is not None:
            self.root.after_cancel(self.timer_id)
        self.recorder.close()
        self.root.destroy()


def run():
    root = tk.Tk()
    window = SessionWindow(root)
    try:
        root.mainloop()
    finally:
        if not window.closed:
            window.close()
