# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_legacy.py
"""Docs generator tests: legacy Doxygen migration and the production scripts."""

import pytest

from tests.ci.docs_bot_helpers import (
    PRODUCTION_SCRIPTS,
    PROJECT_ROOT,
    fake_client,
    gemini_reply,
    good_member,
)


@pytest.mark.parametrize(
    "line, expected",
    [
        (
            "## @param event: The input event.\n",
            ["## [param event]: The input event.\n"],
        ),
        (
            "## @param event The input event.\n",
            ["## [param event]: The input event.\n"],
        ),
        (
            "\t## @param event: The input event.\n",
            ["\t## [param event]: The input event.\n"],
        ),
        ("## @return: void\n", []),
        ("## @return void.\n", []),
        ("## @return\n", []),
        ("## @return: The current speed.\n", ["## Returns The current speed.\n"]),
        (
            "## @return: Returns the current speed.\n",
            ["## Returns the current speed.\n"],
        ),
        ("## @brief Moves the plane.\n", ["## Moves the plane.\n"]),
        ("## @brief\n", []),
        (
            "## @param event: The input event.\r\n",
            ["## [param event]: The input event.\r\n"],
        ),
        (
            "  ##\t@param\t_control2 \t: \tThe café control.\t\n",
            ["  ## [param _control2]: The café control.\n"],
        ),
        ("## @param _: Ignored value.", ["## [param _]: Ignored value."]),
        ("## @return: VOID. \t\r\n", []),
        ("## @return:\t\n", []),
        ("## @return: Returns: return: void.\n", []),
        (
            "## @return: RETURN: Returns: the result.\n",
            ["## Returns the result.\n"],
        ),
        (
            "## @return: void when no control exists.\n",
            ["## Returns void when no control exists.\n"],
        ),
        ("  ## @brief: Résumé.\r\n", ["  ## Résumé.\r\n"]),
        ("## @brief: \t\r\n", []),
    ],
)
def test_migrate_rewrites_legacy_line(docs, line, expected):
    """Each legacy tag shape becomes Native BBCode (or is dropped) with its EOL kept."""
    migrated, unmigrated = docs.migrate_legacy_doxygen(line)
    assert unmigrated == []
    assert migrated == "".join(expected)
    assert not docs.RE_DOXYGEN_TAG.search(migrated)


@pytest.mark.parametrize(
    "line",
    [
        "## Mirrors @param handling in the parser.\n",
        "## @param event:\n",
        "## @param event: See @return of fire().\n",
        "## @param\n",
        "## @param 9event: The event.\n",
        "## @param event: \t\n",
        "## @return: See @param event.\n",
        "## @brief: See @return below.\n",
        "## @brief: See @brief below.\n",
        "## Describes @return values.\n",
        "## Describes @brief summaries.\n",
    ],
)
def test_migrate_reports_lines_it_cannot_rewrite(docs, line):
    """Mid-sentence tags and empty @param descriptions are left alone and reported."""
    migrated, unmigrated = docs.migrate_legacy_doxygen(line)
    assert migrated == line
    assert unmigrated == [(1, line.strip())]


def test_migrate_ignores_code_and_plain_comments(docs):
    """Only `##` doc lines are touched; code and `#` comments keep their @ text."""
    source = (
        "# @param kept in a plain comment\n"
        'var tag := "@return"\n'
        "## @return: void\n"
        "func _ready() -> void:\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert migrated == source.replace("## @return: void\n", "")
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)


