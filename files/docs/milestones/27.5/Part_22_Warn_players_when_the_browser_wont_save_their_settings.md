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
- `main_menu.gd`: web test builds set `window.mainMenuReady` once the menu is set
  up, and clear it when the menu closes.
- New tests in `test_main_menu_storage_warning.gd` (GUT) and
  `storage_warning_test.py` (Playwright).
- Existing tests: the intro visibility fake menu gets the new label, the web
  routing OS double reports persistent storage, and the web test build, window
  callback and routing tests also check the readiness flag. No test case is
  removed.
- `LICENSE`: new `Required Notice:` line. The license terms are unchanged.

---

## Design Decisions

- The warning is a child of the menu panel. It fades in with the menu, and hides
  on Options and Key Mapping.
- The text is fixed, with no animation or pulse of its own. It appears in every
  build.
- Save and load logic is unchanged.
- Only blocked storage is detected. A failed copy to browser storage, for example
  when the quota is full, is only logged to the browser console, so the game can't
  warn about it.

---

## Verification

CI on `2106f24`: GUT, gdUnit4, all three browser test shards, GDScript lint, the
docstring contract, Markdown lint and both performance benchmark jobs passed.
The one later code commit, `cfbf446`, only rewraps a test signature.

Run locally with Godot 4.7.1-stable:

- GUT: 1531 of 1531 passed on `2106f24`, and the 11 storage warning tests passed
  on `cfbf446`.
- `tests/ci`: 2032 passed, 1 failed (`test_injection_readonly_file`, because the
  local run was as root).

Not done when this note was written: manual checks on the itch.io web build in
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
- **Review and fixes**
  - Triaged the review findings and answered the one on storage quota.
  - Moved the warning into the menu panel, cleared the menu-ready flag on exit
    and updated the tests.
  - Restored the Part 21 milestone note and corrected this one.
- **Coordination**
  - Chose the model for the work, created the branch and opened the PR.

### Bots / AI contributions

- **@claude (Sonnet 5.6)**: implementation, tests, local test runs, review of the
  added tests and this note.
- **@copilot**: callback docstring and menu-ready wait in the Playwright test.
- **@coderabbitai**: code review and extra GUT tests.
- **@sourcery-ai**: code review, including the storage quota limit.
- **@qodo-code-review**, **@deepsource-io**: code review.
