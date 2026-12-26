<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Warn players when the browser won't save their settings

## PR Summary

**Title:** Warn players when the browser won't save their settings

**Branch:** `feature-warn-players-when-the-browser-wont-save-their-settings` → `main`

**PR:** [#1579](https://github.com/ikostan/SkyLockAssault/pull/1579)

**Resolves:**

- [#650 – [FEATURE] Warn players when the browser won't save their settings](https://github.com/ikostan/SkyLockAssault/issues/650)
- [#1501 – [TASK] Add a Required Notice copyright line to LICENSE](https://github.com/ikostan/SkyLockAssault/issues/1501)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds

### Purpose

When a browser blocks the game's storage, settings, volume and key bindings are
lost on reload. The main menu now says so.

`LICENSE` also gets a line naming the copyright holder, which anyone passing the
software on must keep.

---

## Key Changes

- `OSWrapper.gd`: new `is_userfs_persistent()` wrapper.
- `main_menu.tscn`: new hidden `StorageWarning` label inside the menu panel, shown
  below the settings reset notice.
- `main_menu.gd`: new `_show_storage_warning_if_needed()`, called from `_ready()`.
  It logs one `WARNING` line.
- New tests in `test_main_menu_storage_warning.gd` (GUT) and
  `storage_warning_test.py` (Playwright).
- Existing tests: the intro visibility fake menu gets the new label, and the web
  routing OS double reports persistent storage. No test case is removed.
- `LICENSE`: new `Required Notice:` line. The license terms are unchanged.

---

## Design Decisions

- The warning is a child of the menu panel. It fades in with the menu, and hides
  on Options and Key Mapping.
- The text is fixed, with no animation or pulse of its own. It appears in every
  build.
- Save and load logic is unchanged.

---

## Verification

Run locally with Godot 4.7.1-stable:

- GUT: 1529 of 1529 passed.
- Playwright on a `Web_thread_off` export: all 75 tests in `tests/*_test.py` passed
  before the warning moved into the menu panel, and 13 menu-related tests passed
  after it.
- gdUnit4: 170 cases, 2 errors in `test_loading_screen.gd`. That suite also fails
  without this change in the local setup.
- `tests/ci`: 2032 passed, 1 failed (`test_injection_readonly_file`, because the
  local run was as root).
- `gdformat --check` and `gdlint` on `scripts/`: clean.

Not run yet: performance benchmark, and manual checks on the itch.io web build in
Chromium, Firefox and Safari.

---

## Reviewer's Guide

- Blocked storage is simulated by making `indexedDB.open` throw. Real
  third-party cookie blocking on itch.io still needs the manual check.
- Private windows are not detected, because Chromium reports storage as
  persistent there.

---

## Contributors

### Human contribution (@ikostan)

- **Planning and investigation**
  - Rewrote #650 after finding that the original detection idea would never trigger.
  - Compared `is_userfs_persistent()` with whether files survive a reload.
  - Set the warning text, the placement, the limits and the acceptance criteria.
  - Placed #650 in Milestone 27.5 and closed #662 as a duplicate of it.
  - Decided on #1501 to keep the repository public and add a notice line.
- **Coordination**
  - Chose the model for the work and created the branch.

### Bots / AI contributions
