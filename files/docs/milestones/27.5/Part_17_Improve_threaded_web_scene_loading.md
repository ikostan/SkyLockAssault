<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Improve threaded web scene loading

## PR Summary

**Title:** Improve threaded web scene loading  
**PR:** [#1478](https://github.com/ikostan/SkyLockAssault/pull/1478)  
**Branch:** `bug-threaded-web-build-starting-a-game-sometimes-never-reaches-gameplay` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1364 – [BUG] Threaded web build: starting a game sometimes never reaches gameplay](https://github.com/ikostan/SkyLockAssault/issues/1364)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `bug`, `web`, `testing`, `performance`, `QA`

### Purpose

On the threaded web build, three game-start tests timed out in Docker: after Start, nothing arrived within 10 s. It looked like a hang.

It was a very slow load. With no GPU, drawing takes nearly all of the browser's time, so the background loader hardly runs, and a load of under 1 s takes over 20 s. This PR lowers the frame rate while such a load runs, which gives the loader time to finish.

Console log of a start before the fix (`Web_test`, no GPU, 2 CPUs, 60 s wait; seconds after Start):

```text
 0.45  Loading started successfully.
24.94  Scene loaded successfully.
24.94  Scene loaded successfully. (ticks: 33926)
25.93  [SWAP TIMING] 1. .instantiate() (ticks: 34916)
25.97  HUD successfully wired to all Data Resources.
```

The stall is in the threaded load, before `Scene loaded successfully.` The router, the 1 s hold and the swap took their normal time.

**What the load time depends on** (`Web_test`, 1280 × 720, no GPU, 2 CPUs):

| Setup | Level load |
|---|---|
| Before the fix | about 23 s |
| `use_sub_threads = false` | about 23 s |
| Drawing turned off during the load | about 0.6 s |
| Capped at 20 FPS from the start | about 3.8 s |
| Capped at 10 FPS from the start | about 0.9 s |
| Window of 480 × 270 | about 0.8 s |
| `Web_thread_off` | about 0.4 s |

**Who is affected:** players without working GPU acceleration, whom the page already warns. At the itch.io embed size (640 × 360) with no GPU, Start to gameplay took about 3 s at 100% display scaling, 22 s at 150% and 30–51 s at 200%. Priority: low.

| Preset | Before | After |
|---|---|---|
| `Web` (players) | With no GPU, a game could take 20 s or more to start | A load still running after 1.5 s is limited to 10 FPS until it settles |
| `Web_test` | Same as `Web`; three game-start tests timed out | Same as `Web`; the tests pass |
| `Web_thread_off`, `Web_benchmark` | No background thread, so not affected | The hold at 100% lasts its full time |

---

## Key Changes

### 1. Frame rate cap for slow web loads (`threaded_scene_loader.gd`)

- `_update_slow_load_cap()` runs every frame. On web, once a load has been running for `SLOW_LOAD_SEC` (1.5 s), it sets `Engine.max_fps` to `SLOW_LOAD_MAX_FPS` (10) and logs it at DEBUG.
- `_lift_slow_load_cap()` puts the previous limit back when the load finishes or fails, and when the screen is removed (`_exit_tree()`). If something else changed the limit in the meantime, the newer limit stays.
- A limit of 10 FPS or lower that is already set is left alone.
- It sits in the shared loader, so it covers the loading screen and the splash screen.

### 2. Completion hold on the real clock (`_wait_completion_hold()`)

The hold used a `SceneTreeTimer`, which is charged the whole frame it is created in. After a 100 ms frame, the 1.0 s hold ended after 883 ms. It now reads the clock and always lasts its full time.

### 3. Time limits (`scene_transition_lifecycle_test.py`, `scene_transition_invariants_test.py`)

`_start_sla_ms()` allows 5000 ms for a game start on a threaded build. On the normal build, the limits stay at 2500 ms (PW-TRANS-01, lifecycle suite) and 3500 ms (the other three). A threaded build is recognized by `PThread` in `index.js`: 38 matches in `Web_test`, 0 in `Web_thread_off`.

### 4. Tests

**No test case was removed.**

- **GUT, `test_threaded_scene_loader.gd`: 19 → 30 tests.** The hold after a slow frame; the cap on slow, fast, failed, removed and non-web loads; limits set before or during the cap; the limit is back before the scene swap. `after_each()` lifts the cap, so a failed test can't pass it on.
- **gdUnit4, `test_loading_screen.gd`: 19 tests, as before.** Three tests waited a fixed 1.1 s for a 1.0 s hold. They now wait for a new scene and fail if none appears.
- **CI, `tests/ci/test_scene_transition_sla.py`: 2 new tests, 3 runs.** Each build gets its limit, and a missing `index.js` is an error.

---

## Design Decisions

- **10 FPS, not 20.** At 20 FPS the load still took about 3.8 s.
- **Only after 1.5 s**, so normal loads keep their full frame rate.
- **Web only.** The slowdown was measured on web; other platforms are unchanged.
- **The hold was fixed, not the test's lower limit.** The 883 ms hold failed PW-HOLD-01, which needs at least 900.
- **A higher limit for threaded builds only**, so the normal build, which CI tests, is still held to 2500 ms.
- **`allow_hidpi=false` was tried and rejected.** It cut the 22 s start at 150% scaling to about 4 s, but makes the picture softer for everyone with a scaled display.
- **Out of scope:** an in-game resolution setting. On itch.io the page sets the size, and players would only reach the setting after the slow load.

**Behavior changes to expect:**

- With no GPU, the loading bar moves in small jumps for about a second, instead of the load taking 20 s or more.
- With a working GPU, a load under 1.5 s looks the same as before.

---

## Verification

| Check | Result |
|---|---|
| Docker (project image, 16 CPUs, no GPU), `Web_test`, PW-TRANS-01, PW-TRANS-07 and PW-HOLD-01, 10 runs, before the fix | 24 of 30 timed out, 5 passed |
| Same, with the fix as first pushed (`8377ef5`) | **30 of 30 passed** |
| Local, no GPU, 2 CPUs, `Web_test` with the review fixes: the 6 game-start and hold tests | 6/6 |
| Local, same tests on `Web_thread_off` | 5/6: PW-TRANS-01 took 2567 ms (limit 2500) on this slow machine; it passes in CI |
| Local, `Web_thread_off`, 10 starts before and after | 2224 ms and 2238 ms on average |
| Local, full GUT suite on `8377ef5` | 1517/1517 |
| Local, with the review fixes: `test_threaded_scene_loader.gd`, `test_loading_screen.gd`, `test_scene_transition_sla.py` | 30/30, 19/19, 3/3 |
| itch.io build before the fix, Intel Arc 140T | 10 of 10 confirmed starts reached gameplay |
| Performance Benchmark on `8377ef5` and `51d3c64`, desktop and web, against the baseline from `12f15bc` (`main`) | 0 regressions. 2 warnings, both on web on `51d3c64`: frame interval p95 47 ms (baseline 37.4) and average node count +3% |
| CI on `8377ef5` ([#3555](https://github.com/ikostan/SkyLockAssault/actions/runs/51228369122)) | Every job passed, benchmarks included; the run itself shows as cancelled after a newer push |
| CI on `51d3c64` ([#3560](https://github.com/ikostan/SkyLockAssault/actions/runs/51235839613)) | **Success, 21 min 11 s.** Passed: GDScript docstrings and lint, GUT, gdUnit4, CI/CD Infrastructure Tests (2 jobs), Browser Functional Tests (build and 3 shards), Performance Benchmark (desktop and web) |

**Breaking the code on purpose** (local copies, undone after each run):

| Change | Fails |
|---|---|
| Hold back on a `SceneTreeTimer` | `test_slow_frame_before_hold_does_not_shorten_it` |
| `_process()` doesn't call the cap | `test_process_applies_slow_load_cap` |
| Limit not restored when the screen is removed | `test_slow_web_load_restores_frame_rate_when_screen_is_removed` |
| Web check left out | `test_slow_load_outside_web_keeps_frame_rate` |
| Loader takes over an equal limit | `test_slow_web_load_does_not_claim_an_equal_existing_limit` |
| Cap lifted after the swap | `test_process_restores_frame_rate_before_swapping_loaded_scene` |
| Newer limit overwritten | `test_slow_web_load_keeps_a_limit_set_during_the_cap` |
| `index.js` errors ignored | `test_start_sla_rejects_missing_export_script` |
| Wrong marker for threaded builds | `test_start_sla_matches_export` (both cases) |

---

## Review

- **@coderabbitai**: 2 inline findings, both minor and valid, fixed in `bde4061`: a fixed 1.1 s wait in LS-TRANS-03 (three other tests had the same wait and were fixed too), and test cleanup that could pass on a wrong frame rate limit.
  - It also asked to verify the `PThread` marker (checked on both exports, see Key Changes 3) and to fill in the description (done).
  - Wrote 5 more test runs on request (`07dd0c3`). Reviewed by @claude: all kept.
- **@sourcery-ai**: skipped the first push (monthly line limit), then 4 findings, all medium.
  - No failure logs in the PR: answered with the log above.
  - A newer frame rate limit could be overwritten; fallback tests could pass without a scene change; the invariants suite still had 3500 ms on the threaded build. All fixed in `f61ef28`.
  - Its issue check says the itch.io result has to be checked by hand and the logs are missing. Both are in [the comment on #1364](https://github.com/ikostan/SkyLockAssault/issues/1364#issuecomment-7976285311).
- **@qodo-code-review**: 3 findings.
  - The scene wait could pass too early: fixed in `f61ef28`.
  - Low: the comment above the time limits misdescribed the 1.5 s. Valid; reworded together with this note.
  - CI never runs a game start on the threaded build. Valid; **open by choice**, see Known Limitations.
- **@deepsource-io**: 3 style findings: a long comment line (fixed by @copilot in `43e9181`) and two missing docstrings (`f61ef28`). Its autofix tidied one import (`51d3c64`).

---

## Known Limitations / Follow-ups

- **CI doesn't start a game on the threaded build.** Threaded Boot Check only checks that it boots, so the 5000 ms limit applies only to local runs. Adding game-start tests to that job was considered and left out for now.
- **The 10-run Docker check was on the first version of the fix.** The only change to game code since then keeps a newer frame rate limit.
- **10 itch.io starts, not the 15 in #1364.** The cause and priority were settled another way.
- **Weak GPUs weren't tested**, only no GPU and an Intel Arc 140T.
- **The benchmark doesn't measure this fix.** It covers gameplay, and `Web_benchmark` has no threads. The two web warnings look like runner noise: `8377ef5` had a p95 of 32.1 ms, better than the baseline, and the only game code changed in between is one check that runs when a load ends. A frame rate cap left on by mistake would show about 100 ms.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Loader. | <ul><li>Two constants, the cap, its restore, the web check and the real-clock hold.</li></ul> | `scripts/ui/screens/threaded_scene_loader.gd` |
| Loader tests. | <ul><li>11 new GUT tests and safer cleanup.</li></ul> | `test/gut/test_threaded_scene_loader.gd` |
| Loading screen tests. | <ul><li>Three tests wait for a new scene, not a fixed time.</li></ul> | `test/gdunit4/test_loading_screen.gd` |
| Time limits. | <ul><li>`_start_sla_ms()`, used by four game-start tests.</li></ul> | `tests/scene_transition_lifecycle_test.py`, `tests/scene_transition_invariants_test.py` |
| Build detection tests. | <ul><li>2 tests (3 runs), no game needed.</li></ul> | `tests/ci/test_scene_transition_sla.py` |

**Where to start:** `_update_slow_load_cap()`, `_lift_slow_load_cap()` and `_wait_completion_hold()` in `threaded_scene_loader.gd`. Everything else is tests.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1364> | itch.io result recorded, and the priority set from it | ⚠️ | Recorded on the issue, priority low. 10 starts instead of 15. |
| <https://github.com/ikostan/SkyLockAssault/issues/1364> | The stalling step identified from console logs | ✅ | The threaded load; log in Purpose. |
| <https://github.com/ikostan/SkyLockAssault/issues/1364> | Fixed, with loader tests, and the three tests pass 10 times in a row on `Web_test` in Docker at 16 CPUs | ✅ | 30 of 30 on `8377ef5`; 11 new GUT tests. |
| <https://github.com/ikostan/SkyLockAssault/issues/1364> | If it's only the test environment: documented | N/A | The loader was fixed. |
| <https://github.com/ikostan/SkyLockAssault/issues/1364> | No existing test cases removed | ✅ | Tests were only added or reworked. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Reported #1364, with the failing runs, possible causes and the investigation plan this PR followed.
  - Picked it from the five open issues left in the milestone and approved the investigation, then the fix.
- **Decisions**
  - Proposed the project's own Docker image as the test environment.
  - Approved the fix after the trial run, and the final wording of the comment on #1364.
  - Questioned whether the game is playable without a GPU, and pointed out that the itch.io embed is 640 × 360. Both changed the impact and lowered the priority.
  - Raised an in-game resolution setting, and kept it and the threaded CI job out of this PR.
- **Testing**
  - Built the image and ran both Docker checks on local hardware: the old code against a trial fix, then the real fix.
  - Gave access to the itch.io build for the start check on a real GPU.
- **Review triage and CI**
  - Went through the findings of all bots, applied the fixes (`bde4061`, `f61ef28`), answered Sourcery and resolved the threads.
  - Had @coderabbitai write extra tests, then had them reviewed before keeping them.
- **Coordination**
  - Created the branch, committed the change (`8377ef5`) and opened #1478.
  - Controls the pushes, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.6)**: the cause and its measurements;
- **@coderabbitai**: 2 valid findings; 5 more test runs (`07dd0c3`).
- **@sourcery-ai**: checked #1364; 4 findings, 3 of them fixed in code and 1 answered with the log.
- **@qodo-code-review**: 3 findings, 2 fixed and 1 left open by choice.
- **@copilot**: shortened the comment DeepSource flagged (`43e9181`).
- **@deepsource-io**: static analysis; 3 style findings, all fixed, and an import autofix (`51d3c64`).
