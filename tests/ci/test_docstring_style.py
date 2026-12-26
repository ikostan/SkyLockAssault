# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_docstring_style.py
"""Tests for the doc comment style rules and their migration (#1368)."""

# pytest fixtures are passed by name
# pylint: disable=redefined-outer-name

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PROJECT_ROOT / ".github/scripts"
SUBDIRS = ("core", "entities", "managers", "resources", "system", "ui")
PRODUCTION_SCRIPTS = sorted(
    path for sub in SUBDIRS for path in (PROJECT_ROOT / "scripts" / sub).rglob("*.gd")
)
RE_HASH_SPHINX = re.compile(r"^\s*#+\s*:(param|type|rtype|vartype|returns?)\b")


def load(name):
    """Load a script from .github/scripts as a module (.github is not a package)."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def style():
    """The module under test."""
    return load("docstring_style")


@pytest.fixture(scope="module")
def docs():
    """The docs generator."""
    return load("update_gdscript_docs")


@pytest.fixture(scope="module")
def validator():
    """The contract validator."""
    return load("validate_gdscript_docs")


def migrate(style, source):
    """Migrate source, assert a second run changes nothing, return the result."""
    migrated, notes = style.migrate_doc_style(source)
    assert style.migrate_doc_style(migrated)[0] == migrated
    return migrated, notes


# -----------------------------------------------------------------------------
# Tag conversion
# -----------------------------------------------------------------------------
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_line_map_tracks_inserted_wrapped_and_moved_docs(style, newline):
    """Generated and moved lines retain the input tag's position."""
    source = newline.join(
        [
            "extends Node",
            "func first(value: int) -> void:",
            "\t## Explains.",
            f"\t## :param value: {'word ' * 24}word",
            "\t## :type value: int",
            "\tpass",
            "func other() -> void:",
            "\t## Other.",
            "\tpass",
            "",
        ]
    )

    migrated, notes, lines = style.migrate_doc_style_with_line_numbers(source)

    assert migrated == newline.join(
        [
            "extends Node",
            "## Explains.",
            "##",
            f"## [param value]: {'word ' * 14}word",
            f"## {'word ' * 9}word",
            "func first(value: int) -> void:",
            "\tpass",
            "## Other.",
            "func other() -> void:",
            "\tpass",
            "",
        ]
    )
    assert lines == [1, 3, 4, 4, 4, 2, 6, 8, 7, 9]
    assert notes == []
    assert style.migrate_doc_style(source) == (migrated, notes)


@pytest.mark.parametrize("source", ["", "extends Node\n# same\n# same"])
def test_line_map_for_unchanged_source(style, source):
    """Empty input and repeated lines without a final newline keep their positions."""
    migrated, notes, lines = style.migrate_doc_style_with_line_numbers(source)

    assert migrated == source
    assert notes == []
    assert lines == list(range(1, len(source.splitlines()) + 1))


def test_line_map_after_dropping_repeated_body_doc(style):
    """Dropping a repeated body block does not shift later source locations."""
    source = (
        "## Same.\nfunc first() -> void:\n\t## Same.\n\tpass\n"
        "func second() -> void:\n\t## Later.\n\tpass\n"
    )

    migrated, notes, lines = style.migrate_doc_style_with_line_numbers(source)

    assert migrated == (
        "## Same.\nfunc first() -> void:\n\tpass\n"
        "## Later.\nfunc second() -> void:\n\tpass\n"
    )
    assert notes == []
    assert lines == [1, 2, 4, 6, 5, 7]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_moved_final_body_doc_gets_a_line_ending(style, newline):
    """A body doc with no final newline is not glued to the declaration."""
    source = f"func first() -> void:{newline}\t## Explains."

    migrated, notes, lines = style.migrate_doc_style_with_line_numbers(source)

    assert migrated == f"## Explains.{newline}func first() -> void:{newline}"
    assert notes == []
    assert lines == [2, 1]


def test_param_becomes_bbcode_after_a_blank_line(style):
    """`:param name:` becomes `[param name]:`, and `:type`/`:rtype` are removed."""
    source = (
        "## Plays a sound.\n"
        "## :param bus: Target bus.\n"
        "## :type bus: String\n"
        "## :rtype: void\n"
        "func _play(bus: String) -> void:\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == (
        "## Plays a sound.\n"
        "##\n"
        "## [param bus]: Target bus.\n"
        "func _play(bus: String) -> void:\n"
        "\tpass\n"
    )
    assert notes == []


