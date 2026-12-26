<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Fix docstring bot write batching

## PR Summary

**Title:** Fix docstring bot write batching and warning locations

**Branch:** `copilot/fix-docstring-bot-issues` → `main`

**PR:** [#1566](https://github.com/ikostan/SkyLockAssault/pull/1566)

**Resolves:**

- [#1500 – [TASK] Fix docstring bot write run: false "up-to-date", wrong warning line, wasted batch slots](https://github.com/ikostan/SkyLockAssault/issues/1500)
- [#1565 – [DOCS] Fix Copilot's handle in two Milestone 27.5 notes](https://github.com/ikostan/SkyLockAssault/issues/1565)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds

### Purpose

Stop the docstring bot from reporting success while manual fixes remain, pointing
warnings at the wrong line, or spending batch places on files it cannot write.

---

## Key Changes

- Fail a write run when all remaining candidates need manual fixes.
- Run the legacy Doxygen check on every file in write mode, including files with nothing else to write.
- Warn about a file whose only work is an ambiguous declaration, and fail the
  run if nothing else can be written.
- Exclude files with unsafe legacy Doxygen tags before selecting the write batch.
- Report style and Doxygen warnings at their original source lines.
- Keep a moved body docstring on its own line when it ended the file without a newline.
- Print blocked file paths with forward slashes on every operating system.
- Share one member filter (`_actionable`) between the scan and the file preparation.
- Keep the pacing rule: one pause between batch files. A skipped Doxygen file no
  longer adds a pause, so `test_write_continues_after_unsafe_legacy_file` expects
  one pause for its two Gemini calls, not two.
- Cover blocked-only runs, duplicate tags and batch limits with regression tests.
- Name Copilot by its handle, `@copilot`, in the Part 19 and Part 20 notes.

---

## Design Decisions

- A write run fails only when nothing can be written; otherwise it writes the eligible files.
- A warning for a tag on a folded Sphinx continuation line still points at the tag's first line. It stays in the same doc block and quotes the text, so tracking folded lines is not worth the added complexity.
- Audit and check behavior, batch limits and the workflow name remain unchanged.
- These changes affect the Python documentation bot, not the game or web build.

---

## Verification

The Python CI-script suite passed on Python 3.12 (2032 tests at `33e16be`). GUT,
gdUnit4, Playwright web-build tests and benchmarks are not affected. The tests
were not run on Windows.

---

## Reviewer's Guide

Start with `main()` in `.github/scripts/update_gdscript_docs.py`, then the line
numbering in `.github/scripts/docstring_style.py`. The regression cases are in
`tests/ci/test_update_gdscript_docs_write.py`, `tests/ci/test_docstring_style.py`
and `tests/ci/test_update_gdscript_docs_legacy.py`.

### Linked issues

Checked at commit [33e16be](https://github.com/ikostan/SkyLockAssault/commit/33e16be)

**[#1500](https://github.com/ikostan/SkyLockAssault/issues/1500) \[TASK\] Fix docstring bot write run: false "up-to-date", wrong warning line, wasted batch slots** · 8 of 8 met

| # | Requirement | Status | Notes |
|---|---|---|---|
| 1 | Fail `--write` when only files needing manual fixes remain, and list the blocked files. | ✅ Met | The write path exits with an error and lists blocked files, including files with only an unsafe tag or an ambiguous declaration. |
| 2 | Report warnings at the original source line, including when identical tags occur. | ✅ Met | The migration carries original line numbers through conversions and moves; tests cover duplicate tags and moved documentation. Folded continuation lines are the known exception above. |
| 3 | Exclude files with unsafe legacy Doxygen tags before selecting the write batch, while still writing eligible files. | ✅ Met | The scan checks for blocking tags before adding a file to the batch; tests cover filtering and keeping tags in docs scheduled for regeneration. |
| 4 | Strengthen the manual-style batch test so a blocked file cannot consume a batch place. | ✅ Met | The test puts the blocked file first and verifies three eligible files are prepared with a three-file limit. |
| 5 | Preserve `--audit` and `--check` results, batch limits, and the workflow name. | ✅ Met | Audit and check keep their decision paths, batch selection uses the existing limits, and no workflow file changes. |
| 6 | Add regression coverage for the fixes and remove no test cases. | ✅ Met | Regression cases are added and no test function is removed. One pacing assertion changed, for the reason in Key Changes. |
| 7 | Pass the GUT, gdUnit4, Playwright, pytest, and lint jobs. | ✅ Met | On `33e16be` the CI Tests Gate, pytest and Markdown lint passed. GUT, gdUnit4, Playwright, the benchmark, GDScript lint and YAML lint were skipped because the change does not affect them. |
| 8 | Add the PR's milestone note under `files/docs/milestones/`. | ✅ Met | This note. |

**[#1565](https://github.com/ikostan/SkyLockAssault/issues/1565) \[DOCS\] Fix Copilot's handle in two Milestone 27.5 notes** · 3 of 3 met

| # | Requirement | Status | Notes |
|---|---|---|---|
| 1 | Change both milestone notes to credit `@copilot` and remove the incorrect `copilot-swe-agent` handle. | ✅ Met | Both specified notes now use `@copilot`. |
| 2 | Make no other line changes in the two notes. | ✅ Met | The diff changes only the handle on the attribution line in each note. |
| 3 | Pass markdownlint on both milestone notes. | ✅ Met | The Markdown lint job passed on `33e16be`. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Opened #1500 with the problems, the decisions, the limits and the acceptance criteria.
  - Placed it in Milestone 27.5, blocked by #1368, and kept the script split (#1435) and the converter edge cases (#1499) out of scope.
  - Spotted the wrong Copilot handle in the milestone notes, had #1565 opened for it and approved the draft.
- **Coordination and review**
  - Chose Copilot for the implementation and opened PR #1566.
  - Had the #1565 fix added to this PR and linked so that merging closes it.
  - Triaged Qodo's three findings and had them fixed or explained.
  - Triaged CodeRabbit's two findings and had both fixed.
  - Requested CodeRabbit's added tests and asked Claude to review them, then had the Windows path problem fixed.
  - Triaged Sourcery's three findings: had the ambiguous declaration one fixed, answered the already fixed one, and declined the continuation line one with a reason.
  - Added the linked-issue check to this note.

### Bots / AI contributions

- **@copilot**: the first fixes for #1500, their tests and the first version of this note; the shared member filter and its test; the Doxygen check on every file.
- **@claude (Sonnet 5.6)**: fixed the handle in the Part 19 and Part 20 notes; explained the single pacing pause; fixed the missing newline, the path separators and the ambiguous declaration case, with tests for the first and last; reviewed CodeRabbit's added tests; completed this note.
- **@coderabbitai**: found the files the Doxygen check skipped and the missing newline; wrote further tests for line mapping, kept tags, blocked-file lists and moved duplicate tags.
- **@qodo-code-review**: found the unexplained pacing change, the repeated member filter, a new test that always failed and the unreported
  ambiguous file on partial writes.
- **@sourcery-ai**: found the false success for ambiguous declarations, the skipped Doxygen check and the continuation line number; checked the change against the linked issues.
- **@deepsource-io**: applied Black and isort formatting.
