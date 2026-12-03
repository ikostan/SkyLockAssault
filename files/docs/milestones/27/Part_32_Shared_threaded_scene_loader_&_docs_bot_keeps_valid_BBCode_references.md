<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Shared threaded scene loader & docs bot keeps valid BBCode references

---

## PR Summary

**Title:** Merge the loading and splash screens loader logic into one shared script  
**PR:** [#1287](https://github.com/ikostan/SkyLockAssault/pull/1287)  
**Branch:** `merge-the-loading-and-splash-screens-loader-logic-into-one-shared-script` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1183 – [FEATURE] Merge the loading and splash screens' loader logic into one shared script](https://github.com/ikostan/SkyLockAssault/issues/1183)
- [#1286 – [FEATURE] Docs bot: keep valid BBCode references, and check docstrings on PRs](https://github.com/ikostan/SkyLockAssault/issues/1286)

**Milestone:** Milestone 27: Audio feedback fixes, architecture refactor & performance validation  
**Labels:** `enhancement`, `refactoring`

### Purpose

Two changes in one PR:

- **#1183** (sub-issue of #621, Region 6): `loading_screen.gd` and `splash_screen.gd` each had their own copy of the same threaded loader, and the copies had drifted apart (#1167 was a fix that reached only one of them). Both screens now extend one `ThreadedSceneLoader` and only set their values. Nothing changes for the player.
- **#1286**: the docs bot's PR #1285 fixed two broken docstrings but also turned valid `[method]` and `[signal]` references into plain words, and nothing stopped it. The generator now rejects a response that drops a valid reference and retries with the list. The two broken docstrings are fixed by hand, and PR checks now run the docs validator on changed scripts, so contract breaks are caught on the PR that adds them.

---

## Confirm-first results (#1183)

Checked against `main` (`290c89f`) before any code changed.

- **Baseline:** full GUT suite 1,352/1,352; gdUnit4 `test_loading_screen.gd` 19/19.
- **What each screen does today** (from the code; the merge keeps both):

| | Loading screen | Splash screen |
|---|---|---|
| Minimum time | 0.3 s on web, 0.2 s elsewhere | 1.0 s |
| Bar speed | 120 per second | 50 per second |
| Hold at 100% | 1.0 s, ignores time scale | None |
| Scene swap | Manual (`instantiate()`, `add_child`, `queue_free()`) | `change_scene_to_packed` |
| Load request | `ResourceLoader.exists()` check, sub-threads on | No check, no sub-threads |
| Empty path at start | Error; falls back to the main menu at transition | Loads `DEFAULT_STARTUP_SCENE` |

- **Ticks lines:** only PW-HOLD-01 (`tests/telemetry_and_hold_test.py`) reads `Scene loaded successfully. (ticks: N)` and `[SWAP TIMING] 1. .instantiate() (ticks: N)`. The CI benchmark doesn't.
- **Decisions (asked before coding):**
  - The splash screen keeps `change_scene_to_packed`; the swap method is a setting.
  - The loading screen gets the forward-only bar and the `PackedScene` check.
  - Each screen keeps its own load request (exists check and sub-threads on the loading screen only), so boot loading doesn't change.
- **The issue text was out of date after #1167:** the splash suite has 18 GUT cases (not 10); `resolved_next_scene` is no longer a leftover (the splash code polls it and its tests use it), so it became the shared target path; `load_scene_with_loading()` is at `globals.gd:581-593`.

---

## Key Changes

### 1. Shared loader (`scripts/ui/screens/threaded_scene_loader.gd`, new)

- `class_name ThreadedSceneLoader extends Control`, built on the splash screen's four steps: `_start_load()`, `_poll_resource_backend()`, `_update_presentation_handler()`, `_evaluate_transition_router()`, then `_change_to_next_scene()`.
- Settings, set by subclasses in `_init()`: `min_load_time`, `presentation_speed` (still `@export`), `completion_hold_sec` (0 = no hold), `use_manual_swap`, `log_swap_timing`, `fallback_scene`, `empty_path_uses_fallback`, `check_path_exists`, `use_sub_threads`, `label_prefix`, `progress_bar_path`, `label_path`, and the per-screen messages `request_failed_message`, `empty_target_message`, `empty_target_log_level`.
- **Overridable getters** (`faddd0b`): `_get_progress_bar()` and `_get_label()` find the bar and label from the node paths; a subclass can override them.
- **Optional label** (`413a60f`): with no `label_prefix`, the label is never written, so a missing Label node is fine (`get_node_or_null()`). A screen that shows a prefix still requires it.
- `_request_threaded_load()`, `_change_scene_to_file()`, `_change_scene_to_packed()` and the new `_swap_in_scene_manually()` stay separate methods, so tests can stub them.

### 2. The two screens

- `loading_screen.gd` (144 → 22 lines) and `splash_screen.gd` (180 → 24 lines): `extends ThreadedSceneLoader` plus their values.
- The `.tscn` files, node trees, UIDs, `Globals.load_scene_with_loading()` and `run/main_scene` are unchanged.

### 3. Reference check in the docs generator (`update_gdscript_docs.py`)

- `find_dropped_references()`: every `[method]`, `[signal]`, `[member]`, `[constant]` and `[enum]` link in the old docstring must still be in the new one. `find_response_problems()` reports a dropped link, so it goes back to Gemini with the other problems; after 3 failed attempts the run fails closed, as before.
- **What counts as a link** (`67828ad`, `8871b29`): `validate_and_tokenize_bbcode()` now records each valid link as `(kind as written, target)` in `DocumentationPayload.references`, and `_semantic_refs()` counts those. The check reads links at the tokenizer's own token boundaries, so it never disagrees with the validator. It replaced `RE_SEMANTIC_REF` and `RE_CODE_SPAN`. In practice:
  - The tag kind matches in any case (`[METHOD x]` survives as `[method x]`); the target must match exactly.
  - A link wrapped over two doc lines, or with whitespace before `]`, still counts.
  - Text inside `[code]...[/code]` is not a link, nor is anything after an unclosed `[code]`.
  - A target that breaks its tag's grammar (`[method OtherResource..save]`) is not a link, and no link is formed across a code span or another token (`[method save_input_[code]x[/code]mappings]`, `[i [method x]]`).
- **Each copy counts** (`d5b430c`): a target linked twice must keep both; a partial loss is reported as `[member x] (kept 1 of 2)`.
- **Stale links** (prompt rule 10; `80ef1d2d`): a link into this file may be dropped once its target name is gone from the file's code. Code means no comments (`strip_gdscript_comments()`), no string contents, and no `other.name` (another object's member, unless after `self.` or `super.`). A link qualified with the file's own `class_name`, inner class or enum points into the file; any other qualified link (`[method Settings.save]`) must always survive.
- **Checked as written:** the new text is built with `format_doc_lines()` (`e096ed1`), so a link Gemini puts only in a field that isn't written (returns on a void function or a non-function, parameters on a constant) counts as dropped. It's wrapped with the declaration's indentation (`9557c0a`, `declaration_indent()`, shared with `prepare_file_change()`).
- Prompt rule 13: keep existing references unchanged, always keep a reference to another class, and fix only the broken parts (`[InputMap]` → `[code]InputMap[/code]`, a `[param x]` in a summary or description → `[code]x[/code]`).
- `requirements-docs.txt`: `pydantic` 2.10.6 → 2.14.4.

### 4. The two broken docstrings

- `settings.gd` `rebind()`: `[param unbind_from]` in the description → `[code]unbind_from[/code]`; `[InputMap]` → `[code]InputMap[/code]`. `[method save_input_mappings]` and `[signal bindings_changed]` are kept.
- `input_remap_button.gd` `cancel_listening()`: `[InputMap]` → `[code]InputMap[/code]`.
- The full-tree `validate_gdscript_docs.py` run now passes.

### 5. Docs check on PRs (`lint_test_on_pull.yml`)

- New job `gddocs` ("GDScript Docstring Contract"), on the `gdscript` filter, read-only, 10-minute timeout, `ubuntu-24.04`.
- It diffs the PR merge commit against `pull_request.base.sha`, keeps changed (not deleted) `.gd` files under `scripts/{core,entities,managers,resources,system,ui}`, and runs the validator on them. With none, it passes and says so.
- `git diff -z` with a NUL-delimited `mapfile` (`dce86f0`), so non-ASCII names, spaces and newlines in paths are checked too.
- A failed `git diff` or an empty `BASE_SHA` fails the step (`fca60f4`): each command runs on its own line, not inside `< <(...)`, so `set -e` sees the failure.
- Same pinned dependencies as the docs bot (`requirements-docs.txt`), with a 5-minute step timeout on the install.

### 6. Tests

**No test case was removed.** The hold test was rewritten twice during review, to check the stricter behavior. CodeRabbit added 4 tests (`d4bd116`); its additions are marked *(CodeRabbit)*.

- **New GUT `test/gut/test_threaded_scene_loader.gd` (19):**
  - A hold of 0 swaps at once; a hold above 0 waits. The hold test starts its clock from the frame delta the hold timer is charged, and checks every frame against measured time (`6da846f`; Design Decisions).
  - `use_manual_swap` picks the swap path; a failed load ignores it.
  - A custom `fallback_scene` is used when the path is empty, at start and at transition.
  - Each screen's settings, node paths and label behavior; overridden getters supply the bar and label; a missing label is fine without a prefix and an error with one.
  - Both screens' log lines word for word, including the two ticks lines in order.
  - *(CodeRabbit)* The hold runs on real time at `time_scale` 0.01 and keeps the original destination; a missing `PackedScene` at swap time loads the resolved file.
- **gdUnit4 `test_loading_screen.gd` (19) and GUT `test_splash_screen.gd` (18):** unchanged, all pass.
- **pytest `test_update_gdscript_docs.py` (246 → 357):** the dropped-reference check and its retry loop, including the #1285 rewrite; `strip_gdscript_comments()` and `code_names_in()`; stale, local-qualified and external links; any-case kinds; copy counts; code spans; wrapped links; whitespace before `]`; unclosed `[code]`; invalid targets; links split by tokens; fields that aren't written; the declaration's indentation. *(CodeRabbit)* a round trip through `prepare_file_change()` that drops a dead local link and retries for an external one.
- **pytest `test_docstrings_workflow.py` (14 → 38):** the `gddocs` job's trigger, permissions, timeout, runner, checkout, base commit and pins; no job needs it; and its real script run in a throwaway clone: a contract break fails in each of the six subtrees, a valid change passes and is listed, a break in an earlier PR commit still fails, unchanged files aren't checked, files outside the subtrees, deleted files and empty PRs pass, unusual file names are checked, and a failed diff fails. The `python` the step runs keeps a virtual environment (`7e4353d`). *(CodeRabbit)* a file name with a newline.
- **`test_workflow_policies.py`:** `lint_test_on_pull.yml` added to the policy list, so `gddocs` and its install step must keep their timeouts.

---

## Design Decisions

- **Subclasses set values in `_init()`, not `_ready()`.** The base's `_ready()` already uses them; `@onready` node lookups read the node paths, through the getters.
- **The splash screen's log lines and the loading screen's stay different where they were.** The request-failure and empty-target messages are settings (with `{path}` / `{error}` placeholders), so neither screen's text changed. The ticks lines are behind `log_swap_timing`, on for the loading screen only.
- **The loading screen polls the path it saved in `_ready()`**, not `Globals.next_scene` every frame. `test_splash_screen.gd` requires that a change to the global mid-load doesn't redirect it.
- **The hold test measures time from the frame delta.** A `SceneTreeTimer` is charged the whole delta of the frame it is created in, which is how long the previous frame took. Under CI load that passed 0.1 s, so a correct 0.5 s hold swapped 0.38 s in. A fixed margin wasn't enough, and a second timer for the "still pending" check could expire with the hold in one stalled frame.
- **One source of truth for links.** The reference check reads links from the validator's own tokenizer instead of separate regexes. Each regex fix (whitespace, unclosed `[code]`, invalid targets) left another case where the two disagreed.
- **Names in string literals no longer count as code** (`80ef1d2d`, Qodo). A target still declared in the file stays live even when code reaches it only through a string (`connect("x")`), because the declaration itself counts.
- **`gddocs` stands alone.** No job needs it, so a docs break fails the PR without skipping the test jobs.
- **The PR check validates only changed files**, so a contract break already on `main` doesn't fail unrelated PRs. The full-tree run is what the docs bot and this PR's own verification use.

**Behavior changes to expect** (logs only; nothing the player sees):

- The loading screen's bar no longer moves backwards, and a non-scene resource takes the direct-load fallback with `ERROR Loaded resource is null or not a PackedScene.`
- The splash screen now logs `DEBUG Loading started successfully.`
- If `_change_to_next_scene()` is called on the loading screen with no scene and no failure (tests only), it logs the `PackedScene validation failed…` ERROR instead of the `Fallback…` WARNING. It still loads the scene directly.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 v6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do; gdtoolkit 4.5.0; Python 3.13.

| State | Result |
|---|---|
| `main` (`290c89f`), full GUT suite | 1,352/1,352 |
| `main`, gdUnit4 `test_loading_screen.gd` | 19/19 |
| `7d260b4`, full GUT suite | 1,366/1,366 (14 new) |
| `7d260b4`, full gdUnit4 suite | 170/170 (27 suites) |
| CI on `924986b` | All 14 jobs green: GUT 1,369/1,369, gdUnit4 170/170, Core Web Flows 73 passed, CI & Security shard, pytest 1,226, lint, docstring contract, both benchmarks |
| Benchmark on `924986b` | Desktop p95 frame interval 17.06 → 17.03 ms, 0 dropped frames; Web 44.4 → 33.7 ms, dropped frames 1,446 → 121 (not traced to a cause; this PR isn't aimed at performance) |
| `9a4be65c` hold test, 8 parallel runs | 6/8: a correct loader swapped 0.380 s and 0.393 s into the 0.5 s hold |
| `6da846f` hold test, 2 × 8 parallel runs | 16/16; the timer was charged up to 0.099 s |
| `ad586b9` + `67828ad` + `8871b29` (`@dataclass`), `pytest tests/ci` | 1,262 passed; 1 local-only failure (`test_injection_readonly_file` fails as root, also on `main`) |
| Same, GUT loader suite, 8 parallel runs | 19/19 each |
| `validate_gdscript_docs.py`, the 5 changed scripts and the full tree | Pass |
| Black, isort (`--profile black`), yamllint, gdlint | Pass |
| `gdformat --check` on `8871b29` | Fails on `test_threaded_scene_loader.gd` (Known Limitations) |

**Breaking the code on purpose** (local copy, undone after each run):

| Change | Fails |
|---|---|
| `gddocs`: validator call removed | 7 of the 16 workflow tests at the time |
| `gddocs`: `--diff-filter=d` removed | Deleted-file case |
| `gddocs`: subtree filter widened to any `.gd` | Outside-subtree case |
| `gddocs`: diff against `HEAD~1` instead of the PR base | Earlier-commit case |
| Loader swaps 0.05 s into the hold | Both hold assertions |
| A 0.7 s frame right after the hold starts | The `9a4be65c` hold test (a correct loader); the new one passes |
| Reference check before the whitespace fix | 4 whitespace-before-`]` cases |
| Before the unclosed-`[code]` fix | 2 unclosed-span cases |
| Before the grammar check | 3 invalid-target cases |
| Before reading links from the tokenizer | All 7 token-boundary tests |
| `_member_doc_text()` without the indentation | The indentation test |
| `@dataclass` removed from `DocumentationPayload` | 190 of the `tests/ci` tests |

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| Sourcery | Linked-issue check against #1286: 1 of 7 met | Rows 3-7 done here; row 1's inline-comment gap fixed. |
| Sourcery | Medium: inline comments and strings trigger false retries | Comments fixed (`strip_gdscript_comments()`). Strings fixed later with Qodo's finding (`80ef1d2d`). |
| Sourcery | Medium: the leaf name stands in for a valid external target | Fixed (`80ef1d2d`): a link qualified with another class always survives. |
| Sourcery | Medium: repeated references collapse in sets | Fixed (`d5b430c`): each copy counts. |
| Sourcery | Medium: `[code]` examples counted as references | Fixed (`46d9094`), now by the tokenizer (`67828ad`). |
| Sourcery | Medium: the hold test passes a hold that ends too early | Fixed (`9a4be65c`), made robust to CI timing (`6da846f`). |
| Sourcery | Low: the issue asks for overridable getters | Fixed (`faddd0b`, `da6d814`). |
| Sourcery | Linked-issue check against #1183 at `46d9094`: 3 of 7 met | Row 2 now met (getters). Row 5 met in CI on `924986b`. Rows 6-7 need the manual check. |
| CodeRabbit | Quoted non-ASCII paths in `git diff --name-only` | Fixed (`dce86f0`): `-z` and NUL-delimited `mapfile`. |
| CodeRabbit | A symlinked `python` loses the virtual environment in the workflow tests | Fixed (`7e4353d`): a small exec wrapper. |
| CodeRabbit | References wrapped across doc lines aren't matched | Fixed (`3c9cccb`). |
| CodeRabbit | Links moved to a field that isn't written pass the check | Fixed (`e096ed1`). |
| CodeRabbit | Minor: whitespace before `]` | Fixed (`21f9cc7`). |
| CodeRabbit | Minor: references after an unclosed `[code]` | Fixed (`b248b06`). |
| CodeRabbit | Minor: invalid targets such as `OtherResource..save` must be kept | Fixed (`7e4365a`). |
| CodeRabbit | Minor: cutting out a code span creates a reference | Fixed (`67828ad`, `8871b29`): links read at the tokenizer's boundaries. |
| CodeRabbit | Major: constants, exported properties and enums are never validated | Confirmed and out of scope: #1288 (gdtoolkit 4.5 AST; 42 members in 11 files). |
| CodeRabbit | Generated regression tests (`d4bd116`) | All kept. One needs gdformat (Known Limitations). |
| Qodo | A failed `git diff` passes as "no changed files" | Fixed (`fca60f4`). |
| Qodo | Uppercase references (`[METHOD x]`) aren't kept | Fixed (`43a714e`). |
| Qodo | External links, names in strings, other objects' members | Fixed (`80ef1d2d`). |
| Qodo | The label lookup runs when no label is used | Fixed (`413a60f`, `14d62c4`). |
| Qodo | The hold test can fail on a slow CI frame | Fixed (`6da846f`). Its "margin isn't needed" point was not taken: a correct loader can swap a frame early. |
| Qodo | Long references can vanish from docs (indentation) | Fixed (`9557c0a`). |
| DeepSource | Missing docstrings on test helpers | Fixed (`88740f5`, `bef433a`). |
| DeepSource | `next()` without exception handling; unused `base_sha` | Fixed (`ee0856e`): `_find_step()`. |
| DeepSource | Inconsistent returns in `_find_step()` and `wrapped_reference_lines()` | False positive: both end in `pytest.fail()`, which raises. |
| DeepSource | Autofix: Black and isort | `bcbb387`, `2e8a08e`, `884b2aa`, `ad586b9`. |

---

## Known Limitations / Follow-ups

- **`gdformat` on `test/gut/test_threaded_scene_loader.gd`** before merging: two blank lines before `test_completion_hold_preserves_next_request_at_slow_time_scale`, and its long `while` line split. Without it, the lint job fails on `8871b29`.
- **Manual check** (cold start → splash → main menu; main menu → loading → game → main menu, on desktop and on itch.io): minimum display time, bar speed, the loading screen's completion hold, bars look the same as on `main`, and no errors in the Godot Output panel or the browser console.
- **PR description:** fill it from this note with `Closes #1183` and `Closes #1286`, or merging won't close them.
- **#1288:** the validator and docs bot skip constants, exported properties and enums on gdtoolkit 4.5.
- **Not filed yet:** `validate_gdscript_docs.py` matches only lowercase `[code]`, while the generator matches any case. This predates the PR.
- **Kept as a limitation:** `textwrap` still splits a single word longer than about 90 characters. The reference check now reports such a link instead of passing it, but a retry can't fix it.
- **`scenes/weapon.tscn`** (`87d5f201`): a Godot editor resave (`unique_id` added, `load_steps` dropped), unrelated to #1183 and #1286.
- **Docs bot schedule and name** (`weekly_gd_docstrings.yml`, once a week) are the planned weekly-schedule change, not this PR.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Shared loader. | <ul><li>Four-step loader with per-screen settings.</li><li>Overridable getters; optional label.</li></ul> | `scripts/ui/screens/threaded_scene_loader.gd` |
| Screens. | <ul><li>Only their values in `_init()`.</li></ul> | `scripts/ui/screens/loading_screen.gd`, `scripts/ui/screens/splash_screen.gd` |
| Docs generator. | <ul><li>Dropped-reference check, links read from the tokenizer, copy counts, stale and external links, checked as written.</li><li>Prompt rule 13; `pydantic` pin.</li></ul> | `.github/scripts/update_gdscript_docs.py`, `.github/scripts/requirements-docs.txt` |
| Docstrings. | <ul><li>`[InputMap]` and the duplicate `[param]` fixed; references kept.</li></ul> | `scripts/core/settings.gd`, `scripts/ui/components/input_remap_button.gd` |
| PR checks. | <ul><li>`gddocs` job.</li></ul> | `.github/workflows/lint_test_on_pull.yml` |
| Tests. | <ul><li>New GUT loader suite (19, 2 from CodeRabbit).</li><li>pytest: generator (246 → 357), workflow (14 → 38), policy list.</li></ul> | `test/gut/test_threaded_scene_loader.gd`, `tests/ci/test_update_gdscript_docs.py`, `tests/ci/test_docstrings_workflow.py`, `tests/ci/test_workflow_policies.py` |
| Editor resave. | <ul><li>`unique_id` on `WeaponManager`; unrelated to this change.</li></ul> | `scenes/weapon.tscn` |
| Milestone note. | <ul><li>This note.</li></ul> | `files/docs/milestones/27/Part_32_Shared_threaded_scene_loader_&_docs_bot_keeps_valid_BBCode_references.md` |

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1183> | One loader script; both screens only set values | ✅ | Key Changes 1-2. |
| <https://github.com/ikostan/SkyLockAssault/issues/1183> | Bar and label found through overridable getters | ✅ | Key Change 1. |
| <https://github.com/ikostan/SkyLockAssault/issues/1183> | Every existing test passes; log lines word for word | ✅ | Verification; the new GUT suite checks the lines. |
| <https://github.com/ikostan/SkyLockAssault/issues/1183> | No change in timing or look on either screen | ⏳ | Same settings as before; GUT, Playwright and the benchmark pass. The manual check is still to do. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | The generator rejects a dropped valid reference and retries with the list | ✅ | Key Change 3. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | Prompt rule 13 is in the Gemini prompt | ✅ | Key Change 3. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | `rebind()` and `cancel_listening()` pass the validator and keep their references | ✅ | Key Change 4. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | `validate_gdscript_docs.py` passes on the full tree | ✅ | Verification. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | PR checks run the validator on changed GDScript files and fail on contract breaks | ✅ | Key Change 5; workflow tests. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | All pytest, GUT, gdUnit4, Playwright and lint jobs pass, no test cases removed | ⏳ | CI green on `924986b`; `8871b29` needs the gdformat fix. |
| <https://github.com/ikostan/SkyLockAssault/issues/1286> | The PR's milestone note is added | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1183 from the #621 (Region 6) review and #1286 from the closed docs bot PR #1285, with the plans and test lists.
- Made the three #1183 decisions (splash swap, loading screen safety checks, load requests per screen).
- Opened #1287, wrote the first #1286 generator change (`5ca1d45`), and chose to finish #1286 in the same PR.
- Triaged every review finding, applied and pushed each fix, and filed #1288 from the CodeRabbit Major.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Review and verification**
    - Triaged every open thread; replied to and resolved 11 threads that were fixed, tracked or false positives.
    - Caught the missing `@dataclass` before it was pushed (190 failing tests) and the gdformat failure in CodeRabbit's generated GUT test.
    - Drafted this note.
- **@sourcery-ai**
  - Posted linked-issue checks for #1286 (1 of 7 met) and #1183 (3 of 7 met at `46d9094`) and 6 review findings (Review).
- **@coderabbitai**
  - Posted 9 review findings, including the Major that became #1288 (Review).
  - Generated regression tests (`d4bd116`): two GUT loader tests, a file name with a newline, and a round trip through `prepare_file_change()`.
- **@qodo-code-review**
  - Posted a PR summary and 6 review findings (Review).
- **@deepsource-io**
  - Static analysis: missing test-helper docstrings, a `next()` without handling, an unused `base_sha`, and two inconsistent-return reports (false positives). Autofix formatted the Python tests with Black and isort four times (`bcbb387`, `2e8a08e`, `884b2aa`, `ad586b9`).