def test_migrate_wraps_long_param_lines_under_gdlint_limit(docs):
    """`[param x]:` is longer than `@param x:`, so long lines are re-wrapped."""
    desc = " ".join(["word"] * 30)
    migrated, unmigrated = docs.migrate_legacy_doxygen(f"\t## @param value: {desc}\n")
    assert unmigrated == []
    lines = migrated.splitlines()
    assert len(lines) > 1
    assert lines[0].startswith("\t## [param value]: ")
    assert all(line.startswith("\t## ") for line in lines)
    assert all(len(line) <= docs.LEGACY_DOC_MAX_WIDTH for line in lines)
    assert unwrap_param(lines, "value") == desc


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n\t\n",
        "##\r\n## Already native [param value]: [b]café[/b].\r\n",
        "## @parameter value, @returns and @briefly are different words.\n",
        "## Contact user@param or refer to key@return and key@brief.\n",
        'var tag := "@brief" # @param stays inline\r\n',
        "# @return: void\n### @brief stays an ordinary comment\n",
        "var value := 1 ## @param stays inline\n",
        "##@param value: No whitespace after the comment marker.\n",
        "## " + "Unchanged native documentation. " * 5,
    ],
    ids=[
        "empty",
        "whitespace",
        "native-bbcode",
        "tag-suffixes",
        "embedded-at",
        "code",
        "plain-comments",
        "inline-comment",
        "non-doc-marker",
        "long-native",
    ],
)
def test_migrate_preserves_source_without_legacy_doc_tags(docs, source):
    """Unrelated text and already native docs must remain byte-for-byte identical."""
    assert docs.migrate_legacy_doxygen(source) == (source, [])


@pytest.mark.parametrize(
    "legacy_lead, native_lead",
    [
        ("@param value: ", "[param value]: "),
        ("@return: ", "Returns "),
        ("@brief: ", ""),
    ],
    ids=["param", "return", "brief"],
)
@pytest.mark.parametrize("extra_columns", [0, 1], ids=["at-margin", "past-margin"])
@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_migrate_wraps_at_margin_without_losing_description(
    docs, legacy_lead, native_lead, extra_columns, eol
):
    """All tag types wrap at 95 columns, preserving prose, indentation and EOLs."""
    prefix = "  ## "
    description_width = 95 - len(prefix + native_lead) + extra_columns
    description = "x " * ((description_width - 1) // 2)
    description += "x" * (description_width - len(description))

    migrated, unmigrated = docs.migrate_legacy_doxygen(
        f"{prefix}{legacy_lead}{description}{eol}"
    )

    assert unmigrated == []
    lines = migrated.splitlines(keepends=True)
    assert len(lines) == 1 + extra_columns
    assert all(line.startswith(prefix) and line.endswith(eol) for line in lines)
    assert all(len(line.removesuffix(eol)) <= 95 for line in lines)
    payload = " ".join(line.removesuffix(eol).removeprefix(prefix) for line in lines)
    assert payload == native_lead + description
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])


def test_migrate_reports_original_line_numbers_after_removal_and_wrapping(docs):
    """Diagnostics refer to input lines even when earlier migrations change length."""
    long_description = "word " * 30
    source = (
        "## @return: void\n"
        f"## @brief {long_description}\n"
        "  ## @param event: \t\n"
        "func _ready() -> void:\n"
        "\tpass\n"
        "\t## See @return below."
    )

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert unmigrated == [(3, "## @param event:"), (6, "## See @return below.")]
    assert migrated.startswith("## word ")
    assert "@brief" not in migrated
    assert migrated.endswith("\t## See @return below.")
    assert "  ## @param event: \t\n" in migrated


def test_migrate_preserves_mixed_eols_and_non_doc_bytes(docs):
    """Removing and wrapping docs preserves code, Unicode and a missing final EOL."""
    description = "word " * 30
    code = 'extends Node\r\n# @param café stays\nvar label := "café @return"'
    source = (
        "## @brief: Résumé.\r\n"
        "extends Node\r\n"
        "## @return: void\n"
        "# @param café stays\n"
        f"## @param value: {description}\r\n"
        'var label := "café @return"'
    )

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert unmigrated == []
    assert migrated.startswith("## Résumé.\r\nextends Node\r\n")
    assert "## @return: void" not in migrated
    assert (
        "".join(
            line
            for line in migrated.splitlines(keepends=True)
            if not line.lstrip(" \t").startswith("##")
        )
        == code
    )
    wrapped = [line for line in migrated.splitlines(keepends=True) if "word" in line]
    assert len(wrapped) > 1
    assert all(line.endswith("\r\n") for line in wrapped)
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])