def test_wrapped_param_is_not_split_from_the_next_one(style):
    """Only the first tag after prose gets a blank line before it."""
    source = (
        "## Plays.\n"
        f"## :param bus: {'word ' * 25}\n"
        "## :param name: Sound name.\n"
        "func _play(bus: String, name: String) -> void:\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == (
        "## Plays.\n"
        "##\n"
        f"## [param bus]: {'word ' * 15}word\n"
        f"## {'word ' * 8}word\n"
        "## [param name]: Sound name.\n"
        "func _play(bus: String, name: String) -> void:\n"
        "\tpass\n"
    )
    assert notes == []


def test_param_already_documented_differently_is_kept_and_reported(style):
    """A second description is not thrown away; the validator still rejects it."""
    source = (
        "## [param bus]: Kept text.\n"
        "## :param bus: Other text\n"
        "## on two lines.\n"
        "func _play(bus: String) -> void:\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source
    assert len(notes) == 1 and "Other text" in notes[0]
    assert style.find_style_errors(migrated)


def test_param_repeating_the_block_is_dropped(style):
    """The same description twice loses nothing."""
    source = (
        "## [param bus]: Target bus.\n"
        "## :param bus: Target bus.\n"
        "func _play(bus: String) -> void:\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated.startswith("## [param bus]: Target bus.\nfunc")
    assert not notes


@pytest.mark.parametrize(
    "tag",
    [
        ":type bus: String, never empty",
        ":rtype: int or null when the bus is unknown",
        ":returns: Nothing, but emits volume_changed.",
        ":param: The bus to play on.",
        ":rtype: void (emits volume_changed)",
    ],
)
def test_tag_text_that_would_be_lost_is_left_as_written(style, tag):
    """Fail closed: the line stays, is reported and still fails validation."""
    source = f"## Plays.\n## {tag}\nfunc _play(bus) -> void:\n\tpass\n"

    migrated, notes = migrate(style, source)

    assert migrated == source
    assert len(notes) == 1 and tag in notes[0]
    assert style.find_style_errors(migrated)


def test_param_mentioned_in_prose_keeps_its_description(style):
    """A `[param x]` inside a sentence does not document x."""
    source = (
        "## Plays [param bus] once.\n"
        "## :param bus: Target bus.\n"
        "func _play(bus: String) -> void:\n"
        "\tpass\n"
    )

    migrated, _ = migrate(style, source)

    assert "## [param bus]: Target bus.\n" in migrated


@pytest.mark.parametrize("tag", [":returns:", ":return:"])
def test_returns_keeps_wrapped_text(style, tag):
    """The continuation line is part of the description."""
    source = (
        f"## {tag} The nearest menu, or null if the stack\n"
        "##   is empty.\n"
        "## :rtype: Node\n"
        "func pop() -> Node:\n"
        "\treturn null\n"
    )

    migrated, _ = migrate(style, source)

    assert migrated.startswith(
        "## Returns the nearest menu, or null if the stack is empty.\nfunc"
    )


def test_void_function_gets_no_return_text(style):
    """A wrapped `-> void` signature is still recognised."""
    source = (
        "## Stops.\n"
        "## :returns: Nothing.\n"
        "## :rtype: None\n"
        "@warning_ignore('unused_parameter')\n"
        "func _stop(\n"
        "\tforce: bool = false\n"
        ") -> void:\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == (
        "## Stops.\n"
        "@warning_ignore('unused_parameter')\n"
        "func _stop(\n"
        "\tforce: bool = false\n"
        ") -> void:\n"
        "\tpass\n"
    )
    assert notes == []


def test_rtype_note_is_kept_as_return_text(style):
    """A note on `:rtype:` says more than the signature, so it is not lost."""
    source = (
        "## Validates.\n"
        "## :rtype: float (-1.0 on failure)\n"
        "func _check() -> float:\n"
        "\treturn -1.0\n"
    )

    migrated, _ = migrate(style, source)

    assert "## Returns -1.0 on failure.\n" in migrated


def test_long_lines_are_rewrapped(style):
    """Converted lines stay under the gdlint limit."""
    source = f"\t## :param bus: {'word ' * 40}\n\tfunc _a(bus) -> void:\n\t\tpass\n"

    migrated, notes = migrate(style, source)

    assert migrated == (
        f"\t## [param bus]: {'word ' * 14}word\n"
        f"\t## {'word ' * 17}word\n"
        f"\t## {'word ' * 6}word\n"
        "\tfunc _a(bus) -> void:\n"
        "\t\tpass\n"
    )
    assert all(len(line) <= style.DOC_WIDTH for line in migrated.splitlines())
    assert notes == []


@pytest.mark.parametrize(
    "tag, converted",
    [
        (":param x:", "## [param x]: Example:\n"),
        (":returns:", "## Returns Example:\n"),
    ],
)
def test_code_block_under_a_tag_is_not_squashed(style, tag, converted):
    """A code block keeps its lines, indentation and blank lines."""
    block = (
        "## [codeblock]\n"
        "## if a:\n"
        "##     b()\n"
        "##\n"
        "##\n"
        "##     c()\n"
        "## [/codeblock]\n"
    )
    code = "func _f(x: int) -> int:\n\treturn x\n"
    source = f"## Runs.\n## {tag} Example:\n{block}{code}"

    migrated, notes = migrate(style, source)

    assert migrated == f"## Runs.\n##\n{converted}{block}{code}"
    assert notes == []


@pytest.mark.parametrize(
    "start",
    [
        "## :param x: [codeblock]\n",
        "## :param x: Example, used\n## like this: [codeblock]\n",
    ],
)
def test_code_block_inside_a_description_is_left_as_written(style, start):
    """A block that opens mid-line cannot be rewrapped, so it is reported."""
    source = (
        f"{start}## if a:\n##     b()\n## [/codeblock]\n"
        "func _f(x: int) -> void:\n\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source
    assert len(notes) == 1
    assert "code block" in notes[0]
    assert style.find_style_errors(migrated)


def test_sphinx_tags_inside_code_block_are_not_rewritten(style):
    """Code-block text stays verbatim, but the validator still reports tags."""
    source = (
        "## Example:\n"
        "## [codeblock]\n"
        "## :returns: foo\n"
        "## :rtype: int\n"
        "##\n"
        "## [/codeblock]\n"
        "## :returns: A value.\n"
        "func value() -> int: return 1\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source.replace(
        "## :returns: A value.", "##\n## Returns a value."
    )
    assert notes == []
    assert [number for number, _ in style.find_style_errors(migrated)] == [3, 4]


def test_code_block_in_wrapped_description_stops_tag_conversion(style):
    """A wrapped opener protects its example until the closing marker."""
    example = (
        "## :param x: An example\n"
        "## written like this: [codeblock]\n"
        "## :rtype: int\n"
        "##     print(x)  \n"
        "## [/codeblock]\n"
    )
    signature = "func value(x: int) -> int: return x\n"
    source = f"{example}## :rtype: int\n{signature}"

    migrated, notes = migrate(style, source)

    assert migrated == f"{example}{signature}"
    assert len(notes) == 1
    assert "code block" in notes[0]
    assert [number for number, _ in style.find_style_errors(migrated)] == [1, 3]


def test_unclosed_code_block_keeps_trailing_blank_example_lines(style):
    """Without a closing marker, trailing blank lines still belong to the example."""
    source = (
        "## [codeblock]\r\n"
        "## :rtype: int\r\n"
        "##  \r\n"
        "##\r\n"
        "func value() -> int: return 1\r\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source
    assert notes == []


def test_inline_function_does_not_move_following_doc_block(style):
    """Recognizing an inline signature does not make the next line its body."""
    source = (
        "## :rtype: int\n"
        "func count() -> int: return 1\n"
        "## Next member.\n"
        "var next_value: int\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source.removeprefix("## :rtype: int\n")
    assert notes == []


@pytest.mark.parametrize(
    "field",
    [
        "parameter x",
        "arg x",
        "argument x",
        "key k",
        "keyword k",
        "kwarg k",
        "kwtype k",
        "except E",
        "exception E",
        "yield",
        "yields",
        "ytype",
        "meta private",
    ],
)
def test_sphinx_field_alias_is_reported_and_left_as_written(style, field):
    """A field with no converter still fails the check and keeps its text."""
    source = f"## Runs.\n## :{field}: Text.\nfunc _f(x: int) -> void:\n\tpass\n"

    migrated, _ = migrate(style, source)

    assert migrated == source
    assert [line for line, _ in style.find_style_errors(source)] == [2]


def test_crlf_line_endings_are_kept(style):
    """Migration never mixes line endings."""
    source = "func _a(x) -> void:\r\n\t## :param x: Value.\r\n\tpass\r\n"

    migrated, _ = migrate(style, source)

    assert migrated == "## [param x]: Value.\r\nfunc _a(x) -> void:\r\n\tpass\r\n"


def test_vartype_lines_are_removed_from_a_header(style):
    """The editor already shows member types, so bare types are dropped."""
    source = (
        "## Main menu.\n##\n## :vartype panel: Panel\n## :vartype ids: Array[int]\n"
        "class_name Menu\n\nvar panel: Panel\nvar ids: Array[int]\n"
    )

    assert style.find_style_errors(source)
    assert migrate(style, source) == (
        "## Main menu.\nclass_name Menu\n\nvar panel: Panel\nvar ids: Array[int]\n",
        [],
    )


@pytest.mark.parametrize(
    "tag",
    [
        ":vartype panel: Panel, hidden until ready",
        ":ivar panel: The root panel.",
        ":raises ValueError: Never in GDScript.",
    ],
)
def test_field_tags_with_text_are_reported_and_left(style, tag):
    """Nothing is lost: the validator rejects the line until someone rewrites it."""
    source = f"## Main menu.\n## {tag}\nclass_name Menu\n"

    assert style.migrate_doc_style(source)[0] == source
    assert [number for number, _ in style.find_style_errors(source)] == [2]


# -----------------------------------------------------------------------------
# Body docstrings
# -----------------------------------------------------------------------------
def test_body_block_moves_above_a_one_line_signature(style):
    """The block takes the declaration's indentation."""
    source = (
        "class Inner:\n"
        "\tstatic func _a() -> void:  # note\n"
        "\t\t## Does a thing.\n"
        "\t\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == (
        "class Inner:\n"
        "\t## Does a thing.\n"
        "\tstatic func _a() -> void:  # note\n"
        "\t\tpass\n"
    )
    assert notes == []


def test_body_block_moves_above_a_wrapped_signature_and_annotations(style):
    """Brackets, strings and annotations don't confuse the search."""
    source = (
        "# Plain comment.\n"
        "@warning_ignore('unused_parameter')\n"
        "func _a(\n"
        '\ttext: String = "):",\n'
        "\tvalues: Array = []\n"
        ") -> void:\n"
        "\t## Does a thing.\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    # Same place the docs generator inserts: above the comment on the annotation
    assert migrated == (
        "## Does a thing.\n"
        "# Plain comment.\n"
        "@warning_ignore('unused_parameter')\n"
        "func _a(\n"
        '\ttext: String = "):",\n'
        "\tvalues: Array = []\n"
        ") -> void:\n"
        "\tpass\n"
    )
    assert notes == []


def test_duplicate_body_block_is_removed(style):
    """A body copy with nothing new is dropped without a note."""
    source = (
        "## Starts the game.\n"
        "func _start() -> void:\n"
        "\t## Starts the game.\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == "## Starts the game.\nfunc _start() -> void:\n\tpass\n"
    assert not notes


def test_body_block_with_an_extra_sentence_is_left_in_place(style):
    """Extra body text is never deleted; someone has to merge it."""
    source = (
        "## Starts the game.\n"
        "func _start() -> void:\n"
        "\t## Starts the game.\n"
        "\t## Also saves.\n"
        "\tpass\n"
    )

    migrated, notes = migrate(style, source)

    assert migrated == source
    assert len(notes) == 1 and "_start" in notes[0] and "Also saves." in notes[0]
    assert style.find_style_errors(migrated)


@pytest.mark.parametrize(
    "source",
    [
        "func _a() -> void:\n\t# Plain comment.\n\tpass\n",
        "func _a() -> void:\n\tpass\n\t## Later comment.\n\tpass\n",
        "func _a(): pass\n## Documents b.\nfunc _b() -> void:\n\tpass\n",
        'var js: String = """\nfunc f() {}:\n## text\n"""\n',
    ],
)
def test_other_comments_are_left_alone(style, source):
    """Only `##` lines directly after a signature count."""
    assert style.migrate_doc_style(source) == (source, [])
    assert style.find_style_errors(source) == []


# -----------------------------------------------------------------------------
# String literals
# -----------------------------------------------------------------------------
STRING_SOURCES = [
    'var js: String = """\n## :rtype: void\n"""\n',
    "var js: String = '''\n## :param x: y\n'''\n",
    'var text: String = "first\n## :rtype: void\n"\n',
    'var js: String = """\nfunc f():\n\t## Looks like a body docstring.\n"""\n',
    'func _a() -> String:\n\treturn """\n\t## :type x: int\n\t"""\n',
    'var js: String = """\n\\""" still open\n## :rtype: void\n"""\n',
    'var js: String = """\n## @param x: y\n"""\n',
]


@pytest.mark.parametrize("source", STRING_SOURCES)
def test_string_content_is_never_read_as_a_comment(style, docs, source):
    """A `##` line inside a literal is data: not reported, moved or rewritten."""
    assert style.migrate_doc_style(source) == (source, [])
    assert style.find_style_errors(source) == []
    assert docs.migrate_legacy_doxygen(source) == (source, [])


@pytest.mark.parametrize(
    "prefix",
    ['# Opens """ in a comment\n', 'var a: String = "#"\n', 'var b := """x"""\n'],
)
def test_quotes_that_open_no_string_hide_nothing(style, prefix):
    """A real Sphinx comment after them is still reported."""
    source = f"{prefix}## :rtype: void\nfunc _a() -> void:\n\tpass\n"

    assert [number for number, _ in style.find_style_errors(source)] == [2]


def test_bot_guards_reject_a_changed_string_line(docs):
    """Dropping a `##` line from a literal is a source change, not a doc change."""
    original = 'var js: String = """\n## :rtype: void\n"""\n'
    proposed = 'var js: String = """\n"""\n'

    assert not docs.verify_modification_allowlist(original, proposed)
    assert docs.compute_non_doc_bytes_sha256(
        original
    ) != docs.compute_non_doc_bytes_sha256(proposed)


def test_validator_ignores_tags_inside_a_string(validator, tmp_path):
    """The banned-tag checks skip literals."""
    script = tmp_path / "literal.gd"
    script.write_text(
        'var _js: String = """\n## @param x: y\n## :rtype: void\n"""\n',
        encoding="utf-8",
    )

    assert validator.validate_file(script) == []


# -----------------------------------------------------------------------------
# Validator and generator
# -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "source, expected",
    [
        ("## :param x: V.\nfunc _a(x) -> void:\n\tpass\n", "Sphinx tag"),
        ("## :type x: int\nvar _x: int\n", "Sphinx tag"),
        ("## :rtype: void\nfunc _a() -> void:\n\tpass\n", "Sphinx tag"),
        ("## :returns: V.\nfunc _a() -> int:\n\treturn 1\n", "Sphinx tag"),
        ("func _a() -> void:\n\t## Body doc.\n\tpass\n", "inside the body"),
    ],
)
def test_validator_rejects_both_patterns(validator, tmp_path, source, expected):
    """Private members are checked too."""
    script = tmp_path / "sample.gd"
    script.write_text(source, encoding="utf-8")

    errors = validator.validate_file(script)

    assert len(errors) == 1 and expected in errors[0]


@pytest.mark.parametrize(
    "block, signature",
    [
        (
            "## Pops.\n##\n## :returns: The menu.\n## :rtype: Node\n",
            "pop_hidden_menu() -> Node",
        ),
        ("## Checks.\n## :rtype: bool\n", "has_unbound_critical_actions() -> bool"),
        ("## Pushes.\n## :rtype: void\n", "sync_all_to_dom() -> void"),
        ("## Updates.\n## :rtype: void\n", "update_all_remap_buttons() -> void"),
    ],
)
def test_public_functions_with_sphinx_tags(docs, style, block, signature):
    """NON_COMPLIANT before conversion, COMPLIANT after (the four from #1368)."""
    source = f"{block}func {signature}:\n\tpass\n"

    def status(text):
        """Return the classified documentation status of the declaration."""
        (decl,), ok = docs.parse_declarations_from_ast(text)
        assert ok
        docs.classify_member(decl)
        return decl.status

    assert status(source) == docs.DocStatus.NON_COMPLIANT
    assert status(migrate(style, source)[0]) == docs.DocStatus.COMPLIANT


def test_generator_output_has_no_banned_style(docs, validator, tmp_path):
    """A file the docs bot touches passes the validator, private members included."""
    script = tmp_path / "sample.gd"
    script.write_text(
        "func go() -> void:\n\tpass\n\n\n"
        "func _stop() -> void:\n\t## Stops.\n\t## :rtype: void\n\tpass\n",
        encoding="utf-8",
    )
    member = {
        "name": "go",
        "summary": "Goes.",
        "description": None,
        "parameters": [],
        "returns": None,
    }
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(
        text=json.dumps({"members": [member]})
    )

    change = docs.prepare_file_change(client, script, check_mode=False)

    script.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(script) == []
    assert "## Stops.\nfunc _stop()" in change.proposed_source


@pytest.mark.parametrize(
    "source",
    [
        "## Goes now.\n## :param speed: Authored text.\n"
        "func go(speed: int) -> void:\n\tpass\n",
        "func go(speed: int) -> void:\n\t## Goes now.\n\t##\n"
        "\t## :param speed: Authored text.\n\tpass\n",
    ],
    ids=["sphinx-above", "body-only"],
)
def test_authored_public_docs_are_converted_without_gemini(docs, tmp_path, source):
    """The author's text is classified after migration, so nothing is regenerated."""
    script = tmp_path / "sample.gd"
    script.write_text(source, encoding="utf-8")
    client = MagicMock()

    change = docs.prepare_file_change(client, script, check_mode=False)

    client.models.generate_content.assert_not_called()
    assert "## [param speed]: Authored text.\nfunc go" in change.proposed_source
    assert "## Goes now.\n" in change.proposed_source


def test_file_needing_a_manual_merge_is_skipped_before_gemini(docs, tmp_path, capsys):
    """Gemini must not regenerate over text the migration would not drop."""
    script = tmp_path / "sample.gd"
    script.write_text(
        "## Goes.\n## :returns: Text worth keeping.\n"
        "func go() -> void:\n\tpass\n\n\nfunc stop() -> void:\n\tpass\n",
        encoding="utf-8",
    )
    client = MagicMock()

    assert docs.prepare_file_change(client, script, check_mode=False) is None
    client.models.generate_content.assert_not_called()
    assert "Text worth keeping." in capsys.readouterr().out


@pytest.fixture
def style_only_tree(docs, tmp_path, monkeypatch):
    """A repository whose one script needs migration and nothing from Gemini."""
    script = tmp_path / "scripts" / "core" / "sample.gd"
    script.parent.mkdir(parents=True)
    script.write_text(
        "## Goes.\n## :rtype: void\nfunc go() -> void:\n\tpass\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    client = MagicMock()
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: client)
    return script, client


def test_write_migrates_a_file_with_no_slots(docs, style_only_tree, monkeypatch):
    """--write still queues it."""
    script, client = style_only_tree
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    docs.main()

    client.models.generate_content.assert_not_called()
    assert script.read_text(encoding="utf-8") == (
        "## Goes.\nfunc go() -> void:\n\tpass\n"
    )


def test_check_fails_on_a_file_with_only_style_violations(
    docs, style_only_tree, monkeypatch, capsys
):
    """--check must not pass what the validator rejects."""
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--check"])

    with pytest.raises(SystemExit) as error:
        docs.main()

    assert error.value.code == 1
    assert "1 file(s) with doc style violations" in capsys.readouterr().out
    assert ":rtype:" in style_only_tree[0].read_text(encoding="utf-8")


# -----------------------------------------------------------------------------
# Production guard
# -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "script",
    PRODUCTION_SCRIPTS,
    ids=[p.relative_to(PROJECT_ROOT).as_posix() for p in PRODUCTION_SCRIPTS],
)
def test_production_script_has_no_banned_style(style, script):
    """No Sphinx tags (`#` or `##`) and no body docstrings come back."""
    source = script.read_text(encoding="utf-8")

    assert style.find_style_errors(source) == []
    masked_lines = style.mask_strings(source.splitlines(keepends=True))
    assert [line for line in masked_lines if RE_HASH_SPHINX.match(line)] == []


def test_sphinx_tag_inside_string_is_not_production_doc_style(style):
    """A Sphinx-shaped line in a multiline string is not a doc comment."""
    source = 'var example = """\n## :param value: literal text\n"""\n'
    masked_lines = style.mask_strings(source.splitlines(keepends=True))

    assert [line for line in masked_lines if RE_HASH_SPHINX.match(line)] == []
