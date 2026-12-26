# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_docstring_text_loss.py
"""Cases where the doc style migration must not lose documentation text (#1368)."""

# pytest fixtures are passed by name
# pylint: disable=redefined-outer-name,duplicate-code

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / ".github/scripts"


@pytest.fixture(scope="module")
def style():
    """The module under test."""
    name = "docstring_style"
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def migrate(style, source):
    """Migrate source and assert that a second run changes nothing."""
    migrated = style.migrate_doc_style(source)[0]
    assert style.migrate_doc_style(migrated)[0] == migrated
    return migrated


@pytest.mark.parametrize(
    "above, body",
    [
        ("Returns 1 on failure.", "Returns -1 on failure."),
        ("True when a == b.", "True when a != b."),
        ("Reads speed.", "Reads Speed."),
        ("It is not safe to call twice.", "safe to call twice."),
    ],
    ids=["sign", "operator", "case", "part-of-a-sentence"],
)
def test_body_text_that_differs_is_kept(style, above, body):
    """Only a whole sentence with the same characters counts as a repeat."""
    source = f"## {above}\nfunc _a():\n\t## {body}\n\tpass\n"

    assert migrate(style, source) == source
    assert style.find_style_errors(source)


@pytest.mark.parametrize(
    "above",
    ["## Starts. Then saves.\n", "## Starts.\n## Then\n## saves.\n"],
    ids=["one-line", "rewrapped"],
)
def test_repeated_sentences_are_still_dropped(style, above):
    """Wrapping does not make a copy look different."""
    source = f"{above}func _a():\n\t## Then saves.\n\tpass\n"

    assert migrate(style, source) == f"{above}func _a():\n\tpass\n"


def test_another_parameters_words_do_not_count(style):
    """A repeat is judged against the same parameter only."""
    source = (
        "## [param a]: Left value.\n"
        "## [param b]: Right value.\n"
        "## :param a: Right value.\n"
        "func _f(a, b):\n"
        "\tpass\n"
    )

    assert migrate(style, source) == source


def test_a_wrapped_parameter_repeat_is_dropped(style):
    """The continuation line belongs to the description."""
    above = "## [param a]: Left value of\n## the pair.\n"
    source = f"{above}## :param a: Left value of the pair.\nfunc _f(a):\n\tpass\n"

    assert migrate(style, source) == f"{above}func _f(a):\n\tpass\n"


def test_both_blocks_are_compared_after_conversion(style):
    """A match that only shows once tags are converted is found in one run."""
    source = (
        "## :rtype: float (The result)\n"
        "func _a() -> float:\n"
        "\t## Returns the result.\n"
        "\tpass\n"
    )

    assert migrate(style, source) == (
        "## Returns the result.\nfunc _a() -> float:\n\tpass\n"
    )


@pytest.mark.parametrize(
    "source",
    [
        "## :type value: String\nfunc _echo(value):\n\tpass\n",
        "## :rtype: String\nfunc _echo(value):\n\tpass\n",
        "## :rtype: void\nfunc _stop():\n\tpass\n",
        "## :rtype: None\nfunc value(): return 1\n",
        '## :rtype: int\nfunc value(label: String = "-> int:") -> float:\n\treturn 1.0\n',
        "## :rtype: int\nfunc value(\n\t# -> int:\n) -> float:\n\treturn 1.0\n",
        '## :type fake: int\nfunc value(label: String = ", fake: int"):\n\tpass\n',
        '## :rtype: int\nfunc value(label: String = "escaped \\" -> int:") -> float:\n\tpass\n',
        "## :rtype: int\nfunc value() -> float: return '-> int:'\n",
        "## :rtype: int\nfunc f(cb = func(x) -> int: return x) -> float: return 1.0\n",
        "## :rtype: int\nfunc f(cb = func(x) -> int: return x) -> float:\n\treturn 1.0\n",
        "## :rtype: void\nfunc f(cb = func() -> void: pass):\n\treturn 1\n",
        "## :type item: Node\nfunc f(options = {0: 0, item: Node}, item = null): pass\n",
        "## :type item: Node\nfunc f(options = {0: 0, item: Node}, item = null):\n\tpass\n",
        "## :type x: int\nfunc f(cb = func(x: int): pass, x = null): pass\n",
        "## :type x: int\nfunc f(cb = func(x: int): pass, x = null):\n\tpass\n",
        "## :type value: String\nfunc _echo(value := 1):\n\tpass\n",
        "## :type value: int\nfunc _echo(value: float):\n\tpass\n",
        "## :type ids: Array[int]\nfunc _echo(ids: Array):\n\tpass\n",
        "## :vartype panel: Panel\nclass_name Menu\n\nvar panel\n",
        "## :vartype panel: Panel\nclass_name Menu\n",
        "func _echo(value):\n\t## :type value: String\n\tpass\n",
    ],
    ids=[
        "untyped-param",
        "untyped-return",
        "untyped-void",
        "untyped-none-inline",
        "return-in-string",
        "return-in-comment",
        "param-in-string",
        "escaped-quote",
        "return-in-inline-body",
        "return-in-lambda-default-inline",
        "return-in-lambda-default",
        "void-in-lambda-default",
        "dict-default-inline",
        "dict-default",
        "lambda-param-inline",
        "lambda-param",
        "inferred",
        "contradiction",
        "element-type",
        "untyped-member",
        "no-member",
        "body-block",
    ],
)
def test_a_type_the_code_does_not_state_is_kept(style, source):
    """The tag may be the only record of the type, so a person decides."""
    assert ":" in migrate(style, source)
    assert "type" in style.migrate_doc_style(source)[0]
    assert style.find_style_errors(style.migrate_doc_style(source)[0])


