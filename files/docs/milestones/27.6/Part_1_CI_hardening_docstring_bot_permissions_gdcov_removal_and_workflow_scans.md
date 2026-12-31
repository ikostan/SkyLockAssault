<!-- markdownlint-disable MD013 -->
# CI hardening: docstring bot permissions, gdcov removal and workflow scans

## PR Summary

**PR:** [#1605](https://github.com/ikostan/SkyLockAssault/pull/1605)
**Branch:** `1360-1597-1240-task-small-ci-hardening` → `main`
**Author:** @ikostan
**Milestone:** 27.6, CI/CD security hardening (epic #1227)
**Resolves:**

- [#1360 – Docstring bot: job-level permissions, nothing at workflow level](https://github.com/ikostan/SkyLockAssault/issues/1360)
- [#1597 – Stop storing the gdcov program file in the repo](https://github.com/ikostan/SkyLockAssault/issues/1597)
- [#1240 – Scan the workflows: zizmor with online audits, and CodeQL for GitHub Actions](https://github.com/ikostan/SkyLockAssault/issues/1240)

## Purpose

Three small hardening tasks in one PR: give the docstring bot only the permissions it needs, remove a committed program that nobody can review, and scan the workflows on every change.

## Key Changes

- **Docstring bot:** `permissions: {}` at workflow level; `contents` and `pull-requests` write only on the job.
- **gdcov:** `bin/` is no longer tracked. `/bin/`, `/gdcov` and `/gdcov.exe` are ignored.
- **zizmor:** new `zizmor.yml` runs on pushes and pull requests to `main`, and weekly. Findings go to the Security tab.
- **CodeQL:** `codeql_source.yml` now also analyzes GitHub Actions.
- **Tests:** new `test_zizmor_workflow.py` and `test_no_binaries.py`; the CodeQL, docstring and permission tests are extended.

**Breaking changes:** pulling this removes the tracked files in `bin/`. Copy that folder somewhere safe first.

## Design Decisions

- zizmor is report-only, so existing findings do not block merges.
- On a fork pull request the findings stay in the job log and the step cannot fail the run, because a fork's token cannot upload them.
- zizmor has no ignore list or config file.

## Verification

- CI tests run locally with the browser tests left out. One test fails only because the sandbox runs as root.
- yamllint, actionlint, zizmor and markdownlint checked locally.

## Review

| Reviewer | Finding | Outcome |
| --- | --- | --- |
| Qodo | No milestone note | This file |
| Qodo | Workflow scan goes red on fork and Dependabot PRs | Fork case handled. Dependabot needs no change: the `permissions` key raises its token. |
| Qodo, CodeRabbit | `./gdcov` could be committed | Ignored, with a test |
| CodeRabbit | A program with no suffix passes the test | The test now reads each tracked file's first bytes |
| Sourcery | Not reviewed: monthly free limit reached | – |

## Follow-ups

- Run the docstring bot once by hand after the merge.
- Post the zizmor baseline on #1240 after the first scan of `main`.

## Contributors

### Human contribution (@ikostan)

- **Planning:** set the milestone 27.6 order of work, and chose to deliver these three tasks on one branch and PR.
- **Coordination:** opened #1605.

### AI and bots

- `@claude` (Sonnet 5.6): implementation, tests and this note.
- `@qodo-code-review`: review findings.
- `@coderabbitai`: review findings.
- `@deepsource-io`: static analysis.
