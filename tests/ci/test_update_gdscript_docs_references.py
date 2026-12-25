# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_references.py
"""Docs generator tests: keeping BBCode references when a docstring is rewritten."""

import pytest

from tests.ci.docs_bot_helpers import (
    REBIND_DOC_LINES,
    REBIND_SOURCE,
    good_member,
    make_decl,
    rebind_decl,
    rebind_member,
)


def test_find_dropped_references_flags_plain_text_rewrite(docs):
    """PR #1285: references rewritten as plain words are reported."""
    member = rebind_member(
        docs, "Caller saves with save_input_mappings. Emits bindings_changed."
    )
    dropped = docs.find_dropped_references(
        [member], {"rebind": rebind_decl(docs)}, REBIND_SOURCE
    )
    assert dropped == [
        "rebind: [method save_input_mappings]",
        "rebind: [signal bindings_changed]",
    ]


def test_find_dropped_references_passes_kept_references(docs):
    """Kept references pass; dropping [param] and the class bracket is allowed."""
    member = rebind_member(
        docs,
        "Removes the input from each action in [code]unbind_from[/code] first. "
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_allows_dropping_stale_targets(docs):
    """A reference whose target is gone from the code may be dropped (rule 10)."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_ignores_names_only_in_comments(docs):
    """A name that survives only in comments counts as gone from the code."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "# save_input_mappings was removed\n## See save_input_mappings.\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_ignores_names_only_in_inline_comments(docs):
    """A name left only in an inline comment after code counts as gone too."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "func save_all() -> void:\n\tpass  # was save_input_mappings\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_allows_dropping_names_only_in_strings(docs):
    """Qodo (#1287): a name left only in a string is not a live target, so a
    reference to it may be dropped (rewritten: strings used to count as code).
    """
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        'func save_all() -> void:\n\tcall("save_input_mappings")\n',
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_keeps_declared_targets_used_via_strings(docs):
    """A target still declared in the file stays live, even if code reaches it only
    through a string such as connect("bindings_changed", ...).
    """
    member = rebind_member(docs, "Caller saves with [method save_input_mappings].")
    source = REBIND_SOURCE.replace(
        "\tbindings_changed.emit()\n", '\temit_signal("bindings_changed")\n'
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [signal bindings_changed]"
    ]


def test_find_dropped_references_ignores_other_objects_members(docs):
    """Qodo (#1287): other.name is another object's member, not this file's target."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "func save_all() -> void:\n\tstore.save_input_mappings()\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


@pytest.mark.parametrize("prefix", ["self.", "super.", "self . "])
def test_find_dropped_references_counts_self_and_super_access(docs, prefix):
    """self.name and super.name are this file's (or its base class's) members."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        f"func save_all() -> void:\n\t{prefix}save_input_mappings()\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [method save_input_mappings]"
    ]


# 91 characters: with "]" the word is 92, which fits a top-level doc line ("## " is 3 of
# the 95 columns) but not one in an inner class ("\t## " is 4), where textwrap splits it.
LONG_TARGET = "refresh_" + "x" * 83
LONG_REF_SOURCE = (
    "extends Node\n"
    "class Inner:\n"
    "\tfunc step() -> void:\n"
    f"\t\t{LONG_TARGET}()\n"
    f"\tfunc {LONG_TARGET}() -> void:\n"
    "\t\tpass\n"
)


def long_ref_decl(docs):
    """Inner.step(), indented one tab, whose old docstring links LONG_TARGET."""
    decl = make_decl(docs, name="step", params=[])
    decl.insert_line = 3
    decl.existing_doc_lines = [f"\t## Calls [method {LONG_TARGET}] first.\n"]
    return decl


def test_declaration_indent_is_the_declaration_lines_indentation(docs):
    """The docstring gets the indentation of its declaration line, none at the top."""
    lines = LONG_REF_SOURCE.splitlines(keepends=True)
    inner_decl = long_ref_decl(docs)
    top_decl = make_decl(docs, name="step", params=[])
    assert docs.declaration_indent(lines, inner_decl) == "\t"
    assert docs.declaration_indent(lines, top_decl) == ""


def test_find_dropped_references_wraps_with_the_declaration_indent(docs):
    """Qodo (#1287): the check wraps the docstring as it will be written. In an inner
    class the indentation splits LONG_TARGET's reference, so the written docstring
    loses it; the check must report that instead of passing an unindented copy.
    """
    member = docs.MemberDoc.model_validate(
        good_member(
            name="step", summary=f"Calls [method {LONG_TARGET}] first.", parameters=[]
        )
    )
    decl = long_ref_decl(docs)
    written = docs.format_doc_lines(member, decl, "\t")
    assert f"[method {LONG_TARGET}]" not in docs.normalize_doc_payload(written)
    targets = {"step": decl}
    assert docs.find_dropped_references([member], targets, LONG_REF_SOURCE) == [
        f"step: [method {LONG_TARGET}]"
    ]
    assert docs.find_dropped_references([member], targets) == []


# Old docstring of GameSettingsResource.max_speed: a reference into another class.
MAX_SPEED_DOC_LINES = [
    "## Top speed, copied with [member min_speed] through "
    "[method SpeedResource.set_speed_limits].\n",
]
MAX_SPEED_SOURCE = (
    "class_name GameSettingsResource\n"
    "extends Resource\n"
    "@export var min_speed: float = 0.0\n"
    "@export var max_speed: float = 1.0\n"
)


def max_speed_member(docs, summary):
    """A valid regenerated max_speed docstring with the given summary."""
    return docs.MemberDoc.model_validate(
        good_member(name="max_speed", summary=summary, parameters=[])
    )


def max_speed_decl(docs, doc_lines=None):
    """max_speed as an export, with MAX_SPEED_DOC_LINES as its old docstring."""
    decl = make_decl(docs, name="max_speed", params=[])
    decl.kind = "export"
    decl.existing_doc_lines = list(doc_lines or MAX_SPEED_DOC_LINES)
    return decl


def test_find_dropped_references_keeps_references_into_other_classes(docs):
    """Qodo (#1287): [method SpeedResource.set_speed_limits] can't be checked from
    this file, so dropping it is reported even though the name isn't in the code.
    """
    member = max_speed_member(docs, "Top speed, copied with [member min_speed].")
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets, MAX_SPEED_SOURCE) == [
        "max_speed: [method SpeedResource.set_speed_limits]"
    ]


def test_find_dropped_references_passes_kept_references_into_other_classes(docs):
    """Keeping the external reference passes."""
    member = max_speed_member(
        docs,
        "Top speed, copied with [member min_speed] through "
        "[method SpeedResource.set_speed_limits].",
    )
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets, MAX_SPEED_SOURCE) == []


@pytest.mark.parametrize(
    "ref, source_extra, stale",
    [
        # Qualified with the file's own class_name: checked against this file.
        ("[member GameSettingsResource.min_speed]", "", False),
        ("[member GameSettingsResource.old_speed]", "", True),
        # Qualified with a local enum: its values are this file's names.
        ("[constant Mode.FAST]", "enum Mode { SLOW, FAST }\n", False),
        ("[constant Mode.TURBO]", "enum Mode { SLOW, FAST }\n", True),
        # Qualified with a local inner class.
        (
            "[method Limits.clamp_speed]",
            "class Limits:\n\tfunc clamp_speed():\n\t\tpass\n",
            False,
        ),
        (
            "[method Limits.gone]",
            "class Limits:\n\tfunc clamp_speed():\n\t\tpass\n",
            True,
        ),
        # The same names behind another class's qualifier are never stale here.
        ("[member OtherResource.old_speed]", "", False),
        ("[constant OtherEnum.TURBO]", "enum Mode { SLOW, FAST }\n", False),
    ],
)
def test_find_dropped_references_resolves_local_qualifiers(
    docs, ref, source_extra, stale
):
    """A qualifier naming this file's class_name, enum or inner class points into the
    file: the reference may be dropped once its name is gone, like an unqualified
    one. Any other qualifier keeps the reference.
    """
    member = max_speed_member(docs, "Top speed.")
    targets = {"max_speed": max_speed_decl(docs, [f"## Top speed, see {ref}.\n"])}
    dropped = docs.find_dropped_references(
        [member], targets, MAX_SPEED_SOURCE + source_extra
    )
    assert dropped == ([] if stale else [f"max_speed: {ref}"])


def test_find_dropped_references_keeps_external_references_without_source(docs):
    """Without the file source every reference, external ones included, must survive."""
    member = max_speed_member(docs, "Top speed.")
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets) == [
        "max_speed: [member min_speed]",
        "max_speed: [method SpeedResource.set_speed_limits]",
    ]


@pytest.mark.parametrize(
    "source, expected",
    [
        ('call("save")  # note\n', {"call"}),
        ("var c = '#fff' + name\n", {"var", "c", "name"}),
        ('var t = """a\nhidden\n"""\n', {"var", "t"}),
        ('var s = "a \\" hidden"\n', {"var", "s"}),
        ("other.hidden()\nself.mine()\nsuper.base()\n", {"other", "mine", "base"}),
        ("var f = 1.5e3\n", {"var", "f"}),
        ('emit_signal(&"changed")\n', {"emit_signal"}),
    ],
    ids=[
        "string-and-comment",
        "single-quoted-string",
        "triple-quoted-string",
        "escaped-quote",
        "member-access",
        "float-exponent",
        "stringname",
    ],
)
def test_code_names_in(docs, source, expected):
    """Only names this file's code uses: no comments, strings or other.member."""
    assert docs.code_names_in(source) == expected


@pytest.mark.parametrize("tag", ["code", "CODE", "Code"])
def test_find_dropped_references_ignores_examples_in_code_spans(docs, tag):
    """Sourcery (#1287): a tag inside [code]...[/code] is a literal example, not a
    link, so changing or removing the example is not a dropped reference.
    """
    decl = rebind_decl(docs)
    decl.existing_doc_lines = REBIND_DOC_LINES + [
        f"## Example: [{tag}][method rebind][/{tag}] in a script.\n"
    ]
    member = rebind_member(
        docs,
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_find_dropped_references_code_span_is_not_a_kept_link(docs):
    """A reference the new text only quotes inside [code] is no longer a link."""
    member = rebind_member(
        docs,
        "Caller saves with [code][method save_input_mappings][/code]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_spans_code_across_lines(docs):
    """A [code] span wrapped over two doc lines is still skipped."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = REBIND_DOC_LINES + [
        "## Example: [code]call_deferred(\n",
        "## [method rebind])[/code].\n",
    ]
    member = rebind_member(
        docs,
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_strip_gdscript_comments_can_drop_strings(docs):
    """keep_strings=False empties strings but keeps quotes and newlines."""
    source = 'var a = "x # y"  # z\nvar t = """1\n2"""\n'
    assert (
        docs.strip_gdscript_comments(source, keep_strings=False)
        == 'var a = ""  \nvar t = """\n"""\n'
    )


def test_find_dropped_references_hash_in_string_is_not_a_comment(docs):
    """A '#' inside a string doesn't hide the code after it on the same line."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        'func save_all() -> void:\n\tprint("#ff0000", save_input_mappings)\n',
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [method save_input_mappings]"
    ]


def uppercase_rebind_decl(docs):
    """rebind() whose old docstring spells the tag kinds in upper or mixed case."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = [
        line.replace(
            "[method save_input_mappings]", "[METHOD save_input_mappings]"
        ).replace("[signal bindings_changed]", "[Signal bindings_changed]")
        for line in REBIND_DOC_LINES
    ]
    return decl


def test_find_dropped_references_flags_dropped_uppercase_references(docs):
    """Qodo (#1287): [METHOD x] passes the validator, so dropping it is reported too,
    in the spelling the old docstring used.
    """
    member = rebind_member(
        docs, "Caller saves with save_input_mappings. Emits bindings_changed."
    )
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [METHOD save_input_mappings]",
        "rebind: [Signal bindings_changed]",
    ]


@pytest.mark.parametrize(
    "description",
    [
        "Caller saves with [METHOD save_input_mappings]. "
        "Emits [Signal bindings_changed].",
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    ],
    ids=["kept-as-written", "kind-lowercased"],
)
def test_find_dropped_references_keeps_uppercase_references_in_any_case(
    docs, description
):
    """An uppercase reference counts as kept as written or with the kind lowercased."""
    member = rebind_member(docs, description)
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_target_case_must_match(docs):
    """Only the tag kind is case-insensitive: a recased target is a different name."""
    member = rebind_member(
        docs,
        "Caller saves with [method Save_Input_Mappings]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_allows_dropping_stale_uppercase_references(docs):
    """An uppercase reference whose target is gone from the code may be dropped."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_response_problems_reports_dropped_uppercase_references(docs):
    """The retry feedback names the dropped uppercase reference as written."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    targets = {"rebind": uppercase_rebind_decl(docs)}
    problems = docs.find_response_problems([member], {"rebind"}, targets, REBIND_SOURCE)
    assert any("[METHOD save_input_mappings]" in p for p in problems), problems


@pytest.mark.parametrize(
    "source, expected",
    [
        ("var a = 1  # note\n", "var a = 1  \n"),
        ("# whole line\nvar a = 1\n", "\nvar a = 1\n"),
        ('var c = "#fff"  # color\n', 'var c = "#fff"  \n'),
        ("var c = '#fff'\n", "var c = '#fff'\n"),
        ('var s = "a \\" # b"  # c\n', 'var s = "a \\" # b"  \n'),
        ('var t = """x\n# y\n"""  # z\n', 'var t = """x\n# y\n"""  \n'),
        ('var n = &"x#y" + ^"p#q"  # z\n', 'var n = &"x#y" + ^"p#q"  \n'),
        ('var u = "open\nvar b = 2  # z\n', 'var u = "open\nvar b = 2  \n'),
        ("var a = 1  # no newline at end", "var a = 1  "),
    ],
    ids=[
        "inline",
        "full-line",
        "hash-in-double-quotes",
        "hash-in-single-quotes",
        "escaped-quote",
        "triple-quoted",
        "stringname-nodepath",
        "unterminated-string",
        "no-trailing-newline",
    ],
)
def test_strip_gdscript_comments(docs, source, expected):
    """Comments go, string contents stay, and newlines are kept."""
    assert docs.strip_gdscript_comments(source) == expected


def repeated_rebind_decl(docs, extra_line):
    """rebind() whose old docstring also links a target again in a parameter line."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = [
        line
        for line in REBIND_DOC_LINES
        if not line.startswith("## [param unbind_from]")
    ] + [extra_line]
    return decl


REPEATED_PARAM_LINE = (
    "## [param unbind_from]: Actions to clear; caller saves with "
    "[method save_input_mappings].\n"
)
KEPT_DESCRIPTION = (
    "Caller saves with [method save_input_mappings]. Emits [signal bindings_changed]."
)


def repeated_member(docs, param_description):
    """A rebind() docstring that keeps the description links and sets unbind_from."""
    return docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=KEPT_DESCRIPTION,
            parameters=[
                {"name": "action", "description": 'Action to bind, e.g. "fire".'},
                {"name": "unbind_from", "description": param_description},
            ],
        )
    )


def test_find_dropped_references_flags_a_lost_repeated_copy(docs):
    """Sourcery (#1287): a target linked twice keeps both links. Dropping the copy in
    the parameter line is reported, even though the description still links it.
    """
    member = repeated_member(docs, "Actions to clear; caller saves the mappings.")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings] (kept 1 of 2)"
    ]


@pytest.mark.parametrize(
    "param_description",
    [
        "Actions to clear; caller saves with [method save_input_mappings].",
        "Actions to clear; see [method save_input_mappings] and "
        "[method save_input_mappings].",
    ],
    ids=["same-count", "more-copies"],
)
def test_find_dropped_references_passes_all_copies_kept(docs, param_description):
    """Keeping every copy (or adding more) passes."""
    member = repeated_member(docs, param_description)
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_counts_copies_in_any_case(docs):
    """[METHOD x] and [method x] are copies of one reference, counted together."""
    line = REPEATED_PARAM_LINE.replace("[method", "[METHOD")
    member = repeated_member(
        docs, "Actions to clear; see [method save_input_mappings]."
    )
    targets = {"rebind": repeated_rebind_decl(docs, line)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_ignores_copies_in_code_spans(docs):
    """A copy inside [code] is an example, not a link, so it isn't counted."""
    line = (
        "## [param unbind_from]: Actions to clear, as in "
        "[code][method save_input_mappings][/code].\n"
    )
    member = repeated_member(docs, "Actions to clear.")
    targets = {"rebind": repeated_rebind_decl(docs, line)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_allows_dropping_copies_of_stale_targets(docs):
    """A target gone from the code may lose some or all of its copies (rule 10)."""
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    member = repeated_member(docs, "Actions to clear.")
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_response_problems_reports_lost_copies(docs):
    """The retry feedback says how many copies were kept."""
    member = repeated_member(docs, "Actions to clear; caller saves the mappings.")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    problems = docs.find_response_problems([member], {"rebind"}, targets, REBIND_SOURCE)
    assert len(problems) == 1
    assert "rebind: [method save_input_mappings] (kept 1 of 2)" in problems[0]
