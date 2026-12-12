<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Docs audit skips all constants, enums and `@export` vars

## PR Summary

**Title:** Fix docs parser skipping constants, enums and @export vars  
**PR:** [#1369](https://github.com/ikostan/SkyLockAssault/pull/1369) (open)  
**Branch:** `fix-docs-parser-skips-constants-enums-exports` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1367 – [BUG] Docs audit skips all constants, enums and @export vars, so the docs bot reports full coverage](https://github.com/ikostan/SkyLockAssault/issues/1367)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `bug`, `documentation`, `CI/CD`, `python`

### Purpose

The docstring workflow (`bi_weekly_gd_docstrings.yml`) had not opened a PR since #1285, and Gemini usage stopped after Dec 3. Every run was green. The audit reported **169/169 members compliant**, so the generator had nothing to write.

The audit was blind. `update_gdscript_docs.py` and `validate_gdscript_docs.py` collected only functions and signals. Every constant, enum and `@export` var was skipped without an error, so **66 undocumented public members** were never reported.

| Kind | Declared on `main` | Collected before | Collected after | Undocumented |
|---|---|---|---|---|
| Function | 149 | 149 | 149 | 0 |
| Signal | 20 | 20 | 20 | 0 |
| Constant | 93 | 0 | 93 | 29 |
| `@export` var | 70 | 0 | 70 | 34 |
| Enum | 3 | 0 | 3 | 3 |
| **Total** | **335** | **169** | **335** | **66** |

There were three causes, each in both scripts:

1. **Names were never found.** gdtoolkit 4.5.0 puts the `NAME` of a const, var or enum one level down, inside a variant rule (`const_typed_assigned`, `class_var_typed_assgnd`, `enum_named`, ...). The extractors only looked at direct children and returned `None`, which the callers treat as "private, skip".
2. **Inline `@export` was missed.** gdtoolkit emits `@export var x` as two statements on the same line, and the export check only looked at annotation lines above the var.
3. **Docs taken from the declaration above (older bug).** With back-to-back lines such as `@export var a` / `@export var b`, `a`'s line joined `b`'s annotation block. `b` read `a`'s docstring as its own, and the generator would insert `b`'s docs above `a`. This caused 12 of the 13 AMBIGUOUS results once the kinds were visible; the 13th was `difficulty`, see below.

---

## Key Changes

### 1. Name extraction (`update_gdscript_docs.py:549`, `validate_gdscript_docs.py:304`)

- New `_declared_name(stmt_node)` in both scripts. It returns a direct `NAME` child, or else the `NAME` inside the first non-annotation child rule. It returns `None` for anonymous enums (`enum { A, B }`).
- `extract_var_name`, `extract_const_name` and `extract_enum_name` call it. `extract_signal_name` is unchanged.

### 2. Inline and standalone annotations (`update_gdscript_docs.py:83`, `:525`, `:766`, `:836-843`; `validate_gdscript_docs.py:69`, `:280`, `:569`, `:669`)

- Annotations on the same line as a non-annotation top-level statement are now kept as *inline*; all others are *standalone*.
- Only standalone lines join a declaration's annotation block (`resolve_declaration_block`, `find_associated_annotation_line`), so a declaration no longer takes the docstring of an inline-annotated one above it.
- **Section markers are standalone:** `@export_group`, `@export_subgroup`, `@export_category` and the class-level `@tool`, `@icon`, `@static_unload` (`STANDALONE_ANNOTATIONS`) never join a member's annotation block. Godot reads a member's docs below `@export_group(...)`, directly above the member. Before, both scripts treated the group marker as `difficulty`'s annotation (`game_settings_resource.gd:105-114`), called its docs detached and skipped it as AMBIGUOUS, and the bot would have inserted new docs for `remap_prompt_keyboard` (`:124-125`) above `@export_group("UI & Scenes")`.
- A var is an export if an export annotation is in its standalone block or inline right before it. `map_inline_annotations` attaches an inline annotation to the next declaration in source order, not to every statement on its line (`@export var a: int = 1; var b: int = 2` exports only `a`).

### 3. Review fixes (Sourcery)

- **Whole declarations as context** (`update_gdscript_docs.py`, `get_declaration_snippet`): exports, constants, enums and signals now send the model every line from the docs anchor (exports) or declaration to the statement's last line, capped at `MAX_CONTEXT_LINES`. A property with a `set`/`get` block is a `class_var_stmt` plus a `property_body_def` on the same line; the snippet runs to the later end. 28 production vars have such blocks, and multi-line constants such as `LEGACY_EXTRAS` were sent as their first line only.
- **Same docs anchor in the validator** (`validate_gdscript_docs.py`, `doc_anchor_line`): with annotations, the validator now moves up over ordinary `#` comments above the first annotation, as `resolve_declaration_block` does. Before, the generator counted (and wrote) docs there and the validator reported the member as undocumented. No production file has this pattern yet.

### 4. Tests (`tests/ci/test_update_gdscript_docs.py`)

**No test case was removed.** 358 → 381 tests.

- **New section 12, "Member extraction on real gdtoolkit ASTs": 6 tests.** All of them parse real GDScript; the existing tests build `MemberDeclaration` objects by hand, which is how this got past CI.
  - `test_parser_extracts_every_contract_member_kind` (`:2928`): inline, `@export_range` and stacked exports; typed, untyped and `preload` constants; a named enum; a signal; a function. Excludes an anonymous enum, private members and a plain `var`.
  - `test_validator_flags_every_undocumented_contract_member` (`:2935`): the validator reports the same members.
  - `test_production_audit_sees_non_function_members` (`:2946`): production scripts yield at least 50 constants, 30 exports and 1 enum, so the extractors can't go blind again unnoticed.
  - `test_inline_annotation_line_does_not_join_next_declaration` (`:2973`) and `test_validator_does_not_borrow_docs_across_inline_annotations` (`:2989`): back-to-back inline exports and a constant after them get their own (empty) docs and insert position.
  - `test_round_trip_documents_constants_enums_and_exports` (`:3018`): with a mocked Gemini reply, each docstring lands directly above its own declaration (above `@export_range(0, 1)` for a stacked export), code bytes are unchanged and the validator passes the file.
- **From the CodeRabbit review: 2 tests.**
  - `test_export_group_is_not_a_member_annotation` (`:3330`): docs below `@export_group` count in both scripts, and the bot inserts new docs below the marker; the result passes the validator.
  - `test_inline_annotation_applies_only_to_the_next_declaration` (`:3167`): with two declarations on one line, `@export` covers only the one right after it, in both scripts.
- **Generated by @coderabbitai (`b202b87`): 6 tests, 13 cases.** Kept: reviewed, and they pass with every fix in this PR.
  - `test_export_detection_with_mixed_annotations` (4 cases): `@export` before or after `@warning_ignore`, standalone or inline, counts; `@warning_ignore` alone does not.
  - `test_annotated_member_doc_anchor_stops_at_blank_line` (6 cases): for a constant, enum and signal, an ordinary comment joins the annotation block and a blank line breaks it, in both scripts.
  - `test_docstring_inside_mixed_export_annotation_block_is_detached`: docs between a standalone annotation and an inline `@export` stay detached (AMBIGUOUS, validator error).
  - `test_long_declaration_context_is_bounded` and `test_multiline_signal_context_stops_before_next_member`: the declaration snippet respects `MAX_CONTEXT_LINES` and stops before the next member.
- **From the Sourcery review: 2 tests.**
  - `test_declaration_snippets_include_the_whole_declaration` (`:3079`): a property with a `set` block, a multi-line constant and a multi-line enum reach the model whole.
  - `test_validator_accepts_docs_above_comments_before_annotation` (`:3117`): docs above an ordinary `#` comment above an annotation count in both scripts, for an export and a function, including docs the bot just wrote.
- **Rewritten, not dropped:** `test_corrected_input_docstrings_pass_contract` (`:2064`) now ignores `... is missing docstrings.` findings. It checks the input-tag corrections, and `settings.gd` (9 constants) and `input_remap_button.gd` (1 enum, 1 constant, 2 exports) now correctly show the bot's backlog.

---

## Design Decisions

- **One shared helper, copied into both scripts.** The two scripts already mirror each other's extractors (`.github` is not a package). Both get the same `_declared_name` so the generator and validator can't disagree.
- **Inline annotations kept apart, not just included.** Adding the declaration's own line to the export check fixed inline exports but kept bug 3. Splitting inline from standalone fixes both.
- **Contract scope unchanged.** Plain `var`, `static var`, private members and anonymous enums stay out, as before.
- **Out of scope (#1367):** docstrings inside function bodies and Sphinx-style `:param`/`:type`/`:rtype` tags (#1368, blocked by this PR); renaming the workflow to `weekly_gd_docstrings.yml`; writing the 66 missing docstrings (the bot's job after merge).

**Behavior changes to expect:**

- None for players or game code: only the CI scripts and their tests change.
- The audit on `main` goes from 169 audited / 0 actionable to **335 audited, 66 MISSING, 3 NON_COMPLIANT, 0 AMBIGUOUS, 69 slots in 18 files**.
- The docs bot starts opening PRs again. It is capped at 5 files and 30 slots per run, so the backlog takes about 4 runs.
- `lint_test_on_pull.yml:173` validates every changed `.gd` file. Until the bot's docs PRs merge, a PR that touches one of the 18 files with gaps fails that step.

---

## Verification

| State | Result |
|---|---|
| Audit on `main` before (run [48278194587](https://github.com/ikostan/SkyLockAssault/actions/runs/48278194587)) | 169 audited, all COMPLIANT, 0 actionable |
| Audit on `main` with the fix (local) | 335 audited: 266 COMPLIANT, 66 MISSING, 3 NON_COMPLIANT, 0 AMBIGUOUS; 18 files, 69 slots |
| Parser vs. a separate grep of the six subtrees | 335 / 335 members found, 0 missed |
| Local, `test_update_gdscript_docs.py` + `test_docstrings_workflow.py` | 419 passed |
| Local, all of `tests/ci` | 1,344 passed; `test_injection_readonly_file` fails only because the workspace runs as root (it fails without this change too) |
| New tests on the old scripts | All 6 fail |
| Lint | `black --check` passes on the changed files |

**Breaking the code on purpose** (local copy, undone after each run) shows the new tests catch each bug:

| Change | Fails |
|---|---|
| `_declared_name` reads direct children only (bug 1) | All 6 new tests |
| Inline export annotation ignored (bug 2) | All 6 new tests |
| Inline annotations join the next declaration's block (bug 3) | 5 of 6 (not `test_production_audit_sees_non_function_members`, which only counts members) |

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| DeepSource | Minor ×3, D209: multi-line docstring closing quotes not on a separate line (`test_production_audit_sees_non_function_members`, `test_inline_annotation_line_does_not_join_next_declaration`, `test_round_trip_documents_constants_enums_and_exports`) | Fixed: summary line, blank line, description, closing quotes on their own line (`50a27fd`). |
| Sourcery | Medium: exported-variable docs generated without the declaration's context (`update_gdscript_docs.py:516`, `:780-782`) | Partly valid: the declaration line was already in `context_snippet`, but set/get blocks were not, nor the rest of multi-line constants and enums. Fixed with `get_declaration_snippet` and `test_declaration_snippets_include_the_whole_declaration`. |
| Sourcery | Medium: generated docs fail validation when ordinary `#` comments sit between the docs and an annotation (`update_gdscript_docs.py:719-720`, `validate_gdscript_docs.py:525`) | Valid, and older than this PR (functions with annotations too). Fixed: `doc_anchor_line` in the validator mirrors `resolve_declaration_block`; `test_validator_accepts_docs_above_comments_before_annotation`. |
| CodeRabbit | Minor: an inline annotation applies to every declaration on its line (`@export var first: int = 1; var plain: int = 2` makes `plain` an export) (`update_gdscript_docs.py:779`, `validate_gdscript_docs.py:613-620`) | Valid in both scripts; no production file has two declarations on one line. Fixed: `map_inline_annotations` attaches inline annotations to the next declaration in source order; `test_inline_annotation_applies_only_to_the_next_declaration`. |
| CodeRabbit | Major: AMBIGUOUS `difficulty` (`game_settings_resource.gd:105-114`) has docs between `@export_group` and the export, so the bot skips it and the validator then fails any batch that touches the file (on this note, `:119`) | Valid. Fixed in the scripts, not by moving the docs: section markers (`STANDALONE_ANNOTATIONS`) no longer join a member's annotation block, so `difficulty` is actionable and its docs are not detached. `test_export_group_is_not_a_member_annotation`; mocked bot run over the file passes the validator. |
| CodeRabbit | Generated unit tests (`b202b87`): mixed annotations, doc anchor and blank lines, detached docs, context bounds | All kept: reviewed, and they pass. |
| Review of the generated tests (@ikostan's request) | FLK-E501: the docstring of `test_docstring_inside_mixed_export_annotation_block_is_detached` is 95 characters (`:3268`) | Fixed: reworded to 85 characters, same meaning. All 13 cases checked against the code before this PR (12 fail there) and against each fix removed. |
| DeepSource | Critical, PTC-W0063: `next()` without a default in the round-trip test | Fixed as in #1359: `None` default and an assert naming the missing declaration (`50a27fd`). |

---

## Known Limitations / Follow-ups

- **#1368:** 48 functions with docstrings inside the body and 348 Sphinx tag lines, which neither script checks. Blocked by this PR.
- **After merge:** start the docs workflow by hand (`workflow_dispatch`) and merge its PRs quickly, so other PRs don't fail the validator on the 18 files with gaps.
- **Docs PR checks:** PRs opened with `GITHUB_TOKEN` don't trigger `pull_request` workflows; the App token (`DOCS_BOT_CLIENT_ID`) is still not configured.
- **No AMBIGUOUS members are left.** The 3 NON_COMPLIANT ones (`max_fuel`, `difficulty`, `starting_speed`) are regenerated by the bot. A mocked bot run over all 9 actionable members of `game_settings_resource.gd` passes the validator.
- **`difficulty` loses its hand-written docs on the bot's run:** they use `[br]`, which is not in the validator's approved BBCode tags, so the member is NON_COMPLIANT and regenerated. Whether to allow `[br]` is a separate decision.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Name extraction. | <ul><li>`_declared_name` reads the `NAME` inside the variant rule.</li><li>Var, const and enum extractors use it.</li></ul> | `.github/scripts/update_gdscript_docs.py`, `.github/scripts/validate_gdscript_docs.py` |
| Annotation handling. | <ul><li>Inline and standalone annotations split.</li><li>Export check covers inline `@export`.</li><li>No docs borrowed across inline-annotated lines.</li></ul> | `.github/scripts/update_gdscript_docs.py`, `.github/scripts/validate_gdscript_docs.py` |
| Review fixes (Sourcery). | <ul><li>Whole declarations (set/get blocks, multi-line values) as model context.</li><li>Validator uses the generator's docs anchor above `#` comments.</li></ul> | `.github/scripts/update_gdscript_docs.py`, `.github/scripts/validate_gdscript_docs.py` |
| Tests. | <ul><li>Section 12: 10 tests on real GDScript, including round trips, plus 6 generated by CodeRabbit.</li><li>Input-tag contract test ignores backlog findings.</li></ul> | `tests/ci/test_update_gdscript_docs.py` |

---

## Contributors

### Human contribution (@ikostan)

- **Investigation**
  - Noticed the docs bot had not opened a PR in a long time and suspected the last workflow update.
  - Shared the closed-PR list (last docs PR #1285) and the Google AI Studio usage page (no Gemini calls after Dec 3), which pointed to the bot running but finding nothing to do.
  - Spotted the function-body docstrings and Sphinx-style tags in `pause_menu.gd` and `main_menu.gd`, which became #1368.
- **Planning and decisions**
  - Decided to split the work into two issues in the current milestone: the parser bug (#1367) and the body-docstring and Sphinx cleanup (#1368).
  - Chose to start with #1367.
- **Coordination**
  - Controls every push: the branch is committed locally and waits for the go-ahead.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Investigation:** read the workflow run logs, found the audit's 169/169 result, compared the parser with a grep of the six subtrees and traced the three causes in both scripts.
  - **Issues:** drafted #1367 and #1368 from the repo templates, with counts, line references and the fix plan.
  - **Implementation:** the parser and validator fix, the 6 new tests and the rewritten contract test, at @ikostan's direction.
  - **Verification:** ran `tests/ci`, the audit, black, the old-script check and the three break-on-purpose runs.