def unwrap_param(lines, name):
    """Rejoin a wrapped `[param name]:` description into one string."""
    first, *rest = (line.strip() for line in lines)
    prefix = f"## [param {name}]: "
    assert first.startswith(prefix), first
    return " ".join([first[len(prefix) :]] + [line[len("## ") :] for line in rest])


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_migrate_wraps_final_line_without_eol(docs, newline):
    """Sourcery: a long last line with no EOL must still wrap into separate lines.

    Wrapped lines are separated by the file's own newline style, and the last
    one keeps the missing EOL, so the file ending does not change.
    """
    desc = " ".join(["word"] * 30)
    source = f"extends Node{newline}{newline}## @param value: {desc}"
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert not migrated.endswith(("\n", "\r"))
    doc_lines = migrated.split(newline)[2:]
    assert len(doc_lines) > 1
    assert all(len(line) <= docs.LEGACY_DOC_MAX_WIDTH for line in doc_lines)
    assert all("\n" not in line and "\r" not in line for line in doc_lines)
    assert unwrap_param(doc_lines, "value") == desc


def test_migrate_drops_legacy_param_already_documented_natively(docs):
    """Sourcery: a block with `[param x]` and `@param x` keeps one `[param x]` only."""
    source = (
        "## Moves.\n"
        "## [param x]: The native description.\n"
        "## @param x: The legacy description.\n"
        "## @param y: The second value.\n"
        "## @param y: A repeated legacy entry.\n"
        "func _move(x: int, y: int) -> void:\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert migrated == (
        "## Moves.\n"
        "## [param x]: The native description.\n"
        "## [param y]: The second value.\n"
        "func _move(x: int, y: int) -> void:\n"
        "\tpass\n"
    )


