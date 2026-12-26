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
- Add regression tests for text preservation, idempotence and unchanged docstring movement.

---

## Design Decisions

- Only an explicit `-> void` permits removing a `void` or `None` return tag.
- One-line signatures are recognized for type conversion without treating their following lines as body docstrings.
- Production GDScript is unchanged.

---

## Verification

The Python CI-script suite runs on Python 3.12. GUT, gdUnit4, Playwright web-build
tests and benchmarks are not affected by these Python-only migration changes.

---

## Reviewer's Guide

Start with `.github/scripts/docstring_style.py` and the regression cases in
`tests/ci/test_docstring_style.py` and `tests/ci/test_docstring_text_loss.py`.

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

### Bots / AI contributions

- **@copilot-swe-agent**: the four fixes in `docstring_style.py`, their regression tests and the first version of this note.
- **@claude (Opus 5.6)**: reviewed the PR, found that a lambda default's return type was read as the function's, and fixed it with three test cases; completed this note.
- **@claude (Sonnet 5.6)**: documented what the return type pattern expects and added a test for it; fixed the two text-loss cases from CodeRabbit's review, with tests.
- **@coderabbitai**: found two further text-loss cases: code examples that differ only in indentation, and a dictionary default read as a parameter type.
- **@qodo-code-review**: found the undocumented requirement of the return type pattern, and review status in this note that would go out of date.
- **@deepsource-io**: applied Black formatting.
