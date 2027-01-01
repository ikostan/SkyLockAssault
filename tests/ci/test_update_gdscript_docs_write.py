# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_write.py
"""Docs generator tests: write batches, round trips and dependency pins."""

import re
import sys
from pathlib import Path

import pytest
import yaml

from tests.ci.docs_bot_helpers import (
    FOCUS_PARAMS,
    PROJECT_ROOT,
    REJECTED_MARKER,
    REQUIREMENTS,
    fake_client,
    gemini_reply,
    good_member,
    sent_prompts,
)


# -----------------------------------------------------------------------------
# 7. Write batches
# -----------------------------------------------------------------------------
def queue(*slot_counts):
    """Actionable-file queue entries with the given slot counts."""
    return [(Path(f"scripts/core/file_{i}.gd"), n) for i, n in enumerate(slot_counts)]


def test_actionable_selects_missing_and_non_compliant_members(docs):
    """Both consumers share the same missing/non-compliant status filter."""
    declarations = [
        docs.MemberDeclaration(
            name=status.name.lower(),
            kind="function",
            decl_line=1,
            insert_line=1,
            params=[],
            context_snippet="",
            status=status,
        )
        for status in docs.DocStatus
    ]

    assert [declaration.status for declaration in docs._actionable(declarations)] == [
        docs.DocStatus.MISSING,
        docs.DocStatus.NON_COMPLIANT,
    ]


def test_batch_stops_at_file_limit(docs):
    """No more than max_files files are taken, in queue order."""
    files = queue(1, 1, 1, 1)
    assert docs.select_write_batch(files, max_files=2, max_slots=30) == files[:2]


def test_batch_stops_before_exceeding_slot_budget(docs):
    """A file that would overflow the slot budget ends the batch, keeping order."""
    files = queue(10, 15, 10, 1)
    assert docs.select_write_batch(files, max_files=5, max_slots=30) == files[:2]


def test_batch_always_takes_first_file(docs):
    """An oversized first file is still processed, alone, so it cannot block the queue."""
    files = queue(40, 1)
    assert docs.select_write_batch(files, max_files=5, max_slots=30) == files[:1]


def test_batch_defaults_follow_module_limits(docs, monkeypatch):
    """Without arguments the batch uses the module-level limits."""
    monkeypatch.setattr(docs, "MAX_FILES_MODIFIED_PER_RUN", 1)
    files = queue(1, 1)
    assert docs.select_write_batch(files) == files[:1]


def test_batch_of_empty_queue_is_empty(docs):
    """Nothing to do yields an empty batch."""
    assert docs.select_write_batch([], max_files=5, max_slots=30) == []


def test_batch_limits_stay_within_free_tier_quota(docs):
    """Pacing stays under 15 RPM, and a worst-case batch fits the 500 requests/day."""
    assert 60 / docs.REQUEST_PACING_SECONDS <= 15
    assert docs.MAX_DOC_SLOTS_MODIFIED_PER_RUN * 3 <= 500  # 3 attempts per slot


def run_write(docs, monkeypatch, max_files):
    """Run main() --write with a fake client; return prepared and committed files."""
    prepared, committed = [], []
    monkeypatch.setattr(docs, "MAX_FILES_MODIFIED_PER_RUN", max_files)
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())

    def fake_prepare(client, path, check_mode):
        """Record the file and return an empty change instead of calling Gemini."""
        prepared.append(path.name)
        return docs.ProposedFileChange(path, "", "", 1)

    monkeypatch.setattr(docs, "prepare_file_change", fake_prepare)
    monkeypatch.setattr(
        docs,
        "atomic_commit_all_changes",
        lambda changes: committed.extend(c.file_path.name for c in changes),
    )
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])
    docs.main()
    return prepared, committed


def test_write_with_default_limits_takes_whole_small_queue(
    docs, scripts_tree, monkeypatch, sleeps
):
    """With the shipped limits, a small queue is cleared in one run."""
    prepared, committed = run_write(docs, monkeypatch, docs.MAX_FILES_MODIFIED_PER_RUN)
    assert prepared == committed == ["a_one.gd", "b_two.gd", "c_three.gd"]


def test_write_processes_a_batch_in_queue_order(
    docs, scripts_tree, monkeypatch, sleeps
):
    """--write prepares several files in order and commits them together."""
    prepared, committed = run_write(docs, monkeypatch, max_files=2)
    assert prepared == ["a_one.gd", "b_two.gd"]
    assert committed == ["a_one.gd", "b_two.gd"]
    assert sleeps == [docs.REQUEST_PACING_SECONDS]  # paced between files


def test_write_skips_files_with_manual_style_errors(
    docs, scripts_tree, monkeypatch, sleeps, capsys
):
    """A manual style fix warns and takes no slot in the write batch."""
    manual_file = scripts_tree / "scripts/core/a_one.gd"
    manual_file.write_text(
        "extends Node\n## :param: needs manual correction\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )
    fourth_file = scripts_tree / "scripts/ui/d_four.gd"
    fourth_file.write_text("extends Node\nfunc d_four() -> void:\n\tpass\n")

    prepared, committed = run_write(docs, monkeypatch, max_files=3)

    assert prepared == committed == ["b_two.gd", "c_three.gd", "d_four.gd"]
    assert "Doc style needs a manual fix" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["style", "doxygen", "private_doxygen"])
def test_write_fails_when_only_manual_fixes_remain(
    docs, scripts_tree, monkeypatch, capsys, kind
):
    """A blocked-only queue fails and lists each file instead of claiming success."""
    for path in (scripts_tree / "scripts").rglob("*.gd"):
        path.unlink()
    blocked = scripts_tree / "scripts/core/a_one.gd"
    tag = (
        "## :param: needs manual correction"
        if kind == "style"
        else "## See @param below."
    )
    source = f"extends Node\n{tag}\nfunc _private() -> void:\n\tpass\n"
    if kind != "private_doxygen":
        source += "func public() -> void:\n\tpass\n"
    blocked.write_text(source, encoding="utf-8")
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    output = capsys.readouterr().out
    assert exc.value.code == 1
    assert "scripts/core/a_one.gd" in output
    assert "Repository is up-to-date" not in output
    if kind == "private_doxygen":
        assert "Legacy Doxygen tag cannot be migrated automatically" in output
    assert blocked.read_text(encoding="utf-8") == source


# A doc line between the annotation and its function makes it ambiguous
AMBIGUOUS_SOURCE = (
    'extends Node\n\n\n@warning_ignore("unused_parameter")\n## Detached.\n'
    "func public(value: int) -> void:\n\tpass\n"
)


def test_write_fails_when_only_an_ambiguous_declaration_remains(
    docs, scripts_tree, monkeypatch, capsys
):
    """A declaration --check rejects as ambiguous is never up to date."""
    for path in (scripts_tree / "scripts").rglob("*.gd"):
        path.unlink()
    blocked = scripts_tree / "scripts/core/a_one.gd"
    blocked.write_text(AMBIGUOUS_SOURCE, encoding="utf-8")
    client = fake_client()
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: client)
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    output = capsys.readouterr().out
    assert exc.value.code == 1
    assert "scripts/core/a_one.gd" in output
    assert "Repository is up-to-date" not in output
    client.models.generate_content.assert_not_called()
    assert blocked.read_text(encoding="utf-8") == AMBIGUOUS_SOURCE


def test_write_warns_about_an_ambiguous_file_while_writing_others(
    docs, scripts_tree, monkeypatch, capsys, sleeps
):
    """A partial write names the ambiguous file it leaves behind."""
    blocked = scripts_tree / "scripts/core/a_one.gd"
    blocked.write_text(AMBIGUOUS_SOURCE, encoding="utf-8")

    prepared, committed = run_write(docs, monkeypatch, max_files=3)

    assert prepared == committed == ["b_two.gd", "c_three.gd"]
    assert (
        f"::warning file={blocked},line=6::Declaration 'public' is ambiguous"
        in capsys.readouterr().out
    )


def test_write_excludes_unsafe_doxygen_before_batch_selection(
    docs, scripts_tree, monkeypatch, sleeps, capsys
):
    """Unsafe legacy files consume neither file nor slot budget."""
    blocked = scripts_tree / "scripts/core/a_one.gd"
    blocked.write_text(
        "extends Node\n## See @param below.\nfunc _private() -> void:\n\tpass\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs, "MAX_DOC_SLOTS_MODIFIED_PER_RUN", 2)

    prepared, committed = run_write(docs, monkeypatch, max_files=2)

    assert prepared == committed == ["b_two.gd", "c_three.gd"]
    assert (
        "Legacy Doxygen tag cannot be migrated automatically" in capsys.readouterr().out
    )


def test_write_keeps_unsafe_tags_in_docs_scheduled_for_regeneration(
    docs, scripts_tree, monkeypatch, sleeps, capsys
):
    """An unsafe tag in an actionable member does not block its file."""
    candidate = scripts_tree / "scripts/core/a_one.gd"
    candidate.write_text(
        "extends Node\n## See @param below.\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )

    prepared, committed = run_write(docs, monkeypatch, max_files=1)

    assert prepared == committed == ["a_one.gd"]
    assert "[SKIPPED: LEGACY DOXYGEN]" not in capsys.readouterr().out


def test_write_lists_all_blocked_files_when_no_candidates_remain(
    docs, scripts_tree, monkeypatch, capsys
):
    """Style and legacy blockers are both reported in a blocked-only run."""
    style_file = scripts_tree / "scripts/core/a_one.gd"
    legacy_file = scripts_tree / "scripts/core/b_two.gd"
    (scripts_tree / "scripts/ui/c_three.gd").unlink()
    sources = {
        style_file: "extends Node\n## :param: fix this\nfunc public() -> void:\n\tpass\n",
        legacy_file: (
            "extends Node\n## See @param below.\nfunc _private() -> void:\n\tpass\n"
            "func public() -> void:\n\tpass\n"
        ),
    }
    for path, source in sources.items():
        path.write_text(source, encoding="utf-8")
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    output = capsys.readouterr().out
    assert exc.value.code == 1
    assert "[FAIL-CLOSED] Documentation needs a manual fix in:" in output
    assert "  - scripts/core/a_one.gd" in output
    assert "  - scripts/core/b_two.gd" in output
    assert "Repository is up-to-date" not in output
    assert all(
        path.read_text(encoding="utf-8") == source for path, source in sources.items()
    )


@pytest.mark.parametrize("phase", ["scan", "prepare"])
def test_doxygen_warning_maps_moved_duplicate_to_original_line(
    docs, scripts_tree, monkeypatch, capsys, phase
):
    """An identical tag in regenerated docs must not hide a moved private tag."""
    for path in (scripts_tree / "scripts").rglob("*.gd"):
        path.unlink()
    blocked = scripts_tree / "scripts/core/a_one.gd"
    source = (
        "extends Node\n## See @param below.\nfunc public() -> void:\n\tpass\n"
        "func _private() -> void:\n\t## See @param below.\n\tpass\n"
    )
    blocked.write_text(source, encoding="utf-8")
    client = fake_client()

    if phase == "scan":
        monkeypatch.setattr(docs.genai, "Client", lambda api_key: client)
        monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])
        with pytest.raises(SystemExit) as exc:
            docs.main()
        assert exc.value.code == 1
    else:
        assert docs.prepare_file_change(client, blocked, check_mode=False) is None

    warnings = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::warning ")
    ]
    assert warnings == [
        f"::warning file={blocked},line=6::Legacy Doxygen tag cannot be "
        "migrated automatically: ## See @param below."
    ]
    client.models.generate_content.assert_not_called()
    assert blocked.read_text(encoding="utf-8") == source


@pytest.mark.parametrize(
    "mode, exit_code", [("--audit", 0), ("--check", 1), ("--write", 1)]
)
def test_warning_maps_duplicate_tag_to_original_line(
    docs, scripts_tree, monkeypatch, capsys, mode, exit_code
):
    """An earlier identical converted tag must not steal the warning location."""
    for path in (scripts_tree / "scripts").rglob("*.gd"):
        path.unlink()
    blocked = scripts_tree / "scripts/core/a_one.gd"
    source = (
        "extends Node\n## :rtype: void\nfunc first() -> void:\n\tpass\n"
        "func second():\n\t## :rtype: void\n\tpass\n"
    )
    blocked.write_text(source, encoding="utf-8")
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", mode])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    assert exc.value.code == exit_code
    assert (
        f"::warning file={blocked},line=6::Doc style needs a manual fix"
        in capsys.readouterr().out
    )
    assert blocked.read_text(encoding="utf-8") == source


def test_check_fails_for_files_with_manual_style_errors(
    docs, scripts_tree, monkeypatch, capsys
):
    """--check continues to fail when a manual style fix is required."""
    manual_file = scripts_tree / "scripts/core/a_one.gd"
    manual_file.write_text(
        "extends Node\n## :param: needs manual correction\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--check"])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    assert exc.value.code == 1
    assert "Doc style needs a manual fix" in capsys.readouterr().out


def test_write_commits_nothing_when_a_file_fails(
    docs, scripts_tree, monkeypatch, sleeps
):
    """A failure in a later file fails closed before anything is written."""
    committed = []

    def fake_prepare(client, path, check_mode):
        """Fail closed on the second file, as prepare_file_change does on errors."""
        if path.name == "b_two.gd":
            sys.exit(1)
        return docs.ProposedFileChange(path, "", "", 1)

    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())
    monkeypatch.setattr(docs, "prepare_file_change", fake_prepare)
    monkeypatch.setattr(docs, "atomic_commit_all_changes", committed.extend)
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])
    with pytest.raises(SystemExit):
        docs.main()
    assert committed == []


# -----------------------------------------------------------------------------
# 8. Round trip through prepare_file_change
# -----------------------------------------------------------------------------
FIXTURE_GD = (
    "extends Node\n"
    "\n"
    "\n"
    "func ensure_initial_focus(candidate: Control, allowed_controls: Array, context: String) -> void:\n"
    "\tpass\n"
)


def test_round_trip_injection_is_compliant_and_preserves_code(docs, tmp_path, sleeps):
    """Injected docs re-parse as COMPLIANT and non-doc bytes are unchanged."""
    gd_file = tmp_path / "focus.gd"
    gd_file.write_text(FIXTURE_GD, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    for name in FOCUS_PARAMS:
        assert f"## [param {name}]: " in change.proposed_source
    decls, ok = docs.parse_declarations_from_ast(change.proposed_source)
    assert ok
    (decl,) = decls
    docs.classify_member(decl)
    assert decl.status == docs.DocStatus.COMPLIANT
    assert docs.compute_non_doc_bytes_sha256(
        FIXTURE_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)


def test_round_trip_drops_stale_local_reference_but_keeps_external_link(
    docs, validator, tmp_path, sleeps
):
    """A rewrite can remove a dead local link, but must retry for an external one."""
    source = (
        "extends Node\n\n\n"
        "## Moves keyboard focus using [InputMap].\n"
        "## Supersedes [method old_focus]; see [method Settings.save].\n"
        "func ensure_initial_focus() -> void:\n"
        "\tpass\n"
    )
    gd_file = tmp_path / "focus.gd"
    gd_file.write_text(source, encoding="utf-8")
    plain = good_member(parameters=[], description="See Settings.save.")
    kept = dict(plain, description="See [method Settings.save].")
    client = fake_client(gemini_reply(plain), gemini_reply(kept))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    _, retry = sent_prompts(client)
    feedback = retry.split(REJECTED_MARKER, 1)[1]
    assert "ensure_initial_focus: [method Settings.save]" in feedback
    assert "[method old_focus]" not in feedback
    assert "[method Settings.save]" in change.proposed_source
    assert "[method old_focus]" not in change.proposed_source
    assert docs.verify_modification_allowlist(source, change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


@pytest.mark.parametrize(
    "script",
    ["scripts/core/settings.gd", "scripts/ui/components/input_remap_button.gd"],
)
def test_corrected_input_docstrings_pass_contract(validator, script):
    """The PR's corrections for invalid input tags pass the production validator.

    A member with no docstring at all is the docs bot's backlog, not a tag error,
    so "is missing docstrings." findings are left out. They became visible once
    constants, enums and exports were parsed again (section 12).
    """
    errors = validator.validate_file(PROJECT_ROOT / script)
    assert [e for e in errors if not e.endswith(" is missing docstrings.")] == []


# -----------------------------------------------------------------------------
# 9. Dependency pins
# -----------------------------------------------------------------------------
def test_docs_workflow_cache_tracks_shared_requirements():
    """Changing the shared pins invalidates the documentation workflow's pip cache."""
    workflow = yaml.safe_load(
        (PROJECT_ROOT / ".github/workflows/bi_weekly_gd_docstrings.yml").read_text(
            encoding="utf-8"
        )
    )
    setups = [
        step
        for step in workflow["jobs"]["sync-docstrings"]["steps"]
        if step.get("uses", "").startswith("actions/setup-python@")
    ]
    assert len(setups) == 1
    assert setups[0]["with"]["cache"] == "pip"
    assert (
        setups[0]["with"]["cache-dependency-path"]
        == REQUIREMENTS.relative_to(PROJECT_ROOT).as_posix()
    )


def test_every_workflow_running_ci_tests_installs_docs_requirements():
    """Any workflow that runs tests/ci/ must install the docs pins (#1058).

    The docs generator tests cannot even be collected without them, so a new
    runner of tests/ci/ that forgets the install breaks CI.
    """
    workflows = sorted((PROJECT_ROOT / ".github/workflows").glob("*.yml"))
    missing = []
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        runs_ci_tests = re.search(
            r"pytest[^\n]*tests/ci|test_path:\s*\"tests/ci/", text
        )
        if runs_ci_tests and ".github/scripts/requirements-docs.txt" not in text:
            missing.append(path.name)
    assert missing == [], missing


def test_docs_requirements_are_exact_pins():
    """requirements-docs.in pins exactly the three docs dependencies."""
    entries = [
        line.strip()
        for line in REQUIREMENTS.with_suffix(".in")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    names = []
    for entry in entries:
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", entry)
        assert match, f"Not an exact pin: {entry!r}"
        # PEP 503 normalisation: google_genai, Google.GenAI and google-genai match
        names.append(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    assert len(names) == len(set(names)), f"Package pinned more than once: {names}"
    assert set(names) == {"google-genai", "pydantic", "gdtoolkit"}


@pytest.mark.parametrize(
    "workflow_path, job",
    [
        (".github/workflows/bi_weekly_gd_docstrings.yml", "sync-docstrings"),
        (".github/workflows/test_ci_scripts.yml", "test-python"),
        # The "CI & Security" browser shard also runs tests/ci/*.py (#1058)
        (".github/workflows/browser_test.yml", "test-shard"),
    ],
)
def test_workflows_install_docs_requirements_file(workflow_path, job):
    """Every workflow that runs these tests installs the shared pins, never inline."""
    workflow = yaml.safe_load(
        (PROJECT_ROOT / workflow_path).read_text(encoding="utf-8")
    )
    # Only active shell lines count: a commented-out install must not pass
    active_lines = [
        line.strip()
        for step in workflow["jobs"][job]["steps"]
        for line in step.get("run", "").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(
        re.fullmatch(
            r"pip install --require-hashes -r \.github/scripts/requirements-docs\.txt",
            line,
        )
        for line in active_lines
    ), active_lines
    assert not any(
        re.search(r"\b(google-genai|gdtoolkit|pydantic)==", line)
        for line in active_lines
    )
