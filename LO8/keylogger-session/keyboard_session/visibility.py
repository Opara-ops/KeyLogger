"""Best-effort visibility checks; no keyboard backend is imported here."""

import importlib
import sys


def is_window_visible(root) -> bool:
    """Check on the Tk/main thread immediately before and during a session.

    False means the window/application is known to be hidden. RuntimeError
    means visibility cannot be verified; callers must keep collection stopped.
    AppKit is imported only when this function is called on macOS. Focus is
    deliberately irrelevant because a session can span other applications.

    macOS's occlusion state describes the application as a whole, not a
    pixel-level guarantee about the recording indicator. Windows uses Tk's
    mapped state only; native virtual-desktop behavior needs acceptance tests.
    """
    if sys.platform not in ("win32", "darwin"):
        raise RuntimeError("Window visibility checks support Windows and macOS only.")
    try:
        if root.state() not in ("normal", "zoomed") or not root.winfo_viewable():
            return False
    except Exception:
        raise RuntimeError("Cannot verify the recording window's visibility. Recording must stay stopped.") from None

    if sys.platform == "win32":
        return True

    try:
        appkit = importlib.import_module("AppKit")
        application = appkit.NSApplication.sharedApplication()
        if application is None:
            raise RuntimeError("No application instance")
        if application.isHidden():
            return False
        return bool(application.occlusionState() & appkit.NSApplicationOcclusionStateVisible)
    except Exception:
        # Avoid displaying arbitrary framework or local-path exception text.
        raise RuntimeError("Cannot verify macOS application visibility. Check the AppKit dependency and keep recording stopped.") from None