@pytest.mark.parametrize(
    "declaration, kept",
    [
        ("func _speed() -> void:", False),
        ("static func _speed() -> void:", False),
        ("func _speed() -> float:", True),
        ("func _speed():", True),
    ],
    ids=["void", "static-void", "float", "untyped"],
)
def test_migrate_return_text_follows_declared_return_type(docs, declaration, kept):
    """Sourcery: `@return: text` on a `-> void` function is dropped, not migrated
    into a `Returns` line the validator rejects for void functions.
    """
    source = (
        "## Reads the speed.\n"
        "## @return: The current speed.\n"
        '@warning_ignore("unused_parameter")\n'
        f"{declaration}\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert ("## Returns The current speed.\n" in migrated) is kept
    assert not docs.RE_DOXYGEN_TAG.search(migrated)


@pytest.mark.parametrize(
    "signature, kept",
    [
        ("func _move(\n\tx: int,\n\ty: int\n) -> void:\n", False),
        ("static func _move(\n\tx: int, y: int\n) -> void:\n", False),
        ("func _move(\n\tx: int,\n\ty: int\n) -> float:\n", True),
        ("func _move(\n\tx: int,\n\ty: int\n):\n", True),
        ("var speed: float = 0.0\n", True),
    ],
    ids=[
        "wrapped-void",
        "wrapped-static-void",
        "wrapped-float",
        "wrapped-untyped",
        "var",
    ],
)
def test_migrate_return_text_follows_wrapped_signature(docs, signature, kept):
    """CodeRabbit: a signature whose `-> void:` is on a later line is still void.

    Only a `func` declaration can be void; a `var` after the block keeps its text.
    """
    source = (
        "## Moves the plane.\n"
        "## @return: The new position.\n"
        '@warning_ignore("unused_parameter")\n'
        f"{signature}"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert ("## Returns The new position.\n" in migrated) is kept
    assert not docs.RE_DOXYGEN_TAG.search(migrated)
    assert migrated.endswith(f"{signature}\tpass\n")


def test_migrate_return_text_kept_when_block_ends_file(docs):
    """A doc block with no declaration after it keeps its migrated Returns line."""
    migrated, unmigrated = docs.migrate_legacy_doxygen("## @return: The value.\n")
    assert unmigrated == []
    assert migrated == "## Returns The value.\n"


@pytest.mark.parametrize(
    "legacy_line",
    [
        "## @return: The value.\n",
        "## @brief Moves the plane.\n",
        "## Mirrors @param handling.\n",
    ],
    ids=["return", "brief", "mid-sentence"],
)
def test_public_member_with_legacy_tag_is_non_compliant(docs, legacy_line):
    """Sourcery: public docs with legacy tags are regenerated, never migrated.

    The tokenizer accepts these lines, so before the fix such members counted
    as COMPLIANT and the migration rewrote them into validator failures.
    """
    source = f"extends Node\n\n\n## Moves.\n{legacy_line}func stop() -> void:\n\tpass\n"
    decls, ok = docs.parse_declarations_from_ast(source)
    assert ok
    (decl,) = decls
    docs.classify_member(decl)
    assert decl.status == docs.DocStatus.NON_COMPLIANT


LEGACY_FIXTURE_GD = (
    "extends Node\n"
    "\n"
    "\n"
    "## Called when the node enters the scene tree.\n"
    "## @return: void\n"
    "func _ready() -> void:\n"
    "\tpass\n"
    "\n"
    "\n"
    "## Captures input events.\n"
    "## @param event: The input event detected by the engine.\n"
    "## @return: void\n"
    "func _input(event: InputEvent) -> void:\n"
    "\tpass\n"
    "\n"
    "\n"
    "## Moves focus.\n"
    "## @param candidate: Control to focus.\n"
    "## @return: void\n"
    "func ensure_initial_focus(candidate: Control, allowed_controls: Array, context: String) -> void:\n"
    "\tpass\n"
)


def test_generator_output_passes_validator_with_private_legacy_tags(
    docs, validator, tmp_path, sleeps
):
    """Regression for run 40159019327: the generator regenerated the public member,
    left private `_ready`/`_input` Doxygen tags in place, and the contract validator
    (which scans every `##` line of a modified file) failed the job.
    """
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert not docs.RE_DOXYGEN_TAG.search(change.proposed_source)
    assert "## [param event]: The input event detected by the engine.\n" in (
        change.proposed_source
    )
    assert docs.compute_non_doc_bytes_sha256(
        LEGACY_FIXTURE_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)

    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


def test_generator_skips_file_with_unmigratable_legacy_tag(
    docs, tmp_path, sleeps, capsys
):
    """A tag the migration cannot rewrite skips that file (with a ::warning) before
    any Gemini call, instead of producing a change the validator would reject later.
    """
    source = LEGACY_FIXTURE_GD.replace(
        "## Captures input events.\n", "## Captures input events, see @param below.\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is None
    client.models.generate_content.assert_not_called()
    out = capsys.readouterr().out
    # Sourcery: the warning points at the line in the unchanged file on disk
    assert f"::warning file={gd_file},line=10::" in out
    assert "[SKIPPED: LEGACY DOXYGEN] player.gd" in out
    assert gd_file.read_text(encoding="utf-8") == source


def test_unmigratable_tag_in_regenerated_member_does_not_skip(
    docs, validator, tmp_path, sleeps
):
    """A tag the migration cannot rewrite is fine inside a member Gemini regenerates."""
    source = LEGACY_FIXTURE_GD.replace(
        "## Moves focus.\n", "## Moves focus, see @param below.\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert not docs.RE_DOXYGEN_TAG.search(change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


PUBLIC_LEGACY_FIXTURE_GD = LEGACY_FIXTURE_GD + (
    "\n"
    "\n"
    "## Stops the rotors.\n"
    "## @return: Nothing useful.\n"
    "func stop() -> void:\n"
    "\tpass\n"
)


def test_public_member_with_legacy_return_is_regenerated(
    docs, validator, tmp_path, sleeps
):
    """Sourcery: a public void function with `@return: text` is regenerated by
    Gemini, so no `Returns` line reaches the validator.
    """
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(PUBLIC_LEGACY_FIXTURE_GD, encoding="utf-8")
    stop = good_member(name="stop", summary="Stops both rotors.", parameters=[])
    client = fake_client(gemini_reply(good_member()), gemini_reply(stop))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert change.slots_count == 2
    assert "## Stops both rotors.\nfunc stop() -> void:\n" in change.proposed_source
    assert "Returns" not in change.proposed_source
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


def test_generator_fails_closed_when_migration_breaks_compliant_member(
    docs, tmp_path, sleeps, monkeypatch, capsys
):
    """Members that were COMPLIANT are re-verified after the whole-file migration."""
    source = (
        LEGACY_FIXTURE_GD + "\n\n## Stops the rotors.\nfunc stop() -> void:\n\tpass\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    real_migrate = docs.migrate_legacy_doxygen

    def corrupting_migrate(text):
        """Real migration, then an unclosed [b] in the compliant member's docs."""
        migrated, unmigrated = real_migrate(text)
        return migrated.replace("## Stops the rotors.\n", "## [b]Stops.\n"), unmigrated

    monkeypatch.setattr(docs, "migrate_legacy_doxygen", corrupting_migrate)
    client = fake_client(gemini_reply(good_member()))

    with pytest.raises(SystemExit) as exc:
        docs.prepare_file_change(client, gd_file, check_mode=False)

    assert exc.value.code == 1
    assert "Compliant declaration stop became" in capsys.readouterr().out
    assert gd_file.read_text(encoding="utf-8") == source


def test_generator_fails_closed_when_tags_survive_migration(
    docs, tmp_path, sleeps, monkeypatch, capsys
):
    """Tags left after injection (pre-check bypassed) fail closed, never ship."""
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    real_migrate = docs.migrate_legacy_doxygen
    calls = []

    def leaky_migrate(text):
        """Pass the pre-check, then report a leftover tag after injection."""
        calls.append(text)
        migrated, _ = real_migrate(text)
        return migrated, ([] if len(calls) == 1 else [(5, "## @return: void")])

    monkeypatch.setattr(docs, "migrate_legacy_doxygen", leaky_migrate)
    client = fake_client(gemini_reply(good_member()))

    with pytest.raises(SystemExit) as exc:
        docs.prepare_file_change(client, gd_file, check_mode=False)

    assert exc.value.code == 1
    assert len(calls) == 2
    assert "Legacy Doxygen left after migration" in capsys.readouterr().out


def test_generator_check_mode_leaves_legacy_docs_untouched(docs, tmp_path):
    """Checking actionable members neither migrates private docs nor calls Gemini."""
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    client = fake_client()

    change = docs.prepare_file_change(client, gd_file, check_mode=True)

    assert change is not None
    assert change.slots_count == 1
    assert change.original_source == change.proposed_source == LEGACY_FIXTURE_GD
    client.models.generate_content.assert_not_called()
    assert gd_file.read_text(encoding="utf-8") == LEGACY_FIXTURE_GD


def test_generator_does_not_migrate_files_without_actionable_members(docs, tmp_path):
    """Legacy private docs alone must not cause an otherwise untouched file to change."""
    source = LEGACY_FIXTURE_GD.split("## Moves focus.\n")[0]
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client()

    assert docs.prepare_file_change(client, gd_file, check_mode=False) is None

    client.models.generate_content.assert_not_called()
    assert gd_file.read_text(encoding="utf-8") == source


def test_generator_reports_every_unsafe_legacy_line(docs, tmp_path, sleeps, capsys):
    """A skipped file reports all unsafe lines with their path and input line number."""
    source = LEGACY_FIXTURE_GD.replace(
        "## Called when the node enters the scene tree.", "## See @brief below."
    ).replace("## Captures input events.", "## See @param below.")
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    assert docs.prepare_file_change(client, gd_file, check_mode=False) is None

    warnings = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::warning ")
    ]
    assert warnings == [
        f"::warning file={gd_file},line={line_number}::Legacy Doxygen tag cannot be "
        f"migrated automatically: {line}"
        for line_number, line in enumerate(source.splitlines(), start=1)
        if line in ("## See @brief below.", "## See @param below.")
    ]
    assert len(warnings) == 2
    assert gd_file.read_text(encoding="utf-8") == source


def test_write_continues_after_unsafe_legacy_file(
    docs, validator, scripts_tree, monkeypatch, sleeps, capsys
):
    """Skip an unsafe file while writing valid files before and after it."""
    paths = [
        scripts_tree / "scripts/core/a_one.gd",
        scripts_tree / "scripts/core/b_two.gd",
        scripts_tree / "scripts/ui/c_three.gd",
    ]
    unsafe_source = LEGACY_FIXTURE_GD.replace(
        "## Captures input events.", "## See @param below."
    )
    for path in paths:
        source = unsafe_source if path == paths[1] else LEGACY_FIXTURE_GD
        path.write_text(source, encoding="utf-8")
    client = fake_client(*(gemini_reply(good_member()) for _ in paths))
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: client)
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    docs.main()

    assert paths[1].read_text(encoding="utf-8") == unsafe_source
    for path in (paths[0], paths[2]):
        proposed = path.read_text(encoding="utf-8")
        assert proposed != LEGACY_FIXTURE_GD
        assert "## [param event]: The input event detected by the engine." in proposed
        assert not docs.RE_DOXYGEN_TAG.search(proposed)
        assert validator.validate_file(path) == []
        assert docs.compute_non_doc_bytes_sha256(
            proposed
        ) == docs.compute_non_doc_bytes_sha256(LEGACY_FIXTURE_GD)
    # The write loop pauses once between each pair of batch files. main() now leaves
    # b_two out of the batch, so the two files left need one pause, not two. The
    # extra pause belonged to b_two, which never called Gemini.
    assert client.models.generate_content.call_count == 2
    assert sleeps == [docs.REQUEST_PACING_SECONDS]
    assert "[SKIPPED: LEGACY DOXYGEN] b_two.gd" in capsys.readouterr().out
    assert sorted((scripts_tree / "scripts").rglob("*.*")) == sorted(paths)


@pytest.mark.parametrize(
    "script",
    PRODUCTION_SCRIPTS,
    ids=[p.relative_to(PROJECT_ROOT).as_posix() for p in PRODUCTION_SCRIPTS],
)
def test_production_script_legacy_docs_migrate_cleanly(docs, script):
    """Every legacy Doxygen line in a real production script can be migrated.

    A line the migration cannot rewrite (a tag mid-sentence, an empty @param)
    makes the docs sync skip that whole file, so it would never be documented.
    This catches such a line in the PR that adds it, not weeks later in the
    scheduled run. The migration must also keep code bytes identical and be
    idempotent, so a second docs sync run changes nothing.
    """
    source = script.read_text(encoding="utf-8")

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert (
        unmigrated == []
    ), f"{script.name}: rewrite these doc lines by hand (Native BBCode): {unmigrated}"
    assert not docs.RE_DOXYGEN_TAG.search(
        "".join(
            line
            for line in migrated.splitlines(keepends=True)
            if docs.RE_DOC_LINE.match(line.rstrip("\r\n"))
        )
    )
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])
    assert all(
        len(line.rstrip("\r\n")) <= 100
        for line in migrated.splitlines()
        if docs.RE_DOC_LINE.match(line)
    )


def test_production_scripts_are_found():
    """Guards the parametrized test above against silently collecting nothing."""
    assert len(PRODUCTION_SCRIPTS) >= 30
    assert PROJECT_ROOT / "scripts/entities/player.gd" in PRODUCTION_SCRIPTS
