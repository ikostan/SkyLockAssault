<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Benchmark: track the web build size and flag unexpected growth

## PR Summary

**Title:** Benchmark track the web build size and flag unexpected growth  
**PR:** [#1581](https://github.com/ikostan/SkyLockAssault/pull/1581) (open)  
**Branch:** `benchmark-track-the-web-build-size-and-flag-unexpected-growth` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#649 – [TASK] Benchmark: track the web build size and flag unexpected growth](https://github.com/ikostan/SkyLockAssault/issues/649)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `performance`, `CI/CD`

### Purpose

Players download the whole web build before they can play, and nothing tracked its size. The CI benchmark now records the size of `index.pck` and warns when it jumps by more than 1 MB. It never fails a job. It also runs on PRs that only change game assets.

---

## Key Changes

- **`test/benchmark/run_web.py`:** adds `pck_bytes` to every valid run, with and without `--no-export`. A build folder without `index.pck` stops with the "No web build" message.
- **`test/benchmark/run_desktop.py`:** `REPORT_METRICS` lists `pck_bytes`, so a web run's `medians.md` shows the size. Desktop reports are unchanged.
- **`test/benchmark/compare.py`:** new warn-only rule `pck_bytes` in `TIMING_RULES`.
- **`.github/workflows/lint_test_on_pull.yml`:** new `game_assets` path filter (`assets/**`, `files/**`, not `files/docs/**`, and `icon.svg*`), read only by the `benchmark` job.
- **`.github/workflows/benchmark.yml`:** header comment only.
- **`files/docs/Performance_Benchmark_Guide.md`:** describes the size metric and when asset changes run the benchmark.

### Tests

- **New `tests/ci/test_benchmark_pck_size.py`:** the 1 MB limit in both directions, results without the column, the first recorded run, the size written with and without `--no-export`, the baseline taken from the last 5 runs, incomplete builds rejected before serving, a partly failed run keeping the size on its valid rows, and `medians.md` listing the size for web runs only.
- **`tests/ci/test_pr_path_filters.py`:** asset and icon changes run the benchmark, `files/docs/` changes don't (folders that only share the prefix still do), and no other job reads the asset filter. No case removed.

---

## Design Decisions

- **Warning only.** itch.io's limits are far above today's build, so what matters is download time and files added by mistake.
- **Compared with the median of the last 5 `main` runs**, so only jumps warn.
- **`.pck` only.** The `.wasm` changes only with the Godot version or export template.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci` subset (benchmark, path filters, docstrings, runner pinning, gdUnit4 workflow) | 760 passed (726 before the change) |
| GUT, gdUnit4, Playwright | Not run: no game code changed |
| Web export | Not run locally |

**Still to do by hand** (#649): after one `main` run has recorded the size, open a throwaway PR that adds an image growing the `.pck` by more than 1 MB. The benchmark should run, show ⚠️ for the size and stay green.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| CodeRabbit | Pre-merge check: the description did not follow the PR template | A description following the template was drafted. |
| Qodo | Medium: a change to only the root `icon.svg` did not run the benchmark | Added `icon.svg*` to `game_assets`, with two new test cases. |
| Sourcery | Critical: the benchmark condition omits the `gdscript` filter | False positive: the clause is on the line above the two commented lines. No change. |
| Sourcery | Medium: `medians.md` did not list the `.pck` size | Added `pck_bytes` to `REPORT_METRICS`, with tests. |
| CodeRabbit | Unit-test generation (`d71329f`) | Reviewed and kept. The old missing-`.pck` test is now one case of the incomplete-build test. |
| DeepSource | Black formatting | Autofixed (`7f3c54d`). |

---

## Contributors

### Human contribution (@ikostan)

- **Planning:** rewrote #649 from a feature request into this task, with its scope, decisions, out-of-scope list, test list and acceptance criteria.
- **Implementation:** applied and committed the changes, and opened #1581.
- **Review triage:** brought the CodeRabbit, Qodo and Sourcery findings to be checked, and had CodeRabbit's new tests reviewed.
- **Testing:** committed three follow-up fixes to the new tests, co-authored with @copilot (`c5c9dc2`, `cacd107`, `5c7d2da`).
- **Coordination:** placed #649 in Milestone 27.5 and created the branch.

### Bots / AI contributions

- **@claude (Sonnet 5.6)**
  - Tests, guide update and this note, and the `icon.svg` and `medians.md` fixes.
  - Reviewed CodeRabbit's tests and checked the Sourcery finding.
- **@coderabbitai**
  - Pre-merge check flagged the incomplete description.
  - Generated tests (`d71329f`): the history window, incomplete builds, a partly failed run and more path-filter cases.
- **@qodo-code-review**
  - Found that icon-only changes missed the benchmark.
- **@sourcery-ai**
  - Reviewed the PR. Its critical finding was a false positive; its `medians.md` finding was fixed.
- **@copilot**
  - Co-authored the test helper fixes: a clear failure after more than three runs (`c5c9dc2`), its docstring (`cacd107`) and consistent returns (`5c7d2da`).
- **@deepsource-io**
  - Autofix formatted the new test file with Black and isort (`7f3c54d`).
  