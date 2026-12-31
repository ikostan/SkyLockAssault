# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_no_binaries.py
"""Keep compiled programs out of the repository (#1597)."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BINARY_SUFFIXES = (".exe", ".dll", ".so")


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


def test_local_tool_folder_is_untracked_and_ignored():
    """Nothing in bin/ is tracked, and git ignores anything put there."""
    assert [f for f in tracked_files() if f.startswith("bin/")] == []
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", "bin/gdcov-4.7-stable.exe"],
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0
