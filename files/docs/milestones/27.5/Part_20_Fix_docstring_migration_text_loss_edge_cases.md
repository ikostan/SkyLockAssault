<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Fix docstring migration text-loss edge cases

## PR Summary

**Title:** Fix docstring migration edge cases that drop or rewrite doc text  
**Branch:** `copilot/fix-docstring-migration-edge-cases` → `main`  
**PR:** Pending  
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
