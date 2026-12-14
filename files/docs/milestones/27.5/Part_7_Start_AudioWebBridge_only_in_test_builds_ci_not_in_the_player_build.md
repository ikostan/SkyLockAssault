<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Start AudioWebBridge only in test builds (ci), not in the player build

## PR Summary

**Title:** Restrict audio web bridge to test builds  
**PR:** [#1371](https://github.com/ikostan/SkyLockAssault/pull/1371) (open)  
**Branch:** `1190-task-start-audiowebbridge-only-in-test-builds-ci-not-in-the-player-build` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1190 – [TASK] Start AudioWebBridge only in test builds (ci), not in the player build](https://github.com/ikostan/SkyLockAssault/issues/1190)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `refactoring`

### Purpose

Sub-task 6a of #1184. `AudioWebBridge` (autoload) exists only for Playwright: it registers 14 `window.*` callbacks for the hidden Audio test controls, shows and hides those controls, and copies every volume and mute change into them with `eval()`. Its `_ready()` checked only for `web`, so it also ran in the player build (`Web`, itch.io) and in `Web_benchmark`.

This PR starts the bridge only when both `web` and `ci` are present. Every other build frees it in `_ready()`, as desktop already did. The game doesn't need the bridge: every caller in `audio_settings.gd` checks that it exists, and `AudioManager` does all the audio work.

| Preset | Feature tags | Before | After |
|---|---|---|---|
| `Web` (players) | none | bridge runs: 14 callbacks, 2 `AudioManager` connections, `eval()` on every volume and mute change | no bridge |
| `Web_benchmark` | `benchmark` | bridge runs | no bridge |
| `Web_test` | `ci` | bridge runs | no change |
| `Web_thread_off` | `ci` | bridge runs | no change |
| Desktop | none | bridge frees itself | no change |

---

## Confirm-first results

- **#1187 and #1189 are merged: confirmed.** #1187 by #1354, #1189 by #1359.
- **Line numbers in #1190 had moved:** the autoload is at `project.godot:37` (not `:38`), `_ready()` was at `audio_web_bridge.gd:83-103` (not `:39-58`), and the callers are at `audio_settings.gd:148-157`, `:227-229` and `:419-421` (not `:160`, `:179`, `:205`, `:485`, `:524`).
- **Every caller checks that the bridge exists: confirmed.** `if _audio_web_bridge:` (open), `is_instance_valid(_audio_web_bridge)` (`_cleanup()`), `if web_bridge and web_bridge.has_method("sync_all_to_dom")` (Reset).
- **The issue missed one test double.** Besides the three fake `OSWrapper`s it names, `WebOSWrapper` in `test_audio_web_bridge.gd` (used by AWB-21 and later) also returned true only for `"web"`, so those tests would have seen the bridge free itself. It was rewritten the same way.

---

## Key Changes

### 1. The gate (`scripts/system/audio_web_bridge.gd`)

- `_ready()` frees the node and returns unless `os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")`. The check runs before `get_interface("window")`, so a freed bridge never touches JavaScript or `AudioManager`.
- Header and `_ready()` docs: the bridge is test-only and starts only in web test builds.
- `RESET_BUTTON_ID` and `RESET_CALLBACK_NAME` get their own doc comments (`19604db3`). The Back and Reset constants were written as pairs under one comment in #1187; the docs parser fixed in #1369 now checks constants, so the changed-files check failed on them.

### 2. Caller comment (`scripts/ui/menus/audio_settings.gd`)

- `_audio_web_bridge` is now described as null outside web test builds, including the player build. No code change.

### 3. Test doubles: rewritten, not dropped

The fake `OSWrapper` in each file now returns true for `"web"` or `"ci"`:

- `test_audio_web_bridge_dom_sync.gd` (`MockOSWrapper`)
- `test_toggle_mute_pipeline.gd` (`MockOSWrapper`)
- `test_unmute_from_zero.gd` (`MockOSWrapper`)
- `test_audio_web_bridge.gd` (`WebOSWrapper`, not named in #1190)

The doubles stubbed with `to_return(true)` already report every feature, so `_create_active_bridge()`, `_create_spy_bridge()` and AWB-02 needed no change. AWB-01 ("not web") is unchanged.

### 4. New tests

**`test/gut/test_audio_web_bridge.gd`, section "TEST-BUILD GATE (#1190)"**

- `FeatureOSWrapper`: reports exactly the tags it is given, so a test stands in for one preset.
- **AWB-33** `test_tc_awb_33_web_and_ci_starts_bridge` (2 cases: `web`+`ci`, and `web`+`ci`+`threads` from @coderabbitai): the bridge stays, registers all 14 `window.*` callbacks by name and connects to `volume_changed` and `mute_toggled`.
- **AWB-34** `test_tc_awb_34_without_web_and_ci_frees_bridge_untouched` (5 cases: `web`, `web`+`benchmark`, `ci`, none, `web`+`ci_preview`): the bridge is queued for deletion with no `get_interface()`, no `create_callback()`, no window and no callbacks, no `AudioManager` connections, and a later volume or mute signal runs no `eval()`. One frame later the node is freed (@coderabbitai).

**`test/gut/test_audio_settings_lifecycle.gd`, section "PLAYER WEB BUILD WITHOUT THE BRIDGE (#1190)"**

- `PlayerWebOSWrapper`: reports `web` only.
- **ASL-18** `test_asl_18_player_web_build_works_without_bridge`:
  - the real `AudioWebBridge` is added at `/root` with player-build tags; it is queued for deletion and gone after one frame;
  - Audio opens on web with no bridge, with initial focus on the Master slider;
  - Reset puts a changed Music bus back to its default volume and mute, in `AudioManager` and on the slider (within one slider step: `step` is 0.033, so 1.0 shows as 0.99);
  - Back closes Audio and shows Options;
  - no `eval()` names any of the 14 Audio overlay IDs (matched as `'id'`, the way `getElementById()` quotes it);
  - it saves to its own config file and puts back the config path, the bus states and `_last_audible_volume` (Reset's `save_volumes()` rewrites that).

---

## Design Decisions

- **One gate in `_ready()`, nothing else.** #1190 asked for this: the callers already handle a missing bridge, so the player build takes the same path as desktop, which is already tested.
- **`ci` is the test-build marker.** It is saved in `Web_test` and `Web_thread_off` (#1189) and injected by `inject_ci_flag.py`. `Globals` already uses it to tell test builds from production.
- **ASL-18 uses the real bridge script.** A double would test only the menu; the real script also proves that the bridge frees itself with player tags before Audio opens.
- **The 14 IDs in ASL-18 are written out.** The test doesn't read the bridge's `BUS_DOM`, so a bad edit to that table can't hide a leak.
- **ASL-18 doesn't check the Options overlay JavaScript.** `SettingsMenuBase` still sends it on any web build; gating it on `ci` is sub-task 6b (#1191).
- **Out of scope (#1190):** the menus' `window.*` callbacks (#1191); the `globals.gd` test signals and `web_telemetry_adapter.gd` (decided with #1191, done in #1192); removing the overlay HTML from the player page (#1193).

**Behavior changes to expect:**

- `Web` (players) and `Web_benchmark`: no `AudioWebBridge`, no audio `window.*` callbacks, no `eval()` on volume and mute changes. Audio itself doesn't change.
- `Web_test`, `Web_thread_off` and desktop: no change.

---

## Verification

| State | Result |
|---|---|
| Local GUT, full suite, `main` at `b1aa76f` (Godot 4.7.1, GUT 9.7.1, headless) | 1474/1474 |
| Local GUT, full suite, with this change | 1477/1477 (+AWB-33, AWB-34, ASL-18; nothing dropped) |
| Local GUT, full suite, with @coderabbitai's `5c7f1e7` | 1477/1477, no freed-object errors |
| Local gdformat, gdlint (changed scripts) | Pass |
| Local `validate_gdscript_docs.py` (changed scripts, after `19604db3`) | Pass |
| CI at `e928b1a2` | GDScript Docstring Contract failed (`RESET_BUTTON_ID`, `RESET_CALLBACK_NAME`); everything else passed |
| CI at `19604db3` | All green: Browser Functional Tests (Build Web Artifact, Core Web Flows, CI & Security, Threaded Boot Check), Performance Benchmark (Desktop, Web), GUT, gdUnit4, lint and format, docstring contract |
| CI at `5c7f1e7` (head) | gdUnit4, lint and format, docstring contract pass; GUT was still running at the time of writing. Browser tests and the benchmark didn't rerun: only test files changed after `19604db3` |

**Breaking the code on purpose** (local copy, undone after each run):

| Change | Fails |
|---|---|
| Gate back to `web` only | AWB-34 (`web` case), ASL-18 |
| An `eval()` writing `music-slider` added to ASL-18 | ASL-18 ("No Audio overlay JavaScript (music-slider)") |

**Still to run by hand** (#1190 test matrix): `Web_thread_off` headless, headed, `run_pipeline.sh` and the docker-compose nginx run; the local `Web` export check (sliders, mute buttons, Reset, Back, `window.changeMasterVolume` is `undefined`, no console errors); the same check on itch.io after the deploy from `main`.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| CI (GDScript Docstring Contract) | `RESET_BUTTON_ID` and `RESET_CALLBACK_NAME` missing docstrings (`e928b1a2`) | Fixed: one doc comment per constant (`19604db3`). Pre-existing since #1187; caught now because #1369 made the parser check constants. |
| Sourcery | Medium: ASL-18 checked only 4 of the 14 Audio overlay IDs, so a leak to `music-slider` would pass | Fixed: all 14 IDs, matched as `'id'` (`fb7d9db5`). Confirmed by Sourcery. |
| CodeRabbit | Minor: Reset's `save_volumes()` rewrites `_last_audible_volume`; ASL-18 didn't put it back | Fixed: copied before and restored last (`e53c462c`). |
| CodeRabbit | Generated tests (`5c7f1e7`): extra tag case in AWB-33, `ci_preview` case and freed check in AWB-34 | Kept after review. The `ci_preview` case tests only the double's exact matching (real `OS.has_feature()` matches whole tags too); harmless. |
| CodeRabbit | Pre-merge check: Description check failed | Open: the PR description still holds the empty template. It can be filled in from this note. |
| Sourcery | Linked-issue check at `5c7f1e7`: 4 of 7 met, 3 to check by hand | The 3 by-hand items are the confirm-first step (done, see above), the preset matrix and the itch.io check. |
| DeepSource | Static analysis of `b1aa76f...5c7f1e7` | Grade A, no issues. |
| Qodo | Reviews paused for this account | No review. |
| @claude (Opus 5.5), final review | The license header (`Copyright` and `SPDX-License-Identifier` lines) is missing from `audio_web_bridge.gd`: the header snippet given in this session started at line 3 and was pasted over lines 1–5 | **To fix before merge:** put the two lines back at the top of the file. |
| @claude (Opus 5.5), final review | The ASL-18 line for the file header landed above the new section in `test_audio_settings_lifecycle.gd`, not in the header list after ASL-14 to ASL-17 | **To fix before merge:** move the two `## ASL-18 ...` lines up to the header. |

---

## Known Limitations / Follow-ups

- **Before merge:** restore the license header in `audio_web_bridge.gd`, move the ASL-18 header lines, fill in the PR description.
- **By-hand rows of the #1190 matrix** are still open (see Verification).
- **The player build still sends the menus' overlay JavaScript** (Options buttons, and the other settings menus' callbacks). That is #1191 (6b); `globals.gd` and `web_telemetry_adapter.gd` follow in #1192.
- **The player page still holds the Audio test controls**, now unused there. #1193 removes them once #1191 and #1192 are done.
- **#1190's text** still has the old line numbers and lists three test doubles, not four.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Gate. | <ul><li>`_ready()` frees the bridge unless both `web` and `ci` are present.</li><li>Header and `_ready()` docs; one doc comment per Back/Reset constant.</li></ul> | `scripts/system/audio_web_bridge.gd` |
| Caller comment. | <ul><li>`_audio_web_bridge` is null outside web test builds.</li></ul> | `scripts/ui/menus/audio_settings.gd` |
| Test doubles. | <ul><li>Fake `OSWrapper`s report `web` and `ci`.</li></ul> | `test/gut/test_audio_web_bridge_dom_sync.gd`, `test/gut/test_toggle_mute_pipeline.gd`, `test/gut/test_unmute_from_zero.gd`, `test/gut/test_audio_web_bridge.gd` |
| Gate tests. | <ul><li>AWB-33 (web test build), AWB-34 (every other tag set, freed untouched).</li></ul> | `test/gut/test_audio_web_bridge.gd` |
| Player-build menu test. | <ul><li>ASL-18: real bridge frees itself; Audio opens, resets and goes Back with no Audio overlay JavaScript.</li></ul> | `test/gut/test_audio_settings_lifecycle.gd` |

**Where to start:** the `_ready()` gate in `audio_web_bridge.gd` (one line), then AWB-34, then ASL-18. The four test-double edits are mechanical.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1190> | `AudioWebBridge` starts only when both `web` and `ci` are present | ✅ | Key Changes 1; AWB-33, AWB-34. |
| <https://github.com/ikostan/SkyLockAssault/issues/1190> | The player build has no audio `window.*` callbacks | ✅ | AWB-34 (`web` case) and ASL-18. To confirm by hand on the `Web` export and on itch.io. |
| <https://github.com/ikostan/SkyLockAssault/issues/1190> | Every row in "Every preset, every flow" passes | ❌ | CI rows pass (`19604db3`). The `Web_thread_off` local runs, the `Web` export check and the itch.io check are still by hand. |
| <https://github.com/ikostan/SkyLockAssault/issues/1190> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ✅ | No test dropped. GUT 1477/1477 locally; gdUnit4 and Playwright pass in CI. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Designed the #1184 epic and split the test-only GDScript into 6a (#1190, audio bridge), 6b (#1191, settings menus) and #1192 (main menu, pause menu, `Globals`, telemetry), ahead of the player-page strip (#1193).
  - Filed #1190 with the confirm-first steps, the one-line implementation plan, the behavior table, the out-of-scope list and the "every preset, every flow" test matrix.
  - Ordered the work so #1190 starts only after #1187 and #1189, which made the `ci` tag available in both test presets.
- **Implementation**
  - Opened #1371 and applied and committed every change: the gate, docs and tests (`e928b1a2`), the docstring fix (`19604db3`), the full-overlay check (`fb7d9db5`) and the `_last_audible_volume` restore (`e53c462c`).
- **Review**
  - Brought each finding to the session as it appeared: the failed docstring check, Sourcery's leak finding and CodeRabbit's `_last_audible_volume` finding.
  - Requested CodeRabbit's unit-test generation (`5c7f1e7`) and had the generated tests reviewed before keeping them.
  - Asked for the full updated ASL-18 test instead of a partial edit, and pushed for short, exact instructions (which file, which lines).
  - Asked for a full PR review before writing this note.
- **CI investigation**
  - Spotted the GDScript Docstring Contract failure on the first push and shared the log naming both constants.
- **Coordination**
  - Kept the PR to #1190 only, controlled every push, and kept #1191–#1193 for their own PRs.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first:** checked #1187 and #1189, re-checked the line numbers and callers, found the fourth test double.
  - **Verification:** ran the full GUT suite on Godot 4.7.1 before and after each change, broke the code on purpose for each new check, and ran gdformat, gdlint and the docs validator.
  - **Review:** reviewed CodeRabbit's generated tests and the final PR, and wrote this note.
- **@sourcery-ai**
  - Reviewed the PR: 1 medium finding (ASL-18 ID coverage), fixed in `fb7d9db5` and confirmed.
  - Posted the summary, the reviewer's guide and the linked-issue check (4 of 7 at `5c7f1e7`).
- **@coderabbitai**
  - Reviewed `19604db3`: 1 minor finding (`_last_audible_volume`), fixed in `e53c462c`.
  - Generated the extra AWB-33 and AWB-34 cases and the freed check (`5c7f1e7`).
  - Posted the summary; flagged the unfilled PR description (pre-merge check).
- **@deepsource-io**
  - Static analysis of `b1aa76f...5c7f1e7`: grade A, no issues.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
