<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Shared JsArgs helper & log level validator fix

---

## PR Summary

**Title:** Centralize JavaScript callback argument parsing  
**PR:** [#1349](https://github.com/ikostan/SkyLockAssault/pull/1349)  
**Branch:** `shared-jsargs-helper-for-js-callback-arguments-fix-the-advanced_settings-validator` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1185 – [TASK] Shared JsArgs helper for JS callback arguments; fix the advanced_settings validator](https://github.com/ikostan/SkyLockAssault/issues/1185)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `refactoring`

### Purpose

Sub-task 1 of #1184 (Phase 1: Cleanup), the first step of Milestone 27.5. It fixes the "Broken JS validation" item in #621 and covers the "Five validators" item in #618.

Five functions checked the arguments their JS callback received, each in its own way:

| Function                    | File                   | Before                                                       | Now                                                          |
|-----------------------------|------------------------|--------------------------------------------------------------|--------------------------------------------------------------|
| `_validate_volume_args()`   | `audio_web_bridge.gd`  | JS object only; own int / float check                        | `JsArgs.first_number()`; clamping unchanged                  |
| `_validate_mute_args()`     | `audio_web_bridge.gd`  | JS object only; own bool / int / float check                 | `JsArgs.first_bool()`                                        |
| `_extract_js_difficulty()`  | `gameplay_settings.gd` | Own Array and `JavaScriptObject` branches; scalars passed on | `JsArgs.is_array_like()` / `first_value()`; scalar path kept |
| `_on_change_log_level_js()` | `advanced_settings.gd` | Shape check joined with `and`, so it never rejected anything | `JsArgs.is_array_like()` guard, then `first_value()`         |
| `_on_fps_toggle_js()`       | `advanced_settings.gd` | Own empty checks for Array and `JavaScriptObject`            | `JsArgs.is_array_like()` / `first_value()`; scalar path kept |

The shared part (is there an `args[0]`, is it a non-empty array, what is its first element) is now one tested helper. The #621 bug is gone: `changeLogLevel(2)` hit `.size()` on a number, and `changeLogLevel([[]])` indexed an empty Array out of bounds. Both now log a WARNING and return.

For the player nothing changes: the browser sends the same JS arrays as before and the five callbacks accept the same values.

---

## Confirm-first results

Both points were checked against `main` (`ce62ee8`) before any code changed.

- **1. #1182 is merged: confirmed.** `advanced_settings.gd` is on `SettingsMenuBase`. The line numbers in #1185 had moved: the five functions are at `audio_web_bridge.gd:420` and `:436`, `gameplay_settings.gd:288`, and `advanced_settings.gd:278` and `:363`.
- **2. Characterization tests first: done.** `test_js_callback_args.gd` (Key Change 6) was written against the old code and run on `main`: **22/26 passed.** The 4 failures were exactly the behavior changes #1185 expects:
  - `test_jsa_vol_04` and `test_jsa_mute_03`: volume and mute rejected a plain Array as `args[0]`.
  - `test_jsa_log_06` (#621, scalar): `Invalid call. Nonexistent function 'size' in base 'int'` (and `'String'` for `["2"]`).
  - `test_jsa_log_07` (#621, empty Array): `Invalid access of index '0' on a base object of type: 'Array'`.
- **The issue's table was incomplete for two callers.** It lists "Array or JS object" for difficulty and FPS, but both also accept a scalar today: `_on_change_difficulty_js([1.5])` sets the difficulty, and `test_gs_js_20_21_scalar_safety` checks it. Both scalar paths are kept (Design Decisions).
- **Baseline on `main`:** full GUT suite 1,388/1,388 (126 scripts, 16,918 asserts).

---

## Key Changes

### 1. New helper (`scripts/system/js_args.gd`)

`class_name JsArgs`, `extends RefCounted`, static functions only:

- `is_array_like(value)`: true for a non-empty Array, or an object whose `length` is an int or float above 0.
- `first_value(args)`: the first element of `args[0]` when it's array-like; otherwise `null`.
- `first_number(args)`: `first_value()` when it's an int or float; otherwise `null`.
- `first_bool(args)`: a bool, int or float converted to bool; otherwise `null`.
- `_js_length(obj)` (private): reads `length` with dot notation from a `JavaScriptObject` (`.get()` would call a JS method), or through `"length" in obj` and `get("length")` from a test stand-in.

For a real `JavaScriptObject` the helper reads `.length` and indexes `[0]`, exactly as the old code did. A GDScript stand-in can't take an int subscript, so its first element is read with `get("0")`.

### 2. Audio validators (`audio_web_bridge.gd`)

- `_validate_volume_args()`: `JsArgs.first_number()`, then the same clamp to 0.0–1.0. Same ERROR line ("AudioWebBridge: Invalid volume args") and `-1.0` on failure.
- `_validate_mute_args()`: `JsArgs.first_bool()`. Same ERROR line and `null` on failure.

### 3. Difficulty (`gameplay_settings.gd`)

`_extract_js_difficulty()`: an array-like `args[0]` gives `first_value()`; an empty Array logs "JS callback: Array is empty." as before; anything else (a scalar, or a JS object that isn't an array) is passed to the caller, which validates it as before.

### 4. Log level (`advanced_settings.gd`, the #621 fix)

`_on_change_log_level_js()` returns with its existing "invalid first arg (not a non-empty array)" WARNING unless `args[0]` is array-like, then reads the index with `first_value()`. The type, string-index and range checks after it are unchanged.

### 5. FPS toggle (`advanced_settings.gd`)

`_on_fps_toggle_js()`: an Array or `JavaScriptObject` that isn't array-like logs the "empty array" WARNING as before; otherwise the value is `first_value()`. A scalar is used as is. `"true"` / `"false"` (any case) and `bool()` conversion are unchanged.

### 6. Tests

**No test case was removed, and no existing suite was changed.**

- **New `test/gut/test_js_args.gd` (17 tests):**
  - JSARGS-01 to 05: `is_array_like()` for Arrays, scalars, a `Dictionary` with a `length` key, and JS stand-ins with valid and invalid lengths (`0`, `null`, a string, negative, no `length` at all).
  - JSARGS-06 to 10: `first_value()` for every shape, including nested arrays and a `null` element.
  - JSARGS-11 to 14: `first_number()` and `first_bool()` accept only their types (an int stays an int).
  - JSARGS-15: the helper doesn't modify its arguments.
  - JSARGS-16 / 17 *(CodeRabbit)*: an invalid `length` (`true`, `0.0`, `-0.5`) wins over an existing index 0; a missing index 0 isn't filled from a later argument.
- **New `test/gut/test_js_callback_args.gd` (32 tests):** characterization of the five callers, with their log lines checked through a `Logger` capture.
  - JSA-VOL-01 to 06, JSA-MUTE-01 to 05: accepted and rejected shapes, clamping, the ERROR count.
  - JSA-DIFF-01 to 06: the empty-args and empty-array warnings, `[[null]]` staying silent, scalars still accepted.
  - JSA-LOG-01 to 09: int, float and string index, out of bounds, non-convertible values, both #621 cases, and an empty JS-array stand-in.
  - JSA-FPS-01 to 06: Array, string and scalar values, the empty-array warning, trailing arguments ignored.
  - Cases marked BEHAVIOR CHANGE are the intended ones (Design Decisions).
  - *(CodeRabbit, `2cbb1a5`)*: JSA-VOL-06, JSA-MUTE-05, JSA-DIFF-06, JSA-LOG-08 and JSA-FPS-06, and a stricter JSA-FPS-02. JSA-LOG-08 was then switched to `_level_for_index()` and JSA-LOG-09 added (`0d23ad0`).

### 7. Docstrings (`js_args.gd`, CI fix)

The first push failed the GDScript Docstring Contract with 4 errors: `[Array]` isn't an approved BBCode tag, and the public functions used `:param args:` instead of `[param args]:`. Fixed in `5a1c089`: class names in `[code]…[/code]`, one `[param name]:` line per parameter.

---

## Design Decisions

- **Difficulty and FPS keep their scalar paths.** Using the bare helper there would drop accepted values and break `test_gs_js_20_21_scalar_safety`, against #1185's own acceptance criteria ("each caller keeps its accepted values"). The issue already keeps caller-specific extras (log level's string index, FPS's `"true"`/`"false"`); scalars are the same kind of extra.
- **A fourth helper, `is_array_like()`, not in the issue's list.** `first_value()` returns `null` both for "no element" and for "an element that is `null`". Difficulty needs to tell them apart (`[[]]` warns, `[[null]]` stays silent, as before), and log level's guard needs the shape alone.
- **The browser path stays as it was.** Real `JavaScriptObject`s are still read with `.length` and `[0]`. Only test stand-ins take the `"length" in obj` / `get("0")` route, so the Playwright-covered path is unchanged.
- **Static helper, not an autoload.** No state, no scene tree; callers use `JsArgs.first_value()` directly.

**Behavior changes to expect:**

- Log level: a scalar or an empty array logs a WARNING and returns, instead of a runtime error (#621).
- Volume and mute also accept a plain GDScript Array as `args[0]`. Only unit tests send that; the browser always sends a JS object.
- Two edge cases nothing sends today: an empty JS array to log level now gets the "invalid first arg" WARNING instead of "non-convertible index value", and a JS object that isn't an array gets the FPS "empty array" WARNING instead of being indexed.

---

## Verification

Run locally with Godot 4.7.1-stable and GUT 9.7.1, set up as `gut_tests.yml` does. `gdlint`, `gdformat --check` and `validate_gdscript_docs.py` as in CI.

| State                                                       | Result                                                                                      |
|-------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| `main` (`ce62ee8`), full GUT suite                          | 1,388/1,388 (126 scripts, 16,918 asserts)                                                   |
| `main`, characterization suite (26)                         | 22/26: the 4 failures are the expected changes (Confirm-first)                              |
| `41ae726` (refactor), full GUT suite                        | 1,429/1,429 (128 scripts, 17,042 asserts)                                                   |
| `41ae726`, docstring contract                               | Failed in CI with 4 errors in `js_args.gd` (Key Change 7)                                   |
| `2cbb1a5` (CodeRabbit tests), JsArgs suites                 | 48/48                                                                                       |
| `251ef93` (PR head), full GUT suite                         | 1,437/1,437 (128 scripts, 17,067 asserts): 1,388 + 49 new                                   |
| `251ef93`, docstring contract (four changed scripts)        | Pass                                                                                        |
| `gdlint` / `gdformat --check` (`./scripts`, both new tests) | Pass                                                                                        |
| CI on `251ef93`                                             | All green: GUT, gdUnit4, both Browser shards, both Benchmark runs, lint, docstring contract |

**Benchmark (CI, `251ef93`):** no regressions on desktop or web. `OBJECT_RESOURCE_COUNT` 213 → 214 on both: that's `js_args.gd` itself, loaded because `AudioWebBridge` now references `JsArgs`. Web's `OBJECT_NODE_COUNT` warning (+3%) is the known runner-speed effect, warn-only on web.

**Breaking the code on purpose** (on `251ef93`, local copy, undone after each run; `test_js_*`, `test_gameplay_settings_js.gd` and `test_audio_web_bridge.gd`, 80 tests) shows the suites catch it:

| Change                                                | Fails                                                   |
|-------------------------------------------------------|---------------------------------------------------------|
| `is_array_like()` accepts `length` 0                  | JSARGS-05, 16; JSA-LOG-09                               |
| `is_array_like()` accepts any non-null `length`       | JSARGS-05, 16; JSA-LOG-09                               |
| `first_value()` returns `null` for stand-ins          | JSARGS-09, 11, 13; JSA-VOL-06, MUTE-05, DIFF-06, LOG-08 |
| `first_bool()` also accepts strings                   | JSARGS-14; JSA-MUTE-04                                  |
| Volume not clamped                                    | JSA-VOL-04, 06                                          |
| Mute uses `first_number()` instead of `first_bool()`  | JSA-MUTE-03, 05                                         |
| Difficulty drops its scalar path                      | JSA-DIFF-04, 05; GS-JS-20/21                            |
| Difficulty drops the empty-array warning              | JSA-DIFF-02                                             |
| Log level `is_array_like()` guard removed (#621 back) | JSA-LOG-06, 07, 09                                      |
| FPS reads the array instead of its first value        | JSA-FPS-03, 04, 06                                      |
| FPS drops its scalar path                             | JSA-FPS-02, 05, 06                                      |

---

## Review

| Reviewer   | Finding                                                                                                             | Outcome                                                                                                                                                                                                                                                                                  |
|------------|---------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Sourcery   | Medium: object stand-ins raise runtime errors. Claimed `"length" in obj` doesn't accept an Object operand           | Not an issue: verified on Godot 4.7.1 (`true` for the stand-in, `false` for an object without `length`, no error); JSARGS-04, 05, 09 pass. Sourcery recorded the correction for future reviews.                                                                                          |
| Sourcery   | Linked-issue check at `251ef93`: 4 of 6 #1185 requirements met, 2 to check by hand (CI suites, benchmark)           | Both now met: CI green on `251ef93`, benchmark with no regressions.                                                                                                                                                                                                                      |
| CodeRabbit | Generated unit tests (`2cbb1a5`): JSARGS-16 / 17, JSA-VOL-06, MUTE-05, DIFF-06, LOG-08, FPS-06; stricter JSA-FPS-02 | All kept. JSA-LOG-08 switched to `_level_for_index()`, JSA-LOG-09 added (`0d23ad0`). An FPS stand-in test was added and then removed (`251ef93`): the FPS callback only treats a real `JavaScriptObject` as a JS array, so a stand-in takes the scalar path and fails on `bool(object)`. |
| CodeRabbit | Pre-merge check: Description failed (template not filled in)                                                        | PR description filled in from this note.                                                                                                                                                                                                                                                 |
| DeepSource | Static analysis (Python, JavaScript, code formatters)                                                               | No issues reported.                                                                                                                                                                                                                                                                      |
| Qodo       | Reviews paused for this account                                                                                     | No review.                                                                                                                                                                                                                                                                               |
| CI         | GDScript Docstring Contract failed on `41ae726` (4 errors)                                                          | Fixed (`5a1c089`), Key Change 7.                                                                                                                                                                                                                                                         |

---

## Known Limitations / Follow-ups

- **Manual itch.io check** is still to do: change each volume slider and mute box, the difficulty, the log level and the FPS toggle from the page.
- **`JsArgs` ships in the production build**, because the five callbacks it serves still do. They move behind the `ci` tag in #1190–#1192 (Phase 2 of #1184).
- **A non-array Godot object passed to the FPS callback's scalar path still fails on `bool(object)`.** Pre-existing; the browser never sends it. Not filed yet.
- **Two JS stand-ins in the tests:** `FakeJsArray` (`test_js_args.gd`) and `JsArrayPayload` (`test_js_callback_args.gd`) do the same job.
- **Out of scope (#1185):** the rest of the `audio_web_bridge.gd` cleanup (#1187), wrapper use (#1186), guarding the callbacks behind the test build (#1190–#1192).
- **Next in #1184:** #1186 and #1188 can start now; #1187 was waiting for this PR.

---

## Reviewer's Guide

### File-Level Changes

| Change          | Details                                                                                                                                        | Files                                                                                    |
|-----------------|------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| Helper.         | <ul><li>`is_array_like()`, `first_value()`, `first_number()`, `first_bool()`.</li><li>Docstrings fixed for the contract (`5a1c089`).</li></ul> | `scripts/system/js_args.gd`, `scripts/system/js_args.gd.uid`                             |
| Audio.          | <ul><li>Volume and mute validators use `first_number()` / `first_bool()`.</li></ul>                                                            | `scripts/system/audio_web_bridge.gd`                                                     |
| Difficulty.     | <ul><li>`_extract_js_difficulty()` uses the helper; scalar path kept.</li></ul>                                                                | `scripts/ui/menus/gameplay_settings.gd`                                                  |
| Advanced.       | <ul><li>Log level: `is_array_like()` guard (#621).</li><li>FPS: helper for the array path; scalar path kept.</li></ul>                         | `scripts/ui/menus/advanced_settings.gd`                                                  |
| GUT tests.      | <ul><li>`test_js_args.gd` (17, 2 from CodeRabbit).</li><li>`test_js_callback_args.gd` (32, 5 from CodeRabbit plus JSA-LOG-09).</li></ul>       | `test/gut/test_js_args.gd`, `test/gut/test_js_callback_args.gd` (and their `.uid` files) |
| Milestone note. | <ul><li>This note.</li></ul>                                                                                                                   | `files/docs/milestones/27.5/Part_1_Shared_JsArgs_helper_&_log_level_validator_fix.md`    |
| From `main`.    | <ul><li>Dependabot bump merged in `12d172e` (#1350); not part of this change.</li></ul>                                                        | `.github/workflows/browser_test.yml`                                                     |

### Assessment against linked issues

| Issue                                                   | Objective                                                                                            | Addressed | Explanation                                                                          |
|---------------------------------------------------------|------------------------------------------------------------------------------------------------------|-----------|--------------------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | `JsArgs` exists in `scripts/system/` and all five functions use it                                   | ✅         | Key Changes 1–5.                                                                     |
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | The #621 scalar and empty-Array cases log a WARNING and return; no runtime error                     | ✅         | Key Change 4; JSA-LOG-06, 07.                                                        |
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | Each caller keeps its accepted values, return values and log messages, apart from the listed changes | ✅         | Characterization suite; scalar paths kept for difficulty and FPS (Design Decisions). |
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | New GUT tests for `JsArgs` and for both Advanced settings JS callbacks                               | ✅         | Key Change 6.                                                                        |
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped                              | ✅         | CI green on `251ef93`; 1,437/1,437 locally; no existing suite changed.               |
| <https://github.com/ikostan/SkyLockAssault/issues/1185> | No benchmark regression; gdlint passes                                                               | ✅         | Verification.                                                                        |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1185 from the #618 / #621 findings, with the confirm-first steps, the implementation plan and the test list, as sub-task 1 of #1184.
- Picked #1185 as the next task in Milestone 27.5 and opened #1349.
- Pushed the refactor (`41ae726`), the `log_08` / `log_09` test changes (`0d23ad0`), the docstring fix (`5a1c089`) and the removal of the FPS stand-in test (`251ef93`); merged the Dependabot bump (`12d172e`).
- Answered the Sourcery finding on the PR.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Checked that #1182 was merged and found the five functions' new line numbers.
    - Wrote the characterization suite and ran it on `main` first (22/26, the 4 expected failures reproducing the #621 runtime errors).
    - Found that difficulty and FPS accept scalars, against the issue's table, and kept those paths.
  - **Verification**
    - Ran the full GUT suite on `main`, on the refactor and on the PR head; `gdlint`, `gdformat` and the docstring contract locally.
    - Broke the code 11 ways to confirm the suites fail (Verification).
  - **Review**
    - Verified Sourcery's `in` finding on Godot 4.7.1 and wrote the reply.
    - Reviewed CodeRabbit's tests (ran them; suggested the `log_08` / `log_09` changes; found that an FPS stand-in test can't pass).
    - Reproduced and fixed the docstring contract failure.
    - Drafted the PR description and this note.
- **@coderabbitai**
  - Generated 7 unit tests and a stricter JSA-FPS-02 (`2cbb1a5`).
  - Release-notes summary; flagged the empty PR description (pre-merge check).
- **@sourcery-ai**
  - Raised the `"length" in obj` finding (Medium; not an issue, see Review) and recorded the correction.
  - Posted the reviewer's guide and the linked-issue check (4 of 6 at `251ef93`, the other 2 to check by hand).
- **@deepsource-io**
  - Static analysis of `ce62ee8...251ef93` (Python, JavaScript, code formatters): no issues.
- **@dependabot**
  - Bumped `actions/setup-node` 7.1.0 → 7.2.0 (#1350), merged into this branch.
