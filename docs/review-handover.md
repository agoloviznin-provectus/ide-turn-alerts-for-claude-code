# Code review notes: handover for the developer

Written 5 Dec 2026, at plugin version 0.5.0, branch `feat/linux-support`. From a read-through of `hooks/turn_alert.py` and `ccnotify/main.swift` plus a run of the unit tests (63 tests, all pass). These are findings to check, not decided changes. Please confirm each is a real problem before you fix it, and drop it if it is not.

## 1. Dedupe is recorded before the "are you looking" check (confirmed)

**Where:** `decide()` writes `last_kind` and `last_at` ([hooks/turn_alert.py:826-829](../hooks/turn_alert.py#L826-L829)). `deliver()` decides later, after the delay, whether to show anything ([hooks/turn_alert.py:875](../hooks/turn_alert.py#L875)).

**Problem:** an alert that is dropped because the editor is in front still counts as "shown" for the dedupe window (`DEDUPE_S`, 5 s). The next alert of the same kind for that session inside the window is suppressed, though the user never saw the first.

**Reproduced:** two `Notification` events 2 s apart, through `decide()` with a fresh state folder: the first returns an alert, the second returns `None`.

**Impact:** small. Two alerts of one kind in one session within 5 s are rare. Worth fixing only if it is cheap.

**Possible fix:** record `last_kind` and `last_at` where a banner is really posted (in `deliver()`, next to `record_shown`), or have `deliver()` write them only when it does not return early. Keep the check in `decide()` as it is, so two events in quick succession still give one process.

**Done when:** a test shows that an alert dropped by `present() is True` does not suppress the next one of the same kind, and the existing dedupe test (two quick events give one banner) still passes.

## 2. Possible race around SIGUSR1 in `deliver_dbus` (not reproduced)

**Where:** `deliver_dbus` installs the `SIGUSR1` and `SIGTERM` handler ([hooks/turn_alert.py:917-918](../hooks/turn_alert.py#L917-L918)) before `dbus_notify`, but only the call to `wait_click` is inside the `try`/`finally` that cleans up ([hooks/turn_alert.py:928-931](../hooks/turn_alert.py#L928-L931)).

**Problem (from reading the code):** `CloseRequested` is an `Exception`. If the signal arrives while `dbus_notify` or `record_shown` runs, it is raised outside `wait_click`. `deliver_dbus` catches only `OSError`, `ValueError` and `IndexError`, so it reaches the general `except Exception` in `main()`, which prints `skipped: CloseRequested` and exits. A notification that was already posted is then not closed by this process, and GNOME lets only the poster close it.

**When it can happen:** the next prompt (or a newer alert) arrives in the short moment between the notification being posted and `wait_click` starting. The window is very small.

**Not reproduced.** Please check with a test that sends `SIGUSR1` to a `--deliver` process at that point (a fake bus that delays the `Notify` reply would do it). If it is real, the fix is to catch `CloseRequested` around the whole post-and-wait sequence and close the notification by id if one exists.

**Done when:** either a test shows the notification is closed when the signal comes early, or you note here that the race cannot happen and why.

## 3. Smaller points

- **Tests leak files and a process.** `tests/test_turn_alert.py:423` and `:802` use `open(HOOK).read()` without closing the file (`ResourceWarning`), and one test leaves a subprocess running at exit. Use `with open(...)`, and wait for or kill the child.
- **README, "What it touches":** it says the hook "runs no other command" on Linux, but `open_url` can run the editor itself with `--no-sandbox --open-url` ([hooks/turn_alert.py:990](../hooks/turn_alert.py#L990)) for the Antigravity Snap. Add it to the list, with the reason.
- **README, "How it works":** "Nothing keeps running in the background" is true on macOS only. On Linux each notification keeps one small process for up to 4 hours (`IDE_TURN_ALERTS_WAIT_S`), as the "What it touches" section says.
- **README, Install:** the steps are macOS only. Add a short Linux block (run `/ide-turn-alerts:setup`, log out and back in on GNOME if it says so).

## Not covered

I did not read the first 250 lines of `hooks/turn_alert.py` (constants, state folder, `surface()`), the tests themselves, the shell scripts, or the macOS side live. Nothing here comes from a run on a Mac.

## Outcome (5 Dec 2026, checked against the code)

1. **Dedupe before "are you looking":** a real problem, fixed. `decide()` keeps the previous values in the alert, and `deliver()` gives them back (`undo_dedupe`) when the alert is dropped because you are looking. Two quick events still give one process. Tests: `test_an_alert_dropped_because_you_are_looking_does_not_suppress_the_next_one` (fails without the fix).
2. **SIGUSR1 between the post and the wait:** real, though very narrow. A signal can only arrive after `record_shown` has written `<sid>.shown`, so the early part of the sequence (`dbus_notify`) is safe; the open window was between `record_shown` and the `try` in `wait_click`. Fixed: `deliver_dbus` catches `CloseRequested` around both calls and closes the notification (`close_notification`). Test: `test_a_signal_between_the_post_and_the_wait_still_closes_the_notification` (fails without the fix).
3. **Smaller points:** the two unclosed files and the leaked child in the tests are fixed; the README now lists the `--open-url` exception, says that on Linux a banner keeps one small process, and has a Linux install paragraph.
