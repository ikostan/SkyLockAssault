# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_verify_godot.py

"""
Regression guards for the Godot downloads in verify_godot.sh (#1394).

The script downloads the Godot executable and the 1.2 GB export templates in the
CI checks and in the itch.io deploy. A dropped connection must be retried, not
fail the whole job. These tests read the script; they download nothing.
"""

import pathlib
import shlex

import pytest

SCRIPT = pathlib.Path(".github/scripts/verify_godot.sh")


def _download_args(output: str) -> list[str]:
    """
    Return the arguments of the script's one curl command that saves to `output`.

    Args:
        output: The `-o` value as the script writes it, e.g. ``$EXE_FILE``.
    """
    text = SCRIPT.read_text(encoding="utf-8").replace("\\\n", " ")
    commands = [
        shlex.split(line)
        for line in text.splitlines()
        if line.strip().startswith("curl ")
    ]
    matches = [args for args in commands if output in args]
    assert len(matches) == 1, f"Expected one curl download to {output}: {matches}"
    return matches[0]


@pytest.mark.parametrize("output", ["$EXE_FILE", "$TEMPLATE_FILE"])
def test_binary_download_retries_dropped_connection(output: str) -> None:
    """Verify the download retries 3 times on any error, connection resets included."""
    args = _download_args(output)
    assert "--retry" in args, f"{output}: curl has no --retry"
    assert args[args.index("--retry") + 1] == "3"
    # curl's --retry alone does not cover a connection reset (exit 56).
    assert "--retry-all-errors" in args, f"{output}: curl has no --retry-all-errors"
