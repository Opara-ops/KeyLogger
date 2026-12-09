"""Load the OS listener only after the user explicitly starts a session."""

import importlib
import os
import platform

from .recorder import BackendUnavailable


def create_listener(on_press):
    """Construct a native listener without starting it or changing permissions."""
    system = platform.system()
    backends = {"Darwin": "darwin", "Windows": "win32"}
    if system not in backends:
        raise BackendUnavailable("Keyboard Session supports Windows and macOS only.")

    # pynput imports its mouse package too; the dummy backend avoids loading
    # mouse monitoring support. Select the native keyboard backend explicitly.
    os.environ["PYNPUT_BACKEND_MOUSE"] = "dummy"
    os.environ["PYNPUT_BACKEND_KEYBOARD"] = backends[system]
    try:
        keyboard = importlib.import_module("pynput.keyboard")
    except (ImportError, OSError) as exc:
        raise BackendUnavailable(
            "The keyboard backend could not load. Install the declared dependencies "
            "using a supported Python version, or reinstall the app."
        ) from exc

    if system == "Darwin":
        try:
            quartz = importlib.import_module("Quartz")
            # A read-only OS preflight; this does not show a permission prompt.
            # pynput's class-level IS_TRUSTED is not initialized before start.
            trusted = quartz.CGPreflightListenEventAccess()
        except (ImportError, OSError, AttributeError) as exc:
            raise BackendUnavailable(
                "macOS input-monitoring permission could not be checked. "
                "Use a supported macOS installation and reinstall the app dependencies."
            ) from exc
        if not trusted:
            raise BackendUnavailable(
                "macOS has not granted keyboard monitoring access. Review this app in "
                "System Settings > Privacy & Security > Input Monitoring. "
                "If you choose to grant access, quit and reopen the app. "
                "Access is never enabled automatically."
            )
    return keyboard.Listener(on_press=on_press, suppress=False)
