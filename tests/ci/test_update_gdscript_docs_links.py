# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_links.py
"""Docs generator tests: wrapped, broken and split BBCode references."""

import pytest

from tests.ci.docs_bot_helpers import (
    REBIND_SOURCE,
    good_member,
    make_decl,
    rebind_decl,
    rebind_member,
)


def wrapped_reference_lines(docs):
    """Doc lines from format_doc_lines() whose wrap splits [method save_input_mappings]
    between the tag kind and its target, as the docs bot can write them.
    """
    decl = make_decl(docs, name="rebind", params=[])
    for pad in range(1, 40):
        member = docs.MemberDoc.model_validate(
            good_member(
                name="rebind",
                summary="Binds an event to an action for the event's device.",
                description=" ".join(["word"] * pad)
                + " then saves with [method save_input_mappings] later.",
                parameters=[],
            )
        )
        lines = docs.format_doc_lines(member, decl, "")
        if any(line.rstrip().endswith("[method") for line in lines):
            return lines
    raise AssertionError(
        "No padding made format_doc_lines() wrap inside the reference."
    )


def test_find_dropped_references_sees_references_wrapped_across_lines(docs):
    """CodeRabbit (#1287): a reference the bot wrapped over two doc lines is still a
    reference, so dropping it on the next regeneration is reported.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = wrapped_reference_lines(docs)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Then saves with save_input_mappings later.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_keeps_wrapped_reference_written_on_one_line(docs):
    """The same reference on one line in the new text counts as kept."""
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = wrapped_reference_lines(docs)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Then saves with [method save_input_mappings] later.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_wrapped_reference_is_valid_bbcode(docs):
    """The validator's tokenizer already accepts the wrapped form, so the check must
    treat it as a reference too.
    """
    payload = docs.normalize_doc_payload(wrapped_reference_lines(docs))
    result = docs.validate_and_tokenize_bbcode(payload, "rebind")
    assert result.errors == []
    assert "method" in result.tags


# Whitespace before "]": a space, a tab, several spaces, and "]" wrapped to the next line.
CLOSING_GAPS = [" ", "\t", "   ", "\n## "]


def closing_gap_doc_lines(gap):
    """An old rebind() docstring whose reference has gap before its closing bracket."""
    text = f"## Caller saves with [method save_input_mappings{gap}] afterwards.\n"
    return text.splitlines(keepends=True)


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_reference_with_whitespace_before_bracket_is_valid_bbcode(docs, gap):
    """The validator strips the target, so whitespace before the "]" is valid."""
    payload = docs.normalize_doc_payload(closing_gap_doc_lines(gap))
    result = docs.validate_and_tokenize_bbcode(payload, "rebind")
    assert result.errors == []
    assert "method" in result.tags


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_find_dropped_references_sees_whitespace_before_bracket(docs, gap):
    """CodeRabbit (#1287): [method save_input_mappings ] is a valid reference, so
    rewriting it as plain text is reported, as written but with the space dropped.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = closing_gap_doc_lines(gap)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with save_input_mappings afterwards.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_find_dropped_references_keeps_reference_without_the_whitespace(docs, gap):
    """The same reference written without the space before "]" counts as kept."""
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = closing_gap_doc_lines(gap)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with [method save_input_mappings] afterwards.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


# An old docstring that opens a [code] span and never closes it: everything after it,
# [method rebind] included, is code to the validator. The reference before it is real.
UNCLOSED_CODE_DOC_LINES = [
    "## Caller saves with [method save_input_mappings]. Example:\n",
    "## [code][method rebind]\n",
]


@pytest.mark.parametrize("tag", ["[code]", "[CODE]"])
def test_unclosed_code_span_hides_the_rest_from_the_tokenizer(docs, tag):
    """The tokenizer reports the unclosed span and stops, so no tag after it counts."""
    lines = [line.replace("[code]", tag) for line in UNCLOSED_CODE_DOC_LINES]
    result = docs.validate_and_tokenize_bbcode(
        docs.normalize_doc_payload(lines), "rebind"
    )
    assert any("Unclosed '[code]'" in e for e in result.errors)
    assert result.tags == ["method", "code"]


@pytest.mark.parametrize("tag", ["[code]", "[CODE]"])
def test_find_dropped_references_skips_unclosed_code_span(docs, tag):
    """CodeRabbit (#1287): [method rebind] after an unclosed [code] is code, not a
    reference, so a fixed docstring may drop it. The reference before the span is
    still a reference and must survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [
        line.replace("[code]", tag) for line in UNCLOSED_CODE_DOC_LINES
    ]
    kept = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with [method save_input_mappings].",
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with save_input_mappings.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([kept], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


# Targets the tag grammar rejects: an empty qualifier part, a trailing dot, a leading dot
# and two qualifiers.
INVALID_TARGETS = [
    "OtherResource..save",
    "save_input_mappings.",
    ".save_input_mappings",
    "Settings.Inner.save",
]


@pytest.mark.parametrize("target", INVALID_TARGETS)
def test_invalid_reference_target_is_a_grammar_error(docs, target):
    """The validator already rejects these targets, so they are not references."""
    result = docs.validate_and_tokenize_bbcode(
        f"Saves with [method {target}].", "rebind"
    )
    assert result.errors == [
        f"rebind: Argument '{target}' in '[method]' violates method grammar."
    ]


@pytest.mark.parametrize("target", INVALID_TARGETS)
def test_find_dropped_references_ignores_invalid_targets(docs, target):
    """CodeRabbit (#1287): an old reference whose target breaks the tag grammar is not
    a reference, so the regenerated docstring may correct or drop it. A valid
    reference next to it must still survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [
        f"## Saves with [method {target}], then emits [signal bindings_changed].\n"
    ]
    corrected = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=(
                "Saves with [method OtherResource.save], then emits "
                "[signal bindings_changed]."
            ),
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves the mappings, then emits bindings_changed.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([corrected], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [signal bindings_changed]"
    ]


# Old docstrings where text around a code span or inside another token only looks like a
# link once that span is cut out. The tokenizer sees no valid reference in any of them.
SPLIT_BY_TOKEN_DOCS = [
    "Saves with [method save_input_[code]example[/code]mappings].",
    "Saves with [method [code]x[/code]save_input_mappings].",
    "Saves with [i [method save_input_mappings]] first.",
]


@pytest.mark.parametrize("text", SPLIT_BY_TOKEN_DOCS)
def test_tokenizer_sees_no_reference_across_tokens(docs, text):
    """The validator reads these at its own token boundaries: no valid link."""
    result = docs.validate_and_tokenize_bbcode(text, "rebind")
    assert result.errors
    assert result.references == []


@pytest.mark.parametrize("text", SPLIT_BY_TOKEN_DOCS)
def test_find_dropped_references_does_not_join_text_across_tokens(docs, text):
    """CodeRabbit (#1287): cutting a code span out must not make a reference that the
    validator never saw, so a docstring that fixes the text to plain words passes.
    A real reference after it must still survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [f"## {text} Emits [signal bindings_changed].\n"]
    fixed = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves with save_input_mappings. Emits [signal bindings_changed].",
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves with save_input_mappings. Emits bindings_changed.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([fixed], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [signal bindings_changed]"
    ]


def test_tokenizer_records_references_as_written(docs):
    """The tokenizer lists each valid link with its kind as written and its target
    stripped, in order and with repeats; [param] is not a link.
    """
    text = (
        "[METHOD save_input_mappings ] and [param action], then [signal\n"
        "bindings_changed]; [code][method rebind][/code] [method save_input_mappings]."
    )
    result = docs.validate_and_tokenize_bbcode(text, "rebind")
    assert result.errors == []
    assert result.references == [
        ("METHOD", "save_input_mappings"),
        ("signal", "bindings_changed"),
        ("method", "save_input_mappings"),
    ]


@pytest.mark.parametrize(
    "kind, return_type",
    [("function", "void"), ("signal", None), ("constant", None)],
    ids=["void-function", "signal", "constant"],
)
def test_find_dropped_references_ignores_returns_that_is_not_written(
    docs, kind, return_type
):
    """CodeRabbit (#1287): format_doc_lines() drops 'returns' for void functions and
    non-functions, so a reference moved there is lost and must be reported.
    """
    decl = rebind_decl(docs)
    decl.kind, decl.return_type = kind, return_type
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    member.returns = "nothing, but see [method save_input_mappings]."
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


@pytest.mark.parametrize("return_type", ["bool", None], ids=["typed", "untyped"])
def test_find_dropped_references_counts_returns_that_is_written(docs, return_type):
    """On a function that returns a value, a reference in 'returns' is written."""
    decl = rebind_decl(docs)
    decl.return_type = return_type
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    member.returns = "true once [method save_input_mappings] has run."
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


@pytest.mark.parametrize("kind", ["constant", "export", "enum"])
def test_find_dropped_references_ignores_parameters_that_are_not_written(docs, kind):
    """Parameter entries are only written for functions and signals."""
    decl = make_decl(docs, name="MAX_SPEED", kind=kind, params=[], return_type=None)
    decl.existing_doc_lines = ["## Top speed; see [method save_input_mappings].\n"]
    member = docs.MemberDoc.model_validate(
        good_member(
            name="MAX_SPEED",
            summary="Top speed.",
            parameters=[
                {"name": "x", "description": "See [method save_input_mappings]."}
            ],
        )
    )
    assert docs.find_dropped_references(
        [member], {"MAX_SPEED": decl}, REBIND_SOURCE
    ) == ["MAX_SPEED: [method save_input_mappings]"]


def test_find_dropped_references_requires_all_without_source(docs):
    """Without the file source every old reference must survive."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_checks_every_text_field(docs):
    """References may move to the summary, returns or a parameter description."""
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event and emits [signal bindings_changed].",
            parameters=[
                {"name": "action", "description": 'Action to bind, e.g. "fire".'},
                {
                    "name": "unbind_from",
                    "description": "Actions to clear; see [method save_input_mappings].",
                },
            ],
        )
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_skips_members_without_old_docs(docs):
    """Missing docstrings have nothing to preserve."""
    member = docs.MemberDoc.model_validate(good_member())
    targets = {"ensure_initial_focus": make_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_response_problems_reports_dropped_references(docs):
    """Dropped references are fed back like the other response problems."""
    member = rebind_member(docs, "Caller saves with save_input_mappings.")
    problems = docs.find_response_problems(
        [member], {"rebind"}, {"rebind": rebind_decl(docs)}, REBIND_SOURCE
    )
    assert len(problems) == 1
    assert "Existing BBCode references were dropped" in problems[0]
    assert "rebind: [method save_input_mappings]" in problems[0]
    assert "rebind: [signal bindings_changed]" in problems[0]
