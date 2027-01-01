# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_docstrings_workflow.py
"""Regression tests for PR #1007's documentation automation scope guard."""

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = PROJECT_ROOT / ".github/workflows/bi_weekly_gd_docstrings.yml"


@pytest.fixture(scope="module")
def workflow():
    """Parse bi_weekly_gd_docstrings.yml once for all tests in this module."""
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def steps(workflow):
    """Map step names to step definitions for the sync-docstrings job."""
    return {
        step.get("name"): step for step in workflow["jobs"]["sync-docstrings"]["steps"]
    }


def git(repo, *args):
    """Run a git command in ``repo`` and fail the test on a non-zero exit."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )


@pytest.fixture
def isolated_repo(tmp_path):
    """Reuse existing history without creating commits or changing the task checkout."""
    repo = tmp_path / "repo"
    git(
        PROJECT_ROOT,
        "clone",
        "--quiet",
        "--shared",
        "--no-checkout",
        str(PROJECT_ROOT),
        str(repo),
    )
    git(repo, "sparse-checkout", "set", "scripts")
    git(repo, "checkout", "--quiet", "HEAD")
    return repo


def run_scope_check(repo, steps):
    """Run the workflow's "Final Documentation Scope Check" script inside ``repo``."""
    return subprocess.run(
        [
            "bash",
            "--noprofile",
            "--norc",
            "-eo",
            "pipefail",
            "-c",
            steps["Final Documentation Scope Check"]["run"],
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


@pytest.mark.parametrize(
    "subtree", ["core", "entities", "managers", "resources", "system", "ui"]
)
def test_scope_guard_accepts_existing_scripts_in_each_allowed_subtree(
    isolated_repo, steps, subtree
):
    """A docs-only edit to an existing script in each allowed subtree passes."""
    script = next((isolated_repo / "scripts" / subtree).rglob("*.gd"), None)
    if script is None:
        pytest.fail(f"No .gd file found under scripts/{subtree}")
    with script.open("a", encoding="utf-8") as stream:
        stream.write("\n## Additional documentation.\n")

    result = run_scope_check(isolated_repo, steps)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        script.relative_to(isolated_repo).as_posix()
        in git(isolated_repo, "diff", "--cached", "--name-only").stdout
    )


def test_scope_guard_accepts_no_changes(isolated_repo, steps):
    """A run where the generator changed nothing passes the scope check."""
    result = run_scope_check(isolated_repo, steps)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("staged", [False, True], ids=["untracked", "already-staged"])
def test_scope_guard_rejects_new_scripts_even_inside_allowed_subtree(
    isolated_repo, steps, staged
):
    """New files are rejected even in an allowed subtree, staged or not."""
    script = isolated_repo / "scripts/managers/unexpected.gd"
    script.write_text("extends Node\n", encoding="utf-8")
    if staged:
        git(isolated_repo, "add", str(script))

    result = run_scope_check(isolated_repo, steps)

    assert result.returncode == 1
    assert "attempted to create files" in result.stdout
    assert "scripts/managers/unexpected.gd" in result.stdout


def test_scope_guard_rejects_deleted_production_script(isolated_repo, steps):
    """Deleting a production script fails the scope check."""
    script = isolated_repo / "scripts/managers/audio_manager.gd"
    script.unlink()

    result = run_scope_check(isolated_repo, steps)

    assert result.returncode == 1
    assert "attempted to delete files" in result.stdout
    assert "scripts/managers/audio_manager.gd" in result.stdout


def test_scope_guard_rejects_tracked_changes_outside_production_scripts(
    isolated_repo, steps
):
    """Edits to tracked files outside the six production subtrees are rejected."""
    with (isolated_repo / "README.md").open("a", encoding="utf-8") as stream:
        stream.write("\nUnexpected edit.\n")

    result = run_scope_check(isolated_repo, steps)

    assert result.returncode == 1
    assert "outside production scope" in result.stdout
    assert "README.md" in result.stdout


def test_scope_guard_checks_staged_whitespace(isolated_repo, steps):
    """`git diff --cached --check` catches trailing whitespace in staged edits."""
    script = isolated_repo / "scripts/managers/audio_manager.gd"
    with script.open("a", encoding="utf-8") as stream:
        stream.write("\n## Trailing whitespace.  \n")

    result = run_scope_check(isolated_repo, steps)

    assert result.returncode != 0
    assert "trailing whitespace" in result.stdout + result.stderr


def test_sync_serializes_runs_and_bounds_execution(workflow):
    """Runs are queued, not cancelled, and the job has a 30-minute timeout."""
    assert workflow["concurrency"] == {
        "group": "gdscript-docs-sync",
        "cancel-in-progress": False,
    }
    assert workflow["jobs"]["sync-docstrings"]["timeout-minutes"] == 30


def test_write_permissions_are_job_level_only(workflow):
    """Only the sync job may write; a new job starts with no access (#1360)."""
    assert workflow["permissions"] == {}
    assert workflow["jobs"]["sync-docstrings"]["permissions"] == {
        "contents": "write",
        "pull-requests": "write",
    }


def test_optional_app_authentication_has_fallback_and_limited_permissions(steps):
    """The App token is optional, narrowly scoped, and falls back to GITHUB_TOKEN."""
    token_step = steps["Generate GitHub App Token"]
    assert token_step["if"] == "${{ vars.DOCS_BOT_CLIENT_ID != '' }}"
    assert token_step["id"] == "app-token"
    assert token_step["with"] == {
        "client-id": "${{ vars.DOCS_BOT_CLIENT_ID }}",
        "private-key": "${{ secrets.DOCS_BOT_PRIVATE_KEY }}",
        "permission-contents": "write",
        "permission-pull-requests": "write",
    }
    assert steps["Create or Update Pull Request"]["with"]["token"] == (
        "${{ steps.app-token.outputs.token || secrets.GITHUB_TOKEN }}"
    )


# --- PR check: the docs contract on changed files (#1286) ---

PR_WORKFLOW_PATH = PROJECT_ROOT / ".github/workflows/lint_test_on_pull.yml"
PR_DOCS_JOB = "gddocs"
PR_DOCS_STEP = "Validate Docstrings in Changed Files"
# Appended to a production script: a docstring with the #1285 contract break.
BROKEN_DOC = "\n\n## Uses [InputMap].\nfunc docs_probe_1286() -> void:\n\tpass\n"


def _find_step(job, name):
    """Return the job's step with this name; fail the test clearly if it is missing."""
    for step in job["steps"]:
        if step.get("name") == name:
            return step
    raise AssertionError(f"Step {name!r} not found in the {PR_DOCS_JOB} job")


@pytest.fixture(scope="module")
def pr_docs_job():
    """The docs-contract job of lint_test_on_pull.yml."""
    workflow = yaml.safe_load(PR_WORKFLOW_PATH.read_text(encoding="utf-8"))
    return workflow["jobs"][PR_DOCS_JOB]


@pytest.fixture
def pr_repo(tmp_path):
    """A throwaway clone with scripts/ and the validator, at the current HEAD.

    Returns ``(repo, base_sha)``. Tests commit their change on top, as a PR would.
    """
    repo = tmp_path / "repo"
    git(
        PROJECT_ROOT,
        "clone",
        "--quiet",
        "--shared",
        "--no-checkout",
        str(PROJECT_ROOT),
        str(repo),
    )
    git(repo, "sparse-checkout", "set", "scripts", ".github/scripts")
    git(repo, "checkout", "--quiet", "HEAD")
    base_sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    return repo, base_sha


def commit_all(repo, message):
    """Commit every change in ``repo``; with no change, the commit is empty."""
    git(repo, "add", "-A")
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "--quiet",
            "--allow-empty",
            "-m",
            message,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )


