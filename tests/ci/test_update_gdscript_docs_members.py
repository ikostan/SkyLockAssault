# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_members.py
"""Docs generator tests: member extraction on real gdtoolkit ASTs."""

import pytest

from tests.ci.docs_bot_helpers import (
    PRODUCTION_SCRIPTS,
    fake_client,
    gemini_reply,
)

# -----------------------------------------------------------------------------
# 12. Member extraction on real gdtoolkit ASTs
# -----------------------------------------------------------------------------
# gdtoolkit wraps a const/var/enum identifier in a variant rule
# (const_typed_assigned, class_var_typed_assgnd, enum_named, ...) and emits an
# inline `@export var x` annotation as its own statement on the var's line. The
# name extractors once missed both, so every constant, enum and export was
# skipped and the audit reported 169/169 compliant while 66 members had no docs.
# These tests parse real source instead of hand-built declarations.
MEMBER_FORMS_SOURCE = (
    "extends Node\n"
    "\n"
    "signal value_changed(old_value: int, new_value: int)\n"
    "enum Mode { SLOW, FAST }\n"
    "enum { ANON_A, ANON_B }\n"
    "const TYPED_CONST: int = 3\n"
    "const UNTYPED_CONST = 4\n"
    'const PreloadedScript = preload("res://scripts/core/globals.gd")\n'
    "const _PRIVATE_CONST := 5\n"
    "@export var inline_export: float = 1.0\n"
    "@export_range(0, 1) var ranged_export := 0.5\n"
    "@export\n"
    "var stacked_export: int = 2\n"
    "@export var _private_export := 6\n"
    "var plain_var := 1\n"
    "\n"
    "\n"
    "func public_method() -> void:\n"
    "\tpass\n"
)

EXPECTED_MEMBERS = {
    ("signal", "value_changed"),
    ("enum", "Mode"),
    ("constant", "TYPED_CONST"),
    ("constant", "UNTYPED_CONST"),
    ("constant", "PreloadedScript"),
    ("export", "inline_export"),
    ("export", "ranged_export"),
    ("export", "stacked_export"),
    ("function", "public_method"),
}

NOT_MEMBERS = ["ANON_A", "_PRIVATE_CONST", "_private_export", "plain_var"]


def test_parser_extracts_every_contract_member_kind(docs):
    """Constants, named enums and inline or stacked exports are all collected."""
    decls, ok = docs.parse_declarations_from_ast(MEMBER_FORMS_SOURCE)
    assert ok
    assert {(d.kind, d.name) for d in decls} == EXPECTED_MEMBERS


