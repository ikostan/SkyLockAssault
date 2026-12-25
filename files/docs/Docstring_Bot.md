# Docstring Bot

Dec 20, 2026

The docstring bot writes the `##` doc comments for public members in the
production GDScript (`scripts/`) and, once epic
[#1432](https://github.com/ikostan/SkyLockAssault/issues/1432) is done, checks
that every comment says what the code actually does. This page is the design:
how it works, why it works that way, and what is still open.

> **Status:** sections marked **(planned)** describe epic #1432 and are not
> built yet. Everything else describes `main` today. Update this page in the
> same PR that changes the bot.

## Contents

- [Why it changes](#why-it-changes)
- [How it works](#how-it-works)
- [The pieces](#the-pieces)
- [Which members get work](#which-members-get-work)
- [The ledger (planned)](#the-ledger-planned)
- [A normal week (planned)](#a-normal-week-planned)
- [Your part (planned)](#your-part-planned)
- [Quota and limits](#quota-and-limits)
- [Decisions](#decisions)
- [Open questions](#open-questions)
- [Related](#related)

## Why it changes

Until now the bot made sure comments were well formed: `##` present, valid
BBCode, `[param]` entries matching the signature. Nothing checked whether a
comment was true. On PR
[#1431](https://github.com/ikostan/SkyLockAssault/pull/1431) `@sourcery-ai`
flagged three comments that passed every check but were wrong:

<!-- markdownlint-disable MD013 -->
| Member             | Bot wrote                  | Code does                                                     |
|--------------------|----------------------------|---------------------------------------------------------------|
| `SFX_ASSET_MAP`    | "file paths"               | Bare file names; `sfx_manager.gd` prepends `SFX_DIR_PATH`     |
| `CRITICAL_ACTIONS` | "cannot be unbound"        | A remap conflict can unbind them; the menus warn when it does |
| `UI_SFX`           | keyed by "UI input events" | Keyed by action-name strings such as `"ui_up"`                |
<!-- markdownlint-enable MD013 -->

Root causes, all in `update_gdscript_docs.py`:

1. Constants and variables reach the model as the declaration only, with no
   code that uses them, so the model guesses from the name.
2. Plain `#` comments are dropped, even when they hold the right facts.
3. `gemini-3.5-flash-lite` was chosen for its free quota (500 requests a day),
   not its quality.
4. `validate_gdscript_docs.py` checks format only, so a wrong claim passes CI.
5. Many comments only repeat the name ("Represents the music audio bus name").

Goal: **quality over quantity.** Fewer comments per run is fine; a wrong comment
is not. The weekly runs raise quality week by week with no hand fixes.

## How it works

Weekly cycle **(planned)**: two runs feed one PR, you review it, and the next
run starts from `main`.

<!-- markdownlint-disable MD013 -->
```mermaid
flowchart TD
  SUN["Sunday writer run<br/>Writes missing comments"] --> PR["Bot PR<br/>Comments, ledger, checkboxes"]
  WED["Wednesday checker run<br/>Checks existing comments"] --> PR
  PR --> YOU["You review<br/>Tick boxes, then merge"]
  YOU --> MAIN["main<br/>Comments and ledger updated"]
  MAIN -. next run .-> SUN
  MAIN -. next run .-> WED
```
<!-- markdownlint-enable MD013 -->

Life of one comment **(planned)**:

<!-- markdownlint-disable MD013 -->
```mermaid
flowchart TD
  NEW["New or changed comment<br/>ledger: unchecked"] --> CHK["Checker model<br/>Compares claims to code"]
  CHK -- pass --> VER["verified"]
  CHK -- fail --> REJ["rejected<br/>Rewritten once, checked again"]
  VER -- you tick its box --> HUM["human_reviewed"]
  REJ -- fails again --> NH["Needs a human<br/>Listed in the rolling issue"]
  NH --> FIX["You fix it<br/>Any normal PR"]
  FIX --> NEW
  VER -. code or comment changed .-> NEW
  HUM -. code or comment changed .-> NEW
```
<!-- markdownlint-enable MD013 -->

The key rule: **any change to a member's code or its comment sends the comment
back to `unchecked`**, `human_reviewed` included. A comment that was true before
a refactor may not be true after it.

## The pieces

<!-- markdownlint-disable MD013 -->
| Piece                                  | Where                                                      | Status                                                                              |
|----------------------------------------|------------------------------------------------------------|-------------------------------------------------------------------------------------|
| Writer workflow (Sunday 00:00 UTC)     | `.github/workflows/bi_weekly_gd_docstrings.yml`            | Exists; schedule paused by PR #1433; renamed to `weekly_gd_docstrings.yml` in #1264 |
| Writer script                          | `.github/scripts/update_gdscript_docs.py`                  | Exists; split into modules in #1435                                                 |
| Format validator (every PR)            | `.github/scripts/validate_gdscript_docs.py`                | Exists                                                                              |
| Ledger                                 | `.github/scripts/docstring_ledger.jsonl`                   | Planned                                                                             |
| Checker workflow (Wednesday 00:00 UTC) | New workflow, name decided in its sub-task                 | Planned                                                                             |
| Bot PR                                 | Branch `automation/weekly-gdscript-docs`                   | Exists; checkboxes and progress table planned                                       |
| "Needs a human" issue                  | One rolling issue, kept by the bot                         | Planned                                                                             |
| Sign-off workflow                      | New workflow, runs when the bot PR's description is edited | Planned                                                                             |
<!-- markdownlint-enable MD013 -->

## Which members get work

**Today.** The script scans every `.gd` file under `scripts/core`, `entities`,
`managers`, `resources`, `system` and `ui` (`ALLOWED_SUBDIRS`), folder by folder,
files in alphabetical order. It looks at public members only (names not starting
with `_`): functions, exported variables, signals, constants and named enums.
`classify_member()` gives each one a status.

Before classifying, the script moves body docstrings above their declarations
and converts Sphinx tags, without Gemini (`docstring_style.py`). A file that
only needs this is written without a Gemini call. A file with text it cannot
convert safely is skipped with a warning, and `--check` fails on any of these
styles.

<!-- markdownlint-disable MD013 -->
| Status          | When                                                                             | Bot action            |
|-----------------|----------------------------------------------------------------------------------|-----------------------|
| `MISSING`       | No `##` comment                                                                  | Writes one            |
| `NON_COMPLIANT` | Doxygen tags, bad BBCode, wrong `[param]`s, function filler                      | Rewrites it           |
| `AMBIGUOUS`     | A `##` comment inside an annotation block                                        | None; `--check` fails |
| `COMPLIANT`     | Everything else                                                                  | Never touches it      |
<!-- markdownlint-enable MD013 -->

Each `MISSING` or `NON_COMPLIANT` member is one slot. `select_write_batch()`
takes files from the front of the queue until it reaches the file or slot limit.

Audit on Dec 20, 2026: 44 files, 335 public members, 276 `COMPLIANT`, 56
`MISSING`, 3 `NON_COMPLIANT`. `COMPLIANT` means well formed, not true: none of
the 276 has been checked for truth.

**Planned.** The ledger adds truth to the picture. The writer also takes members
whose ledger verdict is `rejected`; the checker takes stale ones first, then
never-checked ones, oldest first.

## The ledger (planned)

`.github/scripts/docstring_ledger.jsonl`, next to the script. One JSON object
per line, one line per public member, sorted by file and member so diffs stay
small. Only the bots write it; it reaches `main` inside the bot PR. A file in
git, not a database: it diffs in review and needs no infrastructure.

<!-- markdownlint-disable MD013 -->
| Field                    | Meaning                                                                                      |
|--------------------------|----------------------------------------------------------------------------------------------|
| `file`, `member`, `kind` | Which member                                                                                 |
| `doc_sha`                | Hash of its current `##` text                                                                |
| `code_sha`               | Hash of what the comment describes: the body or declaration, plus its usage lines            |
| `origin`                 | `bot` (with model and PR), `human`, or `unknown` for comments that existed before the ledger |
| `verdict`                | `unchecked`, `verified`, `rejected` or `human_reviewed`                                      |
| `checked`                | Checker model, date, and the reasons when rejected                                           |
<!-- markdownlint-enable MD013 -->

If `doc_sha` or `code_sha` differs from the source, the verdict goes back to
`unchecked`. If `doc_sha` changed and the bot didn't write the change, `origin`
becomes `human`.

## A normal week (planned)

### Sunday, writer run

1. Scan `scripts/` and compare every public member with the ledger.
2. Take up to 5 files with `MISSING`, `NON_COMPLIANT` or `rejected` members.
3. Send one request per file to the writer model with the code (function
   bodies, or declarations), the plain `#` comments above each member (#1437),
   up to 8 usage lines from `scripts/` (#1437), and the rules: claim only what
   the code shows, no filler, write less when unsure (#1438).
4. Code checks reject bad format and filler openers; the model retries with the
   reasons.
5. The checker model reviews each new comment against the same code. Pass:
   written and marked `verified`. Fail: rewritten once with the reasons. Fail
   again: **not written**, listed in the "needs a human" issue.
6. Open or update the bot PR: comment and ledger changes, one checkbox per
   comment with its text and verdict, and a progress line such as
   *verified 142 / 335 · stale 3 · needs human 2*.

### Wednesday, checker run

1. Take stale comments first, then never-checked ones, oldest first.
2. The checker model reviews them, one request per file.
3. Pass: `verified`. Fail: `rejected` with the reasons; the next Sunday run
   rewrites it.
4. Commit the ledger changes to the same bot PR.

## Your part (planned)

- **Sign-off:** tick a comment's checkbox in the bot PR. The sign-off workflow
  writes `human_reviewed` and the PR number into its ledger line, as a commit on
  the bot branch. Only edits by `ikostan` count, only on the bot branch, and
  only member IDs already in the ledger are accepted.
- **Merge** the bot PR: comments and ledger reach `main` together.
- **Fix** items in the "needs a human" issue in any normal PR. The next run sees
  a human edit, checks it, and ticks the line off the issue when it passes.

## Quota and limits

Gemini free-tier limits are per model and per Google project (AI Studio, Dec 20,
2026):

| Model                   | RPM | Requests/day | Role                 |
|-------------------------|-----|--------------|----------------------|
| `gemini-3.5-flash-lite` | 15  | 500          | Writer today         |
| `gemini-3.8-flash`      | 5   | 20           | Writer after #1436   |
| Checker                 | —   | —            | Model not chosen yet |

With 20 requests a day the writer sends one request per file, paces at 12 s, and
takes at most 5 files and 12 slots per run (#1436). The Wednesday run has its own
day's quota; at about 8 members per file, the 276 existing comments get their
first check in roughly 3–4 weeks.

Two models checking each other cut wrong comments a lot, not to zero. Your ticks
are the final word, and the change rule sends even those back for a new check
when the code changes.

## Decisions

Dec 20, 2026, from the PR #1431 review:

- Quality over quantity: fewer comments per run is fine, wrong ones are not.
- Pause the schedule until the epic lands (PR #1433); manual runs still work.
- Writer model: `gemini-3.8-flash`, thinking level high, one request per file.
- Split the 2200-line script and its 3368-line test file first (#1435), to stay
  under the 1000-line limit.
- Ledger as `docstring_ledger.jsonl` next to the script.
- Check-only run on Wednesday, the free day in the bot calendar.
- Sign-off by ticking checkboxes in the bot PR, plus one rolling "needs a human"
  issue, instead of one issue and branch per fix.
- Epic #1432 lives in Milestone 42 for now, over its 7-issue limit, during the
  Milestones 42–52 replan.

## Open questions

- Checker model: to be chosen from a list of candidate APIs (free quota,
  quality, independence from the writer).
- Comments merged by earlier runs: they get checked by the Wednesday run once
  the ledger exists; no separate cleanup is planned.

## Related

- Epic [#1432](https://github.com/ikostan/SkyLockAssault/issues/1432) and its
  sub-tasks: #1435 split, #1436 model and batching, #1437 context, #1438 prompt
  rules; ledger, claim check, Wednesday run, PR table and issue, sign-off, and
  re-enabling the schedule still to be opened.
- #1264 weekly cron and rename, #1360 job-level permissions.
- [Dev_Automation_Plan.md](Dev_Automation_Plan.md): bot calendar and quotas.