@pytest.mark.parametrize(
    "source",
    [
        "## :rtype: None\nfunc value(): return 1\n",
        '## :rtype: int\nfunc value(label: String = "-> int:") -> float:\n\treturn 1.0\n',
        "## :rtype: int\nfunc value(\n\t# -> int:\n) -> float:\n\treturn 1.0\n",
    ],
)
def test_ambiguous_return_tags_are_kept_verbatim_and_reported(style, source):
    """Unstated or misleading types require a manual decision."""
    migrated, notes = style.migrate_doc_style(source)

    assert migrate(style, source) == source
    assert migrated == source
    assert len(notes) == 1


@pytest.mark.parametrize(
    "source",
    [
        "## :type value: String\nfunc _echo(value: String):\n\tpass\n",
        "## :type ids: Array\nfunc _echo(ids: Array[int]):\n\tpass\n",
        "## :rtype: int\nfunc _count(\n\ta: int = 0\n) -> int:\n\tpass\n",
        "## :rtype: void\nfunc _stop() -> void:\n\tpass\n",
        "## :rtype: int\nfunc count() -> int: return 1\n",
        "## :type b: int\nfunc _f(a = {1: [2, 3]}, b: int = 0):\n\tpass\n",
        "## :type b: int\nfunc _f(cb = func(x, y): pass, b: int = 0): pass\n",
        "## :type a: Array[int]\nfunc _f(a: Array[int] = [1, 2]):\n\tpass\n",
        "## :rtype: int\nfunc _f(a = max(1, 2)) -> int:\n\tpass\n",
        "## :vartype panel: Panel\nclass_name Menu\n\n@onready var panel: Panel = $P\n",
        "func _echo(value: String):\n\t## :type value: String\n\tpass\n",
    ],
    ids=[
        "param",
        "base-type",
        "wrapped-return",
        "void",
        "inline-return",
        "after-dict-default",
        "after-lambda-default",
        "typed-with-default",
        "return-after-default",
        "member",
        "body-block",
    ],
)
def test_a_type_the_code_states_is_removed(style, source):
    """Nothing is lost when the declaration already says it."""
    migrated = migrate(style, source)

    assert "## :" not in migrated
    assert style.find_style_errors(migrated) == []


def test_wrapped_inline_signature_uses_only_the_real_declarations(style):
    """A multiline default and a comment cannot supply missing types."""
    signature = (
        "func values(\n"
        '\tlabel = """example\n'
        '\t, fake: int) -> int: # still part of the string\n'
        '\t""", # , fake: int\n'
        "\titems: Array[int] = [1, 2]\n"
        ") -> Array[int]: return items\n"
    )
    kept = "## :type fake: int\n"
    source = f"{kept}## :type items: Array[int]\n## :rtype: Array[int]\n{signature}"

    migrated, notes = style.migrate_doc_style(source)

    assert migrated == migrate(style, source) == f"{kept}{signature}"
    assert len(notes) == 1
    assert ":type fake: int" in notes[0]


@pytest.mark.parametrize(
    "declaration, removes_tag",
    [
        ("func stop(): pass\n", False),
        ("func stop() -> int: return 1\n", False),
        ("func stop() -> void: pass\n", True),
    ],
    ids=["untyped", "nonvoid", "explicit-void"],
)
def test_inline_none_return_tag_requires_explicit_void(style, declaration, removes_tag):
    """A return annotation only replaces the tag when it declares void."""
    doc = "## Stops processing.\n"
    tag = "## :rtype: None (Nothing)\n"
    source = f"{doc}{tag}{declaration}"

    migrated, notes = style.migrate_doc_style(source)

    if removes_tag:
        assert migrated == f"{doc}{declaration}"
        assert notes == []
    else:
        assert migrated == source
        assert len(notes) == 1
        assert ":rtype: None (Nothing)" in notes[0]
    assert migrate(style, migrated) == migrated


def test_one_line_signature_is_cut_before_the_return_type_is_read(style):
    """The return type regex is end-anchored, so the body must be cut off first."""
    # The private helpers are what this test pins
    # pylint: disable=protected-access
    lines = ["func count() -> int: return 1\n"]
    signatures = {0: style._scan_signature(lines, 0, allow_inline=True)}

    assert style._declared_types(lines, signatures, 0, {}) == {"return": "int"}


_EXAMPLE = ("  if ready:", "      go()", "  stop()")


def code_block(indent, code):
    """A doc block holding one code example."""
    lines = (" Example:", " [codeblock]", *code, " [/codeblock]")
    return "".join(f"{indent}##{line}\n" for line in lines)


@pytest.mark.parametrize(
    "body",
    [
        ("  if ready:", "  go()", "      stop()"),
        ("  if ready:      go()", "  stop()"),
        ("  if ready:", "      go()", "", "  stop()"),
    ],
    ids=["indentation", "line-breaks", "blank-line"],
)
def test_a_body_code_example_that_differs_is_kept(style, body):
    """Spacing inside a code block is part of the code."""
    above = code_block("", _EXAMPLE)
    source = f"{above}func _a():\n{code_block(chr(9), body)}\tpass\n"

    migrated, notes = style.migrate_doc_style(source)

    assert migrated == source
    assert len(notes) == 1
    assert "\n" not in notes[0]


def test_a_repeated_body_code_example_is_still_dropped(style):
    """The indentation before ## does not make a copy look different."""
    above = code_block("", _EXAMPLE)
    source = f"{above}func _a():\n{code_block(chr(9), _EXAMPLE)}\tpass\n"

    assert migrate(style, source) == f"{above}func _a():\n\tpass\n"
