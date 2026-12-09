# Release checklist

Status: **release verification pending**. Mark checks only after observing them on the exact candidate. A successful unit test or CI build is not a native GUI, permissions, signing, or deployment test.

## Candidate record

| Field | Record before release |
| --- | --- |
| Source commit / version | Pending |
| Windows version / architecture | Pending |
| macOS version / architecture | Pending |
| Python and resolved dependency versions | Pending |
| Build run and archive SHA-256 | Pending |
| Tester and date | Pending |
| Local synthetic validation | December 9, 2026: 74 mock-only unit tests passed; module and legacy-entry self-tests passed; compileall passed; both native build plans passed dry-run. macOS arm64 / system Python 3.9.6 was used for these logic checks only; supported Python 3.12/native packages still require CI and interactive checks. |
| Native build and packaged self-test | Pending on each OS |
| Interactive acceptance | Pending on each OS |
| Signing / notarization | Pending |

## Automated checks

- [x] Local `python -m unittest discover -s tests -v` passes with synthetic events only (74 tests).
- [x] Local `python -m compileall -q keyboard_session tests scripts launcher.py LO8/Keylogger.py` passes.
- [x] Local `python -m keyboard_session --self-test` passes without importing a live input backend or opening a listener.
- [ ] The Windows/macOS CI matrix passes and both native archives exist.
- [ ] The exact frozen application passes `--self-test` on its native OS. A windowed Windows program may not print output; verify its exit status.
- [ ] Review the PyInstaller warnings and verify the native backend imports in the frozen app without starting a session. Do not treat the synthetic self-test as proof of native dependency completeness.
- [ ] Record resolved dependencies and hashes; direct version pins alone do not lock transitive dependencies.

## Interactive acceptance on each supported OS and architecture

Use a dedicated test account and artificial input only. Keep the desktop's normal security protections enabled.

- [ ] Fresh launch is stopped; collection cannot start without the current session's consent.
- [ ] Start changes the visible recording indicator; the window remains on top while using an ordinary second application.
- [ ] Stop ends collection immediately; typing after Stop adds no events.
- [ ] Global Esc stops collection while another application has focus.
- [ ] Minimizing and closing the window stop collection. Reopening does not restart automatically.
- [ ] Missing or failed visibility checks prevent starting and stop active collection. Changing focus alone does not stop an otherwise visible session.
- [ ] Starting a second session requires new consent and does not retain a previous listener.
- [ ] Automatic stop is observed at the chosen duration; default is 5 minutes and maximum is 10 minutes.
- [ ] The 10,000-event bound is enforced, with a clear visible state when recording ends.
- [ ] Unicode, special keys, modifiers, repeat, and the advertised keyboard layouts produce sensible event records. Key events are not guaranteed to reconstruct composed text or application edits.
- [ ] Check full-screen applications, virtual desktops, display changes, OS lock/unlock, sleep/resume, and session switching. If visibility or timely stopping is unreliable, fix it or narrow the documented support before release.
- [ ] Export is unavailable while recording and requires an explicit destination after Stop.
- [ ] Export cancellation, read-only destinations, full disks, Unicode paths, and existing-file handling preserve session data and report errors honestly.
- [ ] Clear removes the app's session state and preview; exported files remain under the user's control.
- [ ] Ordinary use creates no automatic recording files, sends no recording data over the network, and leaves no collection process after exit.
- [ ] Keyboard navigation, readable scaling, and a screen reader can operate the consent, Start, Stop, Clear, and Export controls.

## macOS release gate

- [ ] Test a fresh account with no previous Input Monitoring/Accessibility decision; denial, grant, revocation, and relaunch behave correctly.
- [ ] Recheck permissions for the packaged application's identity, not only Terminal or a development Python interpreter.
- [ ] Test **Hide**, **Command-H**, and **Hide Others**. Hiding the app must stop collection even if Tk does not emit a window-minimize event; an invisible recording session is a release blocker.
- [ ] Test a completely covered application and a switch to another Space. AppKit's application-level occlusion check must stop collection; verify behavior with dialogs and extra app windows because visibility applies to any window owned by the app.
- [ ] Verify a standard-user launch with Gatekeeper enabled on every advertised macOS version and CPU architecture. One host build does not prove both Intel and Apple silicon support.
- [ ] Choose the final stable bundle identifier and sign all shipped executables with the publisher's Developer ID identity; enable Hardened Runtime and secure timestamps.
- [ ] Submit the distribution candidate for notarization, inspect the result, staple its ticket, and verify the final downloaded artifact.
- [ ] Retest session controls after signing and packaging. Do not change signed bundle contents afterward.

Apple documents [input-monitoring controls](https://support.apple.com/en-bn/guide/mac-help/mchl4cedafb6/mac) and [direct-distribution notarization requirements](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution/). The build script deliberately produces a review candidate without claiming these gates have passed.

## Windows release gate

- [ ] Test the complete directory bundle from a clean, standard-user Windows account without a development Python installation.
- [ ] Select and verify a supported installation/uninstallation method; the directory bundle itself is not an installer.
- [ ] Sign the final executable and any installer using the publisher's trusted signing identity and timestamp, then validate the signatures.
- [ ] Test the downloaded artifact with Defender, SmartScreen, and applicable organizational policy enabled. Resolve any detection through ordinary vendor review; do not ask users to disable protections.
- [ ] Verify the advertised Windows versions and architectures; record actual results instead of relying on the CI runner name.
- [ ] Test Windows virtual desktops and full-screen apps specifically: Tk's mapped/viewable state does not establish that the recording indicator is visible on the current desktop. Fix failures or narrow the supported session conditions before release.
- [ ] If pursuing Microsoft Store/MSIX distribution, run applicable Windows App Certification Kit checks and review Store requirements for the final product.

Microsoft documents [pre-release testing](https://learn.microsoft.com/en-us/windows/apps/develop/test-before-you-ship) and [SmartScreen reputation](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation). A valid signature does not guarantee that a newly built executable will have established reputation.

## Final handoff

- [ ] Confirm every support claim matches recorded testing and all known limitations appear in user documentation.
- [ ] Include dependency notices and an owner-approved application license.
- [ ] Ensure archives and repository changes contain no actual recordings, credentials, signing keys, or private configuration.
- [ ] Document how to stop, clear memory, delete exported files, revoke OS permission, and uninstall.
- [ ] Publish only the reviewed, signed candidate with version and checksum. Publication is a separate manual step; CI does not publish releases.
