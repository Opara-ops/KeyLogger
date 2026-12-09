# Keyboard Session

A visible desktop application for **consented, time-limited system-wide keyboard recording sessions** on Windows and macOS. This replaces the original script's immediate collection and automatic plaintext append with an explicit session workflow.

**Status: review candidate.** Native build, signing, permission, and interactive OS checks remain release gates. This source bundle and its CI definition do not establish that a signed application is ready for public deployment. See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## Session behavior

- Read and accept consent for every session, then choose **Start**. Launching the app does not start a listener.
- The recording window stays on top while recording and shows its state. **Stop**, the global **Esc** key, minimizing the window, or closing it stops the session.
- Sessions allow 30 seconds to 10 minutes and default to 5 minutes. At most 10,000 events are retained in memory.
- After stopping, choose an explicit local UTF-8 JSON export or clear the session. There are no automatic recording files or network uploads.
- Exported raw key data is **not encrypted**. Clear removes data held by this app; it does not erase exported files or guarantee secure removal of operating-system memory copies.

System-wide means input from other applications can be included. Passwords, private messages, and other secrets can be recorded. Use a dedicated test account and synthetic text; stop before entering sensitive information. This app does not reliably identify or filter password fields. Esc also reaches the application you are using; it is not suppressed.

The on-top window is the recording indicator. A best-effort visibility check runs before collection and during each active UI refresh: Tk reports minimized/unmapped windows, and macOS AppKit additionally reports app hiding and complete application occlusion. Known invisibility or a failed check stops collection. Switching focus to another application does not itself stop a session. AppKit's result describes the whole application, not the visibility of every pixel of its indicator. Windows currently uses Tk's mapped state; virtual desktops and full-screen behavior need native acceptance testing. Visibility can change between checks. Stop the session if the indicator is no longer visible. OS permission boundaries are respected. No privileged bypass, automatic startup, background service, or concealed recording is provided.

## Run from source

Use Python **3.10 or newer** with Tk; Python **3.12** is the CI target. A normal desktop session is required for the GUI. Python installations that omit Tk need that component before running the application.

Windows PowerShell, from the project directory:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m keyboard_session
```

macOS Terminal:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m keyboard_session
```

The compatibility entry point `python LO8/Keylogger.py` opens the same visible application. It does not run the old unattended callback.

On macOS, the operating system may require Input Monitoring and, depending on the runtime, Accessibility authorization. Grant only the requested permission to the trusted application/runtime through System Settings and restart when macOS asks. The identity shown when running source can differ from the eventual signed app. Refusal and revocation must leave collection stopped; never disable OS protections to make the app run. [Apple input-monitoring controls](https://support.apple.com/en-bn/guide/mac-help/mchl4cedafb6/mac), [pynput platform limitations](https://pynput.readthedocs.io/en/latest/limitations.html).

## Test without monitoring the keyboard

```sh
python -m unittest discover -s tests -v
python -m compileall -q keyboard_session tests scripts launcher.py LO8/Keylogger.py
python -m keyboard_session --self-test
```

The tests and self-test use synthetic events and do not start a system keyboard listener. They verify application logic, not OS permissions, actual event delivery, GUI visibility, or signed package behavior. Local validation results should be recorded in the release checklist; no native pass is assumed.

## Build a review candidate

Build separately on Windows and macOS. [PyInstaller is not a cross-compiler](https://pypi.org/project/pyinstaller/). From an activated virtual environment:

```sh
python -m pip install -r requirements-build.txt
python scripts/build.py --dry-run
python scripts/build.py
```

`--dry-run --target windows` and `--dry-run --target macos` inspect either configuration without installing packages, starting monitoring, or writing files.

The script uses a windowed, one-directory build from `launcher.py`. Windows produces `dist/KeyboardSession/KeyboardSession.exe`; macOS produces `dist/KeyboardSession.app`. Share the complete Windows directory, never only the executable. Archives in `dist/` are explicitly labeled `unsigned-candidate`. The macOS tar archive preserves bundle links and executable modes. A macOS build can receive an ad hoc signature from the toolchain; it is still not a Developer ID-signed, notarized public release.

The generated `pynput` hook includes the current OS keyboard backend and utility plus the non-functional dummy mouse backend; macOS also includes `AppKit` for visibility checks. This avoids collecting every OS backend. The runtime selects those same input backends before importing `pynput`; no mouse listener is created. AppKit is supplied by `pyobjc-framework-Cocoa`, a dependency of pynput's macOS Quartz dependency, and is loaded lazily during visibility checks. Native import and package launch still require verification on each OS. [Apple app visibility](https://developer.apple.com/documentation/appkit/nsapplication/occlusionstate-swift.property), [PyObjC framework mapping](https://pyobjc.readthedocs.io/en/latest/notes/framework-wrappers.html).

The GitHub Actions workflow runs synthetic tests, syntax checks, the self-test, and a native build with Python 3.12 on Windows and macOS for pushes to `main`, pull requests, and manual dispatches. It uploads unsigned review archives for seven days and never publishes a release. Hosted runner labels can change OS version or architecture; record the actual runner and artifact architecture from each run. A passing build does not replace the interactive checklist.

Direct dependency pins, verified against official PyPI on December 9, 2026:

- [`pynput==1.8.2`](https://pypi.org/project/pynput/1.8.2/)
- [`PyInstaller==6.22.3`](https://pypi.org/project/pyinstaller/6.22.3/) for builds

These are top-level pins, **not a fully reproducible transitive lock**. Before release, record and review the resolved platform dependencies, hashes, Python version, build environment, and dependency license notices. No application distribution license is inferred from the original repository; the owner should select one before public distribution.

## Repository layout and legacy files

The original source is preserved in [the initial commit](https://github.com/Opara-ops/KeyLogger/tree/36181bdf79d49db4efc16175167847e71904b74a/LO8). `LO8/Keylogger.py` now opens the application in `keyboard_session/`. The root also contains tests, build configuration, and this documentation.

Run the synthetic checks above after changes. CI verifies commits on `main` and pull requests, and it can also be run from Actions. Complete the native release checks before distributing an executable.

The pre-existing `LO8/Keylogger.mht` and `LO8/warzone.txt` are legacy files and are not used by the application. Their contents were not examined or changed during this update. Review any already tracked recording privately. If it contains sensitive material, remove it from version control and address any exposed secrets as needed. `.gitignore` prevents some future additions; it does not untrack files or remove repository history.

## Findings in the original script

The reviewed 15-line `LO8/Keylogger.py` started a global `pynput` listener immediately, printed key values, and appended character data to `warzone.txt` relative to the launch directory. Its bare exception handler treated missing `.char` attributes and write failures as the same problem; `open()` errors were outside that handler. Non-character keys were omitted, storage was unbounded, and lifecycle handling depended on `input()` rather than explicit session controls.

Synthetic review reproduced missing non-character output, an uncaught file-open `PermissionError`, and a swallowed write `OSError`. The original listener was not executed during that review. This application separates bounded session state, OS input adaptation, the visible UI, and explicit export so those behaviors can be tested independently.
