<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Fix docstring migration text-loss edge cases

## PR Summary

**Title:** Fix docstring migration edge cases that drop or rewrite doc text

**Branch:** `copilot/fix-docstring-migration-edge-cases` → `main`

**PR:** [#1559](https://github.com/ikostan/SkyLockAssault/pull/1559)

**Resolves:**

- [#1499 – [TASK] Fix docstring migration edge cases that drop or rewrite doc text](https://github.com/ikostan/SkyLockAssault/issues/1499)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds

### Purpose

Keep documentation text when a type is not declared or a Sphinx-looking tag is
inside a code block, and recognize declared types on one-line functions.

---

## Key Changes

- Keep `:rtype: void` and `:rtype: None` on untyped functions for manual review.
- Ignore strings and comments when reading signature types, including on one-line functions.
- Read the return type only from the end of the signature, so a lambda default's type is not mistaken for the function's.
- Skip parameter default values when reading types, so a dictionary or lambda in a default is not read as a declaration.
- Keep a body code example whose indentation or line breaks differ from the block above.
- Copy code-block lines unchanged; the validator continues to report Sphinx tags in them.
- Add regression tests for text preservation, code examples, wrapped signatures, `None` return tags, idempotence and unchanged docstring movement.

---

## Design Decisions

- Only an explicit `-> void` permits removing a `void` or `None` return tag.
- One-line signatures are recognized for type conversion without treating their following lines as body docstrings.
- Trailing whitespace is ignored when code examples are compared: it does not change what an example does, and treating such copies as different would only ask for a manual merge of identical-looking examples.
- Production GDScript is unchanged.

---

## Verification

The Python CI-script suite runs on Python 3.12. GUT, gdUnit4, Playwright web-build
tests and benchmarks are not affected by these Python-only migration changes.

---

## Reviewer's Guide

Start with `.github/scripts/docstring_style.py` and the regression cases in
`tests/ci/test_docstring_style.py` and `tests/ci/test_docstring_text_loss.py`.

### Linked issues

Checked at commit [0f85c4f](https://github.com/ikostan/SkyLockAssault/commit/0f85c4f854c048f52edb691b39737b0978061311)

**[#1499](https://github.com/ikostan/SkyLockAssault/issues/1499) \[TASK\] Fix docstring migration edge cases that drop or rewrite doc text** · 9 of 9 met

| # | Requirement | Status | Notes |
|---|---|---|---|
| 1 | Keep ambiguous `:rtype:` tags unless the signature explicitly declares `-> void`. | ✅ Met | The return-tag check now requires an explicit `void` declaration; regression tests cover untyped, non-void, and explicit-void functions. |
| 2 | Ignore strings and comments when reading types from function signatures. | ✅ Met | Signature parsing masks strings and comments before detecting types, and tests cover those cases as well as defaults. |
| 3 | Leave code-block lines unchanged and retain the validator's existing behavior. | ✅ Met | The conversion copies code-block lines verbatim; tests check preservation and confirm Sphinx tags inside the block are still reported. |
| 4 | Recognize types in one-line functions without changing which functions have body docstrings moved. | ✅ Met | One-line signatures are included in type detection, while body-docstring movement still uses signatures that exclude inline functions; tests cover both behaviors. |
| 5 | Only `##` lines are added, moved, or removed; migration remains idempotent; production scripts stay unchanged. | ✅ Met | The diff changes the migration script, its tests, and the milestone note, not production scripts. The migration test helpers assert that a second run makes no changes. |
| 6 | Keep tags for a person to decide when the type is uncertain. | ✅ Met | Unstated or ambiguous types are retained and reported for manual review. |
| 7 | Add regression coverage for the four reported inputs and remove no test cases. | ✅ Met | The tests cover the reported return-tag, string/comment, code-block, and one-line-signature cases. The untyped `void` case remains covered in the keep-tag tests. |
| 8 | Add the PR's milestone note under `files/docs/milestones/`. | ✅ Met | The diff adds the note under `files/docs/milestones/27.5/`. |
| 9 | All GUT, gdUnit4, Playwright, pytest, and lint jobs pass. | ✅ Met | On `0f85c4f` the CI Tests Gate, pytest and Markdown lint passed. GUT, gdUnit4, Playwright, the benchmark, GDScript lint and YAML lint were skipped because the change does not affect them. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Opened #1499 with the four failing inputs, the decisions, the limits and the acceptance criteria.
  - Placed it in Milestone 27.5, blocked by #1368, and kept the docs bot fixes separate in #1500.
- **Coordination and review**
  - Chose Copilot for the implementation and opened PR #1559.
  - Asked Claude for a review of the PR and had its two findings fixed before merge.
  - Triaged Qodo's two findings and had them fixed.
  - Triaged CodeRabbit's two findings, including the one it marked unverified, and had both fixed.
  - Asked Claude to review CodeRabbit's added tests.
  - Decided to keep ignoring trailing whitespace in code examples, answered Sourcery's comment and resolved it.
  - Added the linked-issue check to this note.

### Bots / AI contributions

- **@copilot-swe-agent**: the four fixes in `docstring_style.py`, their regression tests and the first version of this note.
- **@claude (Opus 5.6)**: reviewed the PR, found that a lambda default's return type was read as the function's, and fixed it with three test cases; completed this note.
- **@claude (Sonnet 5.6)**: documented what the return type pattern expects and added a test for it; fixed the two text-loss cases from CodeRabbit's review, with tests; reviewed CodeRabbit's added tests.
- **@coderabbitai**: found two further text-loss cases: code examples that differ only in indentation, and a dictionary default read as a parameter type; wrote further regression tests for code examples, wrapped signatures and `None` return tags.
- **@qodo-code-review**: found the undocumented requirement of the return type pattern, and review status in this note that would go out of date.
- **@sourcery-ai**: checked the change against #1499's requirements and raised how trailing whitespace in code examples is compared.
- **@deepsource-io**: applied Black formatting.