def test_validator_flags_every_undocumented_contract_member(validator, tmp_path):
    """The validator reports the same members the generator collects."""
    gd_file = tmp_path / "member_forms.gd"
    gd_file.write_text(MEMBER_FORMS_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    for _, name in EXPECTED_MEMBERS:
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name
    for name in NOT_MEMBERS:
        assert not any(f"'{name}'" in e for e in errors), name


def test_production_audit_sees_non_function_members(docs):
    """Guard against the extractors silently going blind again.

    The production scripts declare dozens of public constants and exports.
    """
    kinds = {}
    for script in PRODUCTION_SCRIPTS:
        decls, ok = docs.parse_declarations_from_ast(script.read_text(encoding="utf-8"))
        assert ok, script
        for d in decls:
            kinds[d.kind] = kinds.get(d.kind, 0) + 1
    assert kinds.get("constant", 0) >= 50
    assert kinds.get("export", 0) >= 30
    assert kinds.get("enum", 0) >= 1


BACK_TO_BACK_SOURCE = (
    "extends Node\n"
    "\n"
    "## Documented first export.\n"
    "@export var first_export: int = 1\n"
    "@export var second_export: int = 2\n"
    "@export var third_export: int = 3\n"
    "const AFTER_EXPORTS: int = 4\n"
)


def test_inline_annotation_line_does_not_join_next_declaration(docs):
    """Keep an inline-annotated line out of the next declaration's block.

    `@export var a` directly above `@export var b` is a's line, not b's annotation
    block: b must not inherit a's docs or get its docs inserted above a.
    """
    decls, ok = docs.parse_declarations_from_ast(BACK_TO_BACK_SOURCE)
    assert ok
    by_name = {d.name: d for d in decls}
    assert by_name["first_export"].existing_doc_lines
    for name in ("second_export", "third_export", "AFTER_EXPORTS"):
        decl = by_name[name]
        assert decl.existing_doc_lines == [], name
        assert decl.insert_line == decl.decl_line, name


def test_validator_does_not_borrow_docs_across_inline_annotations(validator, tmp_path):
    """The validator agrees: only the undocumented back-to-back members are flagged."""
    gd_file = tmp_path / "back_to_back.gd"
    gd_file.write_text(BACK_TO_BACK_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert not any("'first_export'" in e for e in errors)
    for name in ("second_export", "third_export", "AFTER_EXPORTS"):
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name


ROUND_TRIP_MEMBERS_GD = (
    "extends Node\n"
    "\n"
    "enum Mode { SLOW, FAST }\n"
    "const MAX_SPEED: float = 10.0\n"
    "@export var first_export: int = 1\n"
    "@export var second_export: int = 2\n"
    "@export_range(0, 1)\n"
    "var stacked_export: float = 0.5\n"
)
ROUND_TRIP_MEMBER_NAMES = [
    "Mode",
    "MAX_SPEED",
    "first_export",
    "second_export",
    "stacked_export",
]


def test_round_trip_documents_constants_enums_and_exports(
    docs, validator, tmp_path, sleeps
):
    """Document constants, enums and exports end to end.

    Each docstring lands directly above its own declaration (above the annotation
    line when stacked), the result passes the validator, and code bytes are
    unchanged.
    """
    gd_file = tmp_path / "members.gd"
    gd_file.write_text(ROUND_TRIP_MEMBERS_GD, encoding="utf-8")
    replies = [
        {
            "name": n,
            "summary": f"Summary for {n}.",
            "description": None,
            "parameters": [],
            "returns": None,
        }
        for n in ROUND_TRIP_MEMBER_NAMES
    ]
    client = fake_client(*[gemini_reply(*replies)] * 5)

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    lines = change.proposed_source.splitlines()
    for name, decl_prefix in [
        ("Mode", "enum Mode"),
        ("MAX_SPEED", "const MAX_SPEED"),
        ("first_export", "@export var first_export"),
        ("second_export", "@export var second_export"),
        ("stacked_export", "@export_range(0, 1)"),
    ]:
        idx = next((i for i, l in enumerate(lines) if l.startswith(decl_prefix)), None)
        assert idx is not None, f"no line starts with {decl_prefix!r}"
        assert lines[idx - 1] == f"## Summary for {name}.", name
    assert docs.compute_non_doc_bytes_sha256(
        ROUND_TRIP_MEMBERS_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


MULTI_LINE_DECLS_SOURCE = (
    "extends Node\n"
    "\n"
    "@export var clamped: int = 3:\n"
    "\tset(value):\n"
    "\t\tclamped = clampi(value, 0, 9)\n"
    "\n"
    "const LOOKUP: Dictionary = {\n"
    '\t"a": 1,\n'
    "}\n"
    "enum Mode {\n"
    "\tSLOW,\n"
    "\tFAST,\n"
    "}\n"
)


def test_declaration_snippets_include_the_whole_declaration(docs):
    """Send setters, multi-line values and enum bodies to the model.

    A property with a set/get block is two statements starting on the var's
    line; the snippet must cover both (Sourcery review on #1369).
    """
    decls, ok = docs.parse_declarations_from_ast(MULTI_LINE_DECLS_SOURCE)
    assert ok
    snippets = {d.name: d.context_snippet for d in decls}
    assert snippets["clamped"] == (
        "@export var clamped: int = 3:\n"
        "\tset(value):\n"
        "\t\tclamped = clampi(value, 0, 9)\n"
    )
    assert snippets["LOOKUP"] == 'const LOOKUP: Dictionary = {\n\t"a": 1,\n}\n'
    assert snippets["Mode"] == "enum Mode {\n\tSLOW,\n\tFAST,\n}\n"


COMMENT_ABOVE_ANNOTATION_SOURCE = (
    "extends Node\n"
    "\n"
    "## Documented export.\n"
    "# Ordinary comment between the docs and the annotation.\n"
    "@export_range(0, 1)\n"
    "var documented: float = 0.5\n"
    "\n"
    "## Documented function.\n"
    "# Ordinary comment between the docs and the annotation.\n"
    '@warning_ignore("unused_private_class_variable")\n'
    "func documented_func() -> void:\n"
    "\tpass\n"
    "\n"
    "# Ordinary comment, no docs yet.\n"
    "@export_range(0, 1)\n"
    "var undocumented: float = 0.5\n"
)


def test_validator_accepts_docs_above_comments_before_annotation(
    docs, validator, tmp_path, sleeps
):
    """Use the same docs anchor in the generator and the validator.

    The generator reads and writes docs above ordinary `#` comments that sit
    directly above a member's annotations; the validator must accept them
    there (Sourcery review on #1369), including docs the bot just wrote.
    """
    decls, ok = docs.parse_declarations_from_ast(COMMENT_ABOVE_ANNOTATION_SOURCE)
    assert ok
    for d in decls:
        docs.classify_member(d)
    status = {d.name: d.status for d in decls}
    assert status["documented"] == docs.DocStatus.COMPLIANT
    assert status["documented_func"] == docs.DocStatus.COMPLIANT
    assert status["undocumented"] == docs.DocStatus.MISSING

    gd_file = tmp_path / "comments.gd"
    gd_file.write_text(COMMENT_ABOVE_ANNOTATION_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert [e for e in errors if "'documented" in e] == []
    assert any("'undocumented' is missing docstrings." in e for e in errors)

    reply = {
        "name": "undocumented",
        "summary": "Summary for undocumented.",
        "description": None,
        "parameters": [],
        "returns": None,
    }
    client = fake_client(*[gemini_reply(reply)] * 3)
    change = docs.prepare_file_change(client, gd_file, check_mode=False)
    assert change is not None
    assert (
        "## Summary for undocumented.\n# Ordinary comment, no docs yet.\n"
        in change.proposed_source
    )
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


SAME_LINE_DECLS_SOURCE = (
    "extends Node\n"
    "\n"
    "@export var first_on_line: int = 1; var plain_on_line: int = 2\n"
    "var plain_first: int = 3; @export var exported_second: int = 4\n"
)


def test_inline_annotation_applies_only_to_the_next_declaration(
    docs, validator, tmp_path
):
    """Attach an inline annotation to one declaration, not to its whole line.

    With two declarations on one line, `@export` covers only the declaration
    right after it (CodeRabbit review on #1369), in both scripts.
    """
    decls, ok = docs.parse_declarations_from_ast(SAME_LINE_DECLS_SOURCE)
    assert ok
    assert {(d.kind, d.name) for d in decls} == {
        ("export", "first_on_line"),
        ("export", "exported_second"),
    }

    gd_file = tmp_path / "same_line.gd"
    gd_file.write_text(SAME_LINE_DECLS_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    for name in ("first_on_line", "exported_second"):
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name
    for name in ("plain_on_line", "plain_first"):
        assert not any(f"'{name}'" in e for e in errors), name


@pytest.mark.parametrize(
    "annotations",
    [
        '@export\n@warning_ignore("unused_private_class_variable") ',
        '@warning_ignore("unused_private_class_variable")\n@export ',
        '@warning_ignore("unused_private_class_variable") @export ',
        '@export @warning_ignore("unused_private_class_variable") ',
    ],
    ids=["standalone-export", "inline-export", "export-last", "export-first"],
)
def test_export_detection_with_mixed_annotations(
    docs, validator, tmp_path, annotations
):
    """Either position of @export counts, and a warning annotation alone does not."""
    source = (
        "extends Node\n"
        + annotations
        + "var configured: int\n"
        + '@warning_ignore("unused_private_class_variable") var plain: int\n'
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert [(d.kind, d.name) for d in decls] == [("export", "configured")]
    assert decls[0].insert_line == 2

    gd_file = tmp_path / "mixed_annotations.gd"
    gd_file.write_text(source, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert len(errors) == 1
    assert errors[0].endswith("Exported property 'configured' is missing docstrings.")


@pytest.mark.parametrize("blank_line", ["", "\n"], ids=["attached", "separated"])
@pytest.mark.parametrize(
    ("declaration", "kind", "name", "label"),
    [
        ("const LIMIT := 5", "constant", "LIMIT", "Public constant"),
        ("enum Mode { ACTIVE = 1 }", "enum", "Mode", "Public enum"),
        ("signal ready_to_start", "signal", "ready_to_start", "Public signal"),
    ],
    ids=["constant", "enum", "signal"],
)
def test_annotated_member_doc_anchor_stops_at_blank_line(
    docs, validator, tmp_path, declaration, kind, name, label, blank_line
):
    """Ordinary comments join an annotation block; a blank line breaks it."""
    source = (
        "extends Node\n"
        "## Documents the member.\n"
        f"{blank_line}"
        "# Keep this comment with the annotation.\n"
        '@warning_ignore("unused_signal")\n'
        f"{declaration}\n"
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert [(d.kind, d.name) for d in decls] == [(kind, name)]
    decl = decls[0]
    assert decl.insert_line == (4 if blank_line else 3)
    docs.classify_member(decl)
    expected_status = docs.DocStatus.MISSING if blank_line else docs.DocStatus.COMPLIANT
    assert decl.status is expected_status

    gd_file = tmp_path / "annotation_anchor.gd"
    gd_file.write_text(source, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    if blank_line:
        assert errors == [f"{gd_file}:6 {label} '{name}' is missing docstrings."]
    else:
        assert errors == []


def test_docstring_inside_mixed_export_annotation_block_is_detached(
    docs, validator, tmp_path
):
    """Docs below a standalone annotation stay detached when the export is inline."""
    source = (
        "extends Node\n"
        "## Configures the maximum speed.\n"
        '@warning_ignore("unused_private_class_variable")\n'
        "## This line belongs above the annotation block.\n"
        "@export var max_speed: float\n"
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    (decl,) = decls
    assert decl.existing_doc_lines == ["## Configures the maximum speed.\n"]
    docs.classify_member(decl)
    assert decl.status is docs.DocStatus.AMBIGUOUS

    gd_file = tmp_path / "detached_export_doc.gd"
    gd_file.write_text(source, encoding="utf-8")
    assert validator.validate_file(gd_file) == [
        f"{gd_file}: Docstring placed between annotation and exported property "
        "'max_speed' (line 4)."
    ]


def test_long_declaration_context_is_bounded(docs, monkeypatch):
    """Keep the declaration and its first body lines when the context limit is hit."""
    monkeypatch.setattr(docs, "MAX_CONTEXT_LINES", 2)
    source = "extends Node\nconst ITEMS = [\n\t1,\n\t2,\n\t3,\n]\n"
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    (decl,) = decls
    assert decl.context_snippet == "const ITEMS = [\n\t1,\n\t2,\n"


def test_multiline_signal_context_stops_before_next_member(docs):
    """Include the complete signature without the following member or its docs."""
    signature = "signal moved(\n\tprevious: Vector2,\n\tcurrent: Vector2\n)\n"
    source = "extends Node\n" + signature + "## Default speed.\nconst SPEED = 5\n"

    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    signal, constant = decls
    assert signal.kind == "signal"
    assert signal.context_snippet == signature
    assert constant.existing_doc_lines == ["## Default speed.\n"]


def test_function_snippet_preserves_multiline_string_contents(docs):
    """Gemini receives literal source inside multiline strings unchanged."""
    source = (
        'func visible() -> void:\n\tvar example = """\n'
        '## :param value: literal text\n\t"""\n\tpass\n'
    )

    (decl,), ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert "## :param value: literal text\n" in decl.context_snippet


EXPORT_GROUP_SOURCE = (
    "@tool\n"
    "extends Resource\n"
    "\n"
    '@export_group("Gameplay")\n'
    "## Documented below the group marker.\n"
    "@export var documented: float = 1.0\n"
    "\n"
    '@export_group("Input")\n'
    "@export var undocumented: String = ''\n"
)


def test_export_group_is_not_a_member_annotation(docs, validator, tmp_path, sleeps):
    """Keep section markers out of the next member's annotation block.

    `@export_group` starts an Inspector group; Godot reads the member's docs
    below it, directly above the member. Both scripts must accept them there,
    and the bot must insert new docs below the marker, not above it
    (game_settings_resource.gd `difficulty`, CodeRabbit review on #1369).
    """
    decls, ok = docs.parse_declarations_from_ast(EXPORT_GROUP_SOURCE)
    assert ok
    for d in decls:
        docs.classify_member(d)
    status = {d.name: d.status for d in decls}
    assert status == {
        "documented": docs.DocStatus.COMPLIANT,
        "undocumented": docs.DocStatus.MISSING,
    }

    gd_file = tmp_path / "groups.gd"
    gd_file.write_text(EXPORT_GROUP_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert [e for e in errors if "'documented'" in e or "between" in e] == []

    reply = {
        "name": "undocumented",
        "summary": "Summary for undocumented.",
        "description": None,
        "parameters": [],
        "returns": None,
    }
    client = fake_client(*[gemini_reply(reply)] * 3)
    change = docs.prepare_file_change(client, gd_file, check_mode=False)
    assert change is not None
    assert (
        '@export_group("Input")\n## Summary for undocumented.\n@export var undocumented'
        in change.proposed_source
    )
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []
