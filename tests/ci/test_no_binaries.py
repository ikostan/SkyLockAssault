# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_no_binaries.py
"""Keep compiled programs out of the repository (#1597)."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BINARY_SUFFIXES = (".exe", ".dll", ".so")
# First bytes of ELF, Windows (PE) and macOS (Mach-O) programs.
PROGRAM_MAGIC = (
    b"\x7fELF",
    b"MZ",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
)


def tracked_files():
    """Return every path git tracks, relative to the repository root."""
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [path for path in result.stdout.split("\0") if path]


def test_git_tracks_no_compiled_programs():
    """Nobody can review a committed program, so none is tracked."""
    files = tracked_files()
    assert files, "git returned no tracked files"
    assert [f for f in files if f.lower().endswith(BINARY_SUFFIXES)] == []
    # A Linux or macOS program often has no suffix, so read the files too.
    assert [f for f in files if is_program(ROOT / f)] == []


def is_program(path):
    """Return True when the file starts like a compiled program."""
    if not path.is_file():
        return False
    with path.open("rb") as handle:
        return handle.read(4).startswith(PROGRAM_MAGIC)


def is_ignored(path):
    """Return True when the ignore rules cover the path."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path],
        cwd=ROOT,
        check=False,
    )
    return result.returncode == 0


def test_local_tool_folder_is_untracked_and_ignored():
    """Nothing in bin/ is tracked, and git ignores anything put there."""
    assert [f for f in tracked_files() if f.startswith("bin/")] == []
    assert is_ignored("bin/gdcov-4.7-stable.exe")


@pytest.mark.parametrize("name", ["gdcov", "gdcov.exe"])
def test_coverage_runner_at_the_configured_path_is_ignored(name):
    """override.cfg points at ./gdcov, which has no suffix to catch."""
    config = (ROOT / "override.cfg").read_text(encoding="utf-8")
    assert 'runner/gdcov_path="./gdcov"' in config
    assert name not in tracked_files()
    assert is_ignored(name)
