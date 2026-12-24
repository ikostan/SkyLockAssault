# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Regression tests for the Godot test workflows' download integrity."""

import hashlib
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = [
    ("gut_tests.yml", "Install GUT", "gut"),
    ("gdunit4_tests.yml", "Install GDUnit4 Core", "gdUnit4"),
]


@pytest.fixture(params=WORKFLOWS, ids=[item[0] for item in WORKFLOWS])
def workflow(request):
    """Load a test workflow and its add-on installation metadata."""
    filename, install_name, addon = request.param
    path = ROOT / ".github" / "workflows" / filename
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = {step.get("name"): step for step in data["jobs"]["unit-test"]["steps"]}
    return path, steps, install_name, addon


def test_no_tag_archive_downloads(workflow):
    """Ensure test workflows do not download tag archives."""
    path, _, _, _ = workflow
    assert "archive/refs/tags/" not in path.read_text(encoding="utf-8")


def test_addon_fetch_is_pinned_and_verified(workflow):
    """Verify add-on fetches are pinned to and checked against a commit SHA."""
    _, steps, install_name, _ = workflow
    step = steps[install_name]
    script = step["run"]
    assert re.fullmatch(r"[0-9a-f]{40}", step["env"]["ADDON_SHA"])
    assert step["env"]["ADDON_URL"].startswith("https://github.com/")
    assert 'fetch --depth 1 "$ADDON_URL" "$ADDON_SHA"' in script
    assert "rev-parse HEAD)" in script
    assert '!= "$ADDON_SHA"' in script
    assert "${{" not in script


@pytest.mark.parametrize("checksum", ["empty", "wrong", "valid"])
def test_godot_checksum_cannot_be_skipped(workflow, tmp_path, checksum):
    """Verify Godot downloads require a matching checksum."""
    _, steps, _, _ = workflow
    script = steps["Download and Verify Godot Binary"]["run"]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    commands = {
        "wget": 'printf "test binary" > "Godot_v${GODOT_VERSION}_linux.x86_64.zip"',
        "unzip": "exit 0",
        "mv": "exit 0",
        "chmod": "exit 0",
    }
    for name, body in commands.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        stub.chmod(0o755)
    digest = hashlib.sha256(b"test binary").hexdigest()
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "GODOT_VERSION": "test",
        "GODOT_SHA256": {"empty": "", "wrong": "0" * 64, "valid": digest}[checksum],
    }
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if checksum == "valid":
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0
        message = (
            "GODOT_SHA256 is required" if checksum == "empty" else "Checksum mismatch"
        )
        assert message in result.stdout


@pytest.mark.parametrize("case", ["valid", "missing_commit", "wrong_head"])
def test_install_step_rejects_unverified_commits(workflow, tmp_path, case):
    """Verify installation rejects missing or mismatched commits."""
    _, steps, install_name, addon = workflow
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    subprocess.run(["git", "init", "-q", str(upstream)], check=True)
    addon_dir = upstream / "addons" / addon / "bin"
    addon_dir.mkdir(parents=True)
    (addon_dir / "GdUnitCmdTool.gd").write_text("test", encoding="utf-8")
    subprocess.run(["git", "-C", str(upstream), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(upstream),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "test",
        ],
        check=True,
    )
    sha = subprocess.check_output(
        ["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True
    ).strip()
    if case == "missing_commit":
        sha = ("0" if sha[0] != "0" else "1") + sha[1:]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "project.godot").write_text("[debug]\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_stub(bin_dir, "sleep", "exit 0")  # skip the retry pauses
    env = os.environ | steps[install_name]["env"]
    env |= {
        "PATH": f"{bin_dir}:{env['PATH']}",
        "ADDON_URL": str(upstream),
        "ADDON_SHA": sha,
    }
    if case == "wrong_head":
        git = bin_dir / "git"
        real_git = shlex.quote(shutil.which("git"))
        git.write_text(
            '#!/bin/sh\nif [ "$3" = rev-parse ]; then\n'
            f'  echo {"0" * 40}\nelse\n  exec {real_git} "$@"\nfi\n',
            encoding="utf-8",
        )
        git.chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", steps[install_name]["run"]],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if case == "valid":
        assert result.returncode == 0, result.stdout + result.stderr
        assert (workspace / "addons" / addon / "bin" / "GdUnitCmdTool.gd").is_file()
    else:
        assert result.returncode != 0
        assert not (workspace / "addons" / addon).exists()
        if case == "wrong_head":
            assert "commit verification failed" in result.stdout


def _write_stub(bin_dir, name, body):
    """Write an executable shell stub into bin_dir."""
    stub = bin_dir / name
    stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    stub.chmod(0o755)


@pytest.mark.parametrize(
    ("mode", "failures", "attempts", "succeeds"),
    [
        ("error", 2, 3, True),
        ("error", 3, 3, False),
        ("hang", 1, 2, True),
        ("hang", 3, 3, False),
    ],
    ids=["recovers", "gives_up", "stall_recovers", "stall_gives_up"],
)
def test_gdunit4_fetch_retries_are_bounded(
    tmp_path, mode, failures, attempts, succeeds
):
    """Verify failed or stalled gdUnit4 fetches are retried at most three times."""
    path = ROOT / ".github" / "workflows" / "gdunit4_tests.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = {step.get("name"): step for step in data["jobs"]["unit-test"]["steps"]}
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "fetches"
    failure = "exit 128" if mode == "error" else f"exec {shutil.which('sleep')} 20"
    # A successful fetch and checkout are faked; no network is involved.
    _write_stub(
        bin_dir,
        "git",
        f"""case "$3" in
  init) mkdir -p "$2/.git" ;;
  fetch)
    echo x >> {shlex.quote(str(log))}
    [ "$(wc -l < {shlex.quote(str(log))})" -gt {failures} ] || {failure}
    mkdir -p "$2/addons/gdUnit4/bin"
    : > "$2/addons/gdUnit4/bin/GdUnitCmdTool.gd" ;;
  rev-parse) echo "$ADDON_SHA" ;;
esac""",
    )
    _write_stub(bin_dir, "sleep", "exit 0")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "project.godot").write_text("[debug]\n", encoding="utf-8")
    env = os.environ | steps["Install GDUnit4 Core"]["env"]
    env |= {"PATH": f"{bin_dir}:{env['PATH']}", "FETCH_TIMEOUT": "1"}
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", steps["Install GDUnit4 Core"]["run"]],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert len(log.read_text(encoding="utf-8").splitlines()) == attempts
    assert (result.returncode == 0) is succeeds, result.stdout + result.stderr
    assert (workspace / "addons" / "gdUnit4").exists() is succeeds


def test_gdunit4_fetch_retries_fit_step_timeout():
    """Verify three stalled attempts finish before the step is cancelled."""
    path = ROOT / ".github" / "workflows" / "gdunit4_tests.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    steps = {step.get("name"): step for step in data["jobs"]["unit-test"]["steps"]}
    step = steps["Install GDUnit4 Core"]
    attempt_limit = int(step["env"]["FETCH_TIMEOUT"]) + 5  # plus --kill-after
    worst_case = 3 * attempt_limit + 2 * 5  # plus the two pauses
    assert worst_case < step["timeout-minutes"] * 60