def python_bin_dir(tmp_path, executable=sys.executable):
    """Return a directory whose ``python`` runs ``executable``, for the front of PATH.

    ``python`` is a small shell script that execs the interpreter by its own path,
    not a symlink: Python finds a virtual environment from the path it was started
    by, so a symlink elsewhere would lose the venv and its packages (CodeRabbit).
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    python = bin_dir / "python"
    python.write_text(
        f'#!/bin/sh\nexec {shlex.quote(str(executable))} "$@"\n', encoding="utf-8"
    )
    python.chmod(0o755)
    return bin_dir


def run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path):
    """Run the job's validation step in ``repo`` against ``base_sha``.

    ``python`` is put on PATH as this interpreter, as setup-python does in CI.
    """
    bin_dir = python_bin_dir(tmp_path)
    step = _find_step(pr_docs_job, PR_DOCS_STEP)
    env = {
        **os.environ,
        "BASE_SHA": base_sha,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def run_python_on_path(bin_dir, code):
    """Run ``python -c code`` with ``bin_dir`` first on PATH; return its stdout."""
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
    result = subprocess.run(
        ["python", "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return result.stdout.strip()


def test_python_on_path_keeps_this_interpreters_environment(tmp_path):
    """The ``python`` the step runs is this interpreter, with the same packages."""
    bin_dir = python_bin_dir(tmp_path)
    code = "import sys, gdtoolkit; print(sys.prefix)"
    assert run_python_on_path(bin_dir, code) == sys.prefix


def test_python_on_path_keeps_a_virtual_environment(tmp_path):
    """CodeRabbit (#1287): with a venv interpreter, ``python`` must stay in the venv.

    A symlink to the venv's python resolved to the base install and lost the venv.
    """
    venv = tmp_path / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv)],
        capture_output=True,
        timeout=120,
        check=True,
    )
    venv_python = venv / ("Scripts" if os.name == "nt" else "bin") / "python"
    expected = subprocess.run(
        [str(venv_python), "-c", "import sys; print(sys.prefix)"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.strip()
    bin_dir = python_bin_dir(tmp_path, venv_python)
    assert run_python_on_path(bin_dir, "import sys; print(sys.prefix)") == expected
    assert Path(expected).resolve() == venv.resolve()


def test_pr_docs_job_runs_on_gdscript_changes_read_only(pr_docs_job):
    """The job runs for GDScript changes, read-only, with a timeout, on 24.04."""
    assert pr_docs_job["needs"] == "detect-changes"
    assert pr_docs_job["if"] == "${{ needs.detect-changes.outputs.gdscript == 'true' }}"
    assert pr_docs_job["permissions"] == {"contents": "read"}
    assert pr_docs_job["runs-on"] == "ubuntu-24.04"
    assert pr_docs_job["timeout-minutes"] <= 10


def test_pr_docs_job_diffs_against_the_pr_base(pr_docs_job):
    """Full history is fetched, and the step diffs against the PR base commit."""
    checkout = _find_step(pr_docs_job, "Checkout Code")
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["persist-credentials"] is False
    step = _find_step(pr_docs_job, PR_DOCS_STEP)
    assert step["env"]["BASE_SHA"] == "${{ github.event.pull_request.base.sha }}"
    assert "validate_gdscript_docs.py" in step["run"]


def test_pr_docs_job_installs_the_shared_pins(pr_docs_job):
    """The validator's dependencies come from the docs bot's pinned file."""
    runs = "\n".join(s.get("run", "") for s in pr_docs_job["steps"])
    assert (
        "pip install --require-hashes -r .github/scripts/requirements-docs.txt" in runs
    )


def test_no_job_waits_on_the_pr_docs_job():
    """No job needs the docs check, so a docs break doesn't skip the test jobs."""
    workflow = yaml.safe_load(PR_WORKFLOW_PATH.read_text(encoding="utf-8"))
    waiting = []
    for job_id, job in workflow["jobs"].items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        if PR_DOCS_JOB in needs:
            waiting.append(job_id)
    assert not waiting, f"these jobs must not need {PR_DOCS_JOB}: {waiting}"


@pytest.mark.parametrize(
    "subtree", ["core", "entities", "managers", "resources", "system", "ui"]
)
def test_pr_docs_check_fails_on_a_contract_break_in_each_subtree(
    pr_repo, pr_docs_job, tmp_path, subtree
):
    """A docstring break in a changed file of any documented subtree fails the PR."""
    repo, base_sha = pr_repo
    script = next((repo / "scripts" / subtree).rglob("*.gd"), None)
    if script is None:
        pytest.fail(f"No .gd file found under scripts/{subtree}")
    with script.open("a", encoding="utf-8") as stream:
        stream.write(BROKEN_DOC)
    commit_all(repo, "break docs")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert script.relative_to(repo).as_posix() in output
    assert "[InputMap]" in output


def test_pr_docs_check_passes_valid_changes_and_lists_them(
    pr_repo, pr_docs_job, tmp_path
):
    """A change that keeps the contract passes, and the checked file is listed."""
    repo, base_sha = pr_repo
    script = repo / "scripts/managers/audio_manager.gd"
    with script.open("a", encoding="utf-8") as stream:
        stream.write("\n# A plain comment.\n")
    commit_all(repo, "valid change")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "Validating: scripts/managers/audio_manager.gd" in output


def test_pr_docs_check_covers_every_commit_of_the_pr(pr_repo, pr_docs_job, tmp_path):
    """A break in an earlier PR commit fails, even when the last commit is valid."""
    repo, base_sha = pr_repo
    broken = repo / "scripts/core/settings.gd"
    with broken.open("a", encoding="utf-8") as stream:
        stream.write(BROKEN_DOC)
    commit_all(repo, "break docs")
    with (repo / "scripts/managers/audio_manager.gd").open(
        "a", encoding="utf-8"
    ) as stream:
        stream.write("\n# A plain comment.\n")
    commit_all(repo, "valid change")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "scripts/core/settings.gd" in output


@pytest.mark.parametrize(
    "name",
    ["café_probe_1286.gd", "docs probe 1286.gd", "docs\nprobe_1286.gd"],
    ids=["non-ascii", "space", "newline"],
)
def test_pr_docs_check_validates_unusual_file_names(
    pr_repo, pr_docs_job, tmp_path, name
):
    """CodeRabbit (#1287): git quotes non-ASCII paths in --name-only output, which
    made the subtree filter skip them. Such a file is still validated and fails.
    """
    repo, base_sha = pr_repo
    script = repo / "scripts" / "ui" / name
    script.write_text("extends Node\n" + BROKEN_DOC, encoding="utf-8")
    commit_all(repo, "unusual file name")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert f"Validating: scripts/ui/{name}" in output
    assert "[InputMap]" in output


@pytest.mark.parametrize(
    "base_sha, message",
    [
        ("0" * 40, "bad object"),
        ("not-a-revision", "bad revision"),
        ("", "BASE_SHA is empty"),
    ],
    ids=["missing-commit", "bad-revision", "empty"],
)
def test_pr_docs_check_fails_when_the_diff_fails(
    pr_repo, pr_docs_job, tmp_path, base_sha, message
):
    """Qodo (#1287): if git diff can't run (base commit missing, empty BASE_SHA), the
    step must fail. It used to report "no changed files" and pass without checking.
    """
    repo, _ = pr_repo
    with (repo / "scripts/core/settings.gd").open("a", encoding="utf-8") as stream:
        stream.write(BROKEN_DOC)
    commit_all(repo, "break docs")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert message in output
    assert "No changed GDScript files" not in output
    assert "Validating:" not in output


def test_pr_docs_check_only_validates_changed_files(pr_repo, pr_docs_job, tmp_path):
    """An unchanged file is not validated, even one that would fail."""
    repo, _ = pr_repo
    # Break a file in the base, then change a different one in the "PR".
    broken = repo / "scripts/core/settings.gd"
    with broken.open("a", encoding="utf-8") as stream:
        stream.write(BROKEN_DOC)
    commit_all(repo, "break docs in the base")
    new_base = git(repo, "rev-parse", "HEAD").stdout.strip()
    with (repo / "scripts/managers/audio_manager.gd").open(
        "a", encoding="utf-8"
    ) as stream:
        stream.write("\n# A plain comment.\n")
    commit_all(repo, "valid change")

    result = run_pr_docs_check(repo, new_base, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "scripts/core/settings.gd" not in output


def test_pr_docs_check_skips_files_outside_the_documented_subtrees(
    pr_repo, pr_docs_job, tmp_path
):
    """A .gd file outside the six subtrees is not validated."""
    repo, base_sha = pr_repo
    outside = repo / "scripts/docs_probe_1286.gd"
    outside.write_text("extends Node\n" + BROKEN_DOC, encoding="utf-8")
    commit_all(repo, "file outside the subtrees")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "No changed GDScript files in the documented subtrees." in output


def test_pr_docs_check_skips_deleted_files(pr_repo, pr_docs_job, tmp_path):
    """A deleted script is left out, so the validator never gets a missing path."""
    repo, base_sha = pr_repo
    (repo / "scripts/managers/audio_manager.gd").unlink()
    commit_all(repo, "delete a script")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "No changed GDScript files in the documented subtrees." in output


def test_pr_docs_check_passes_with_no_changes(pr_repo, pr_docs_job, tmp_path):
    """A PR with no script changes passes without running the validator."""
    repo, base_sha = pr_repo
    commit_all(repo, "nothing")

    result = run_pr_docs_check(repo, base_sha, pr_docs_job, tmp_path)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "No changed GDScript files in the documented subtrees." in output


def test_generator_step_stays_on_the_v1beta_gemini_api(steps):
    """google-genai 3.x defaults to v1, so the generator step must ask for v1beta."""
    env = steps["Generate & Inject GDScript Docstrings"]["env"]
    assert env["GOOGLE_GENAI_API_VERSION"] == "v1beta"
