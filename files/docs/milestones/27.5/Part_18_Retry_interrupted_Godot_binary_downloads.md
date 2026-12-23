<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Retry interrupted Godot binary downloads

## PR Summary

**Title:** Retry interrupted Godot binary downloads  
**PR:** [#1480](https://github.com/ikostan/SkyLockAssault/pull/1480)  
**Branch:** `bug-ci-verify_godotsh-fails-on-a-dropped-download-instead-of-retrying` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1394 – [BUG] CI: verify_godot.sh fails on a dropped download instead of retrying](https://github.com/ikostan/SkyLockAssault/issues/1394)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `testing`, `CI/CD`, `QA`

### Purpose

`verify_godot.sh` downloads the Godot executable and the 1.2 GB export templates, in the CI checks and in the itch.io deploy. One dropped connection failed the whole job, before any checksum was checked. It happened on PR #1393:

```text
 36 1221M   36  441M    0     0  67.1M      0  0:00:18  0:00:06  0:00:12 43.2M
curl: (56) Recv failure: Connection reset by peer
Error: Process completed with exit code 56.
```

Both downloads now retry, and a silent connection no longer holds the job until it times out.

| Problem during a download | Before | After |
|---|---|---|
| Connection dropped | Job fails at once | Retried up to 3 times, 5 s apart |
| Download stalls | curl waits until the connection breaks or the job times out | Fails after 30 s, then retried |
| Connection hangs before the download starts | curl waits up to 300 s | Fails after 30 s, then retried |

---

## Key Changes

### 1. Both binary downloads (`.github/scripts/verify_godot.sh`)

| Options | What they do |
|---|---|
| `--retry 3 --retry-delay 5` | Up to 3 retries, 5 s apart |
| `--retry-all-errors` | Retries every error. Without it, curl doesn't retry a reset connection (exit 56) |
| `--speed-time 30 --speed-limit 1024` | A download below 1 KB/s for 30 s fails, so it is retried |
| `--connect-timeout 30` | The same for a connection that hangs before the download starts |

The availability checks, the checksum-manifest mirror chain and the checksum check are unchanged.

### 2. Tests (`tests/ci/test_verify_godot.py`, new)

4 tests, each run for both downloads (8 runs). They read the script and download nothing. **No test case was removed.**

| Test | Checks |
|---|---|
| `test_binary_download_retries_dropped_connection` | 3 retries, on any error |
| `test_binary_download_fails_when_stalled` | The connect timeout and the stall limit |
| `test_binary_download_waits_five_seconds_between_retries` | The 5 s delay |
| `test_binary_download_does_not_request_resume` | No `-C -` |

---

## Design Decisions

- **curl's own retry, not a Bash loop.** Less code, and nothing new to maintain.
- **No resume (`-C -`).** With `--retry`, curl 8.5.0 (the ubuntu-24.04 version) still restarts from zero, so the option would do nothing. Real resuming needs our own loop, and #1394 puts it out of scope.
- **3 retries, as #1394 asks.** Each one can download 1.2 GB again.
- **30 s limits.** The verification and deploy jobs have 10 minutes in total.

**Behavior changes to expect:** none when the network works. A download that keeps failing now takes longer to fail the job, because all 3 retries run first.

---

## Verification

**Real curl 8.5.0 against a local test server:**

| Case | Result |
|---|---|
| Old command, 1 drop | Fails with exit 56, as in #1394 |
| `--retry` without `--retry-all-errors`, 1 drop | Still fails |
| With `--retry-all-errors`, 2 drops | **Recovers, full file** |
| With `--retry-all-errors`, drops every time | Exit 56 after 3 retries |
| `-C -` added, 2 drops | Every retry restarts from zero |
| Script's command, download stalls once | **Fails after 30 s, retries, file intact** |
| Stall limit alone, connection hangs | Doesn't stop it, so `--connect-timeout` is needed |
| Script's command, first connection hangs | **Fails after 30 s, retries, file intact** |

**CI on `c378795`** ([#3565](https://github.com/ikostan/SkyLockAssault/actions/runs/51417595626), success):

| Job | Result |
|---|---|
| Test Godot Asset Infrastructure and Signature Verification | Passed in 33 s: both 4.7.1-stable files downloaded, both checksums OK |
| Run CI Injection Tests (`tests/ci/`) | 1654/1654 |
| GUT, gdUnit4, browser tests, benchmark, linters | Skipped: no game code, docs or workflow files changed |

**Breaking the script on purpose** (local copies, undone after each run):

| Change | Fails |
|---|---|
| Retry options removed | `..._retries_dropped_connection` |
| Stall limit or connect timeout removed | `..._fails_when_stalled` |
| Delay changed to 1 s, or removed | `..._waits_five_seconds_between_retries` |
| `-C -`, `-C-` or `--continue-at -` added | `..._does_not_request_resume` |

---

## Review

- **@qodo-code-review**: 2 findings.
  - Medium: downloads restart from zero, and a stalled one is never retried. The stall limit was added in `7863824`; `-C -` wasn't, because it has no effect here (see Design Decisions).
  - Low: the availability checks have no retry. Valid, out of scope; tracked in #1481.
- **@sourcery-ai**: skipped the first push (monthly line limit), then 4 findings, all medium and all answered.
  - A hanging connection isn't covered by the stall limit: valid, fixed in `fe819b4`.
  - The availability checks have no retry: valid, out of scope; tracked in #1481.
  - The benchmark `wget` downloads have no retry: partly valid. Plain `wget` already retries and resumes a dropped connection, but gives up at once on a 5xx error or a refused connection. Tracked in #1481.
  - Retries can exceed the job limit: no change. The whole verification job takes 20–33 s of its 10 minutes.
- **@coderabbitai**: no code findings; asked to fill in the PR description (done). Wrote 2 more tests on request (`86b8294`). Reviewed by @claude: both kept.
- **@deepsource-io**: static analysis, no inline findings.

---

## Known Limitations / Follow-ups

- **[#1481 – [BUG] CI: Godot availability checks and wget downloads fail on a temporary server or network error](https://github.com/ikostan/SkyLockAssault/issues/1481)** (Milestone 42, blocked by #1361) covers the two availability checks, and the Godot `wget` downloads in `benchmark.yml`, `gut_tests.yml` and `gdunit4_tests.yml`.
- **A drop late in the template download starts it again from zero.** It normally takes seconds, so this is accepted.
- **No real network drop was seen in CI on this PR.** The retries were tested only against a local server.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Downloads. | <ul><li>Retry, stall and connect-timeout options on both binary downloads, with comments.</li></ul> | `.github/scripts/verify_godot.sh` |
| Tests. | <ul><li>New file: 4 tests, 8 runs, no network.</li></ul> | `tests/ci/test_verify_godot.py` |

**Where to start:** the two `curl` commands under "Fetching distribution binaries" in `verify_godot.sh`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1394> | Both downloads retry up to 3 times on any error, including a connection reset | ✅ | `--retry 3 --retry-all-errors`, tested with real drops. |
| <https://github.com/ikostan/SkyLockAssault/issues/1394> | Checksum verification and the manifest mirror chain unchanged | ✅ | Not touched. |
| <https://github.com/ikostan/SkyLockAssault/issues/1394> | New pytest passes, all `tests/ci` tests pass, none removed | ✅ | 1654/1654 in CI. |
| <https://github.com/ikostan/SkyLockAssault/issues/1394> | `Test Godot Asset Infrastructure and Signature Verification` passes in CI | ✅ | Passed on `c378795`. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Opened #1394 after the failure on PR #1393, with the scope and acceptance criteria this PR followed.
  - Picked it from the open issues left in the milestone.
- **Decisions**
  - Approved the connect timeout after the stall limit turned out not to cover it.
  - Kept the availability checks and the other workflows out of this PR.
  - Asked for a plan for valid but out-of-scope findings, and approved #1481 and its place in Milestone 42.
- **Review triage and testing**
  - Took Qodo's and Sourcery's findings through to a fix, an answer or a follow-up issue, and replied to all of them.
  - Had @coderabbitai write extra tests, then had them reviewed before keeping them.
  - Ran the first tests locally before opening the PR.
- **Coordination**
  - Created the branch, committed the changes (`1111759`, `7863824`, `fe819b4`), merged in the bot's commit (`c378795`) and opened #1480.
  - Controls the pushes, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.6)**: the script change, the first 2 tests, the curl and `wget` measurements.
- **@coderabbitai**: 2 more tests (`86b8294`); flagged the unfilled PR description.
- **@sourcery-ai**: checked #1394; 4 findings: 1 fixed, 2 moved to #1481, 1 answered.
- **@qodo-code-review**: 2 findings: 1 partly fixed, 1 moved to #1481.
