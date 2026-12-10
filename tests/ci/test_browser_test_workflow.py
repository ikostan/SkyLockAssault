# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_browser_test_workflow.py

"""
Structural tests for .github/workflows/browser_test.yml (PR #872, Issue #1004).

Validates the failure-only diagnostics upload step, the pre-test artifact
cleanup step, and the additional pytest flags added to the sharded test run.
Issue #1004 adds guards for server readiness, failure-path reporting,
SHA pinning, and the Node.js version used for coverage conversion.
"""

import re
import shlex
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "browser_test.yml"
SHA_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    """Parse the browser_test.yml workflow file once for all tests in this module."""
    with open(WORKFLOW_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="module")
def test_shard_steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the ordered list of steps for the test-shard job."""
    return workflow["jobs"]["test-shard"]["steps"]


def _find_step(steps: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Find a step by its 'name' key, failing loudly if it cannot be located."""
    for step in steps:
        if step.get("name") == name:
            return step
    raise AssertionError(f"Step '{name}' not found in workflow steps")


def test_workflow_file_is_valid_yaml(workflow: dict[str, Any]) -> None:
    """Sanity check that the workflow parses to the expected top-level shape."""
    assert "jobs" in workflow
    assert "test-shard" in workflow["jobs"]
    assert "build-web" in workflow["jobs"]


def test_start_server_step_registers_wasm_mime_and_optimized_handler(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Verify the security-isolated server starts via serve_web_export.py."""
    step = _find_step(test_shard_steps, "Start Security-Isolated HTTP Server")
    script = step["run"]

    assert "python3 .github/scripts/serve_web_export.py 8080" in script
    # #1189: the served directory must be exactly the Web_thread_off export, not
    # just start with it (export/web_thread_off_old would pass a substring check).
    commands = [
        shlex.split(line)
        for line in script.splitlines()
        if "serve_web_export.py" in line
    ]
    assert len(commands) == 1, "expected exactly one serve_web_export.py command"
    assert commands[0] == [
        "python3",
        ".github/scripts/serve_web_export.py",
        "8080",
        "export/web_thread_off",
        "&",
    ]
    # #1004: the start step only launches the server; a probe here would fail the
    # step under bash -e before the dedicated wait step could retry.
    assert "curl" not in script
    assert "sleep" not in script


def test_create_artifacts_directory_step_purges_stale_diagnostics(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Verify stale trace/screenshot/video artifacts are purged before each run."""
    step = _find_step(test_shard_steps, "Create Artifacts Directory")
    script = step["run"]

    assert "mkdir -p artifacts" in script
    assert "rm -f artifacts/trace_*.zip" in script
    assert "artifacts/failure_*.png" in script
    assert "artifacts/video_*.webm" in script


def test_run_sharded_tests_step_uses_thread_based_timeout_and_live_output(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Verify the sharded pytest invocation includes the new debugging flags."""
    step = _find_step(test_shard_steps, "Run Sharded Tests")
    script = step["run"]

    assert "-v" in script
    assert "-s" in script
    assert "--capture=no" in script
    assert "--timeout-method=thread" in script
    assert "--junitxml=artifacts/junit.xml" in script


def test_failure_diagnostic_artifacts_upload_only_on_failure(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Verify diagnostics are uploaded only on failure, scoped and short-lived."""
    step = _find_step(test_shard_steps, "Upload Failure Diagnostic Artifacts")

    assert step["if"] == "failure()"
    assert step["uses"].startswith("actions/upload-artifact@")
    assert SHA_PINNED.match(step["uses"])
    assert step["with"]["name"] == (
        "test-failures-${{ matrix.artifact_suffix }}${{ env.RUNNER_SUFFIX }}"
    )
    assert step["with"]["if-no-files-found"] == "ignore"
    assert step["with"]["retention-days"] == 7

    paths = step["with"]["path"]
    assert "artifacts/trace_*.zip" in paths
    assert "artifacts/failure_*.png" in paths
    assert "artifacts/video_*.webm" in paths
    # Coverage JSON must not be swept up into the failure-only diagnostics bundle.
    assert "coverage_*.json" not in paths


def test_old_always_run_screenshot_upload_step_was_removed(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Regression guard: the old unconditional screenshot/coverage step is gone."""
    names = {step.get("name") for step in test_shard_steps}

    assert "Upload Screenshot and Coverage Artifacts" not in names
    assert "Upload Failure Diagnostic Artifacts" in names


def test_other_always_run_upload_steps_are_unaffected(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Ensure unrelated always() uploads (metrics/junit/lcov) were left untouched."""
    for name in (
        "Upload LCOV Artifact",
        "Upload Test Report Artifact",
        "Upload Profiling Baseline Artifact (#776)",
    ):
        step = _find_step(test_shard_steps, name)
        assert step["if"] == "always()"


# --- Issue #1004 regression guards ---


def test_wait_step_tracks_readiness_explicitly(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """A server that answers on the final attempt must not fail the job."""
    script = _find_step(test_shard_steps, "Wait For WEB Server Response")["run"]

    assert "ready=true" in script
    assert "$i -eq 20" not in script
    assert "curl -I http://localhost:8080/index.html" in script


def test_test_report_runs_even_when_tests_fail(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """The results summary is most useful on failed runs, so it must not skip."""
    assert _find_step(test_shard_steps, "Test Results Summary")["if"] == "always()"


def test_xmllint_report_and_its_apt_install_were_removed(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Regression guard (#1156): the summary step replaced the xmllint report.

    xmllint was the only reason the shards ran apt-get, so neither may return:
    each apt-get call is a network step that can hang on a dead mirror.
    """
    names = {step.get("name") for step in test_shard_steps}
    scripts = "\n".join(step.get("run", "") for step in test_shard_steps)

    assert "Test Report" not in names
    assert "Install System Dependencies" not in names
    assert "xmllint" not in scripts
    assert "apt-get" not in scripts


def test_coverage_conversion_runs_for_failed_tests(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """LCOV exists for the always()/!cancelled() upload steps on failed runs."""
    for name in (
        "List Coverage Reports",
        "Set up Node.js for Coverage Conversion",
        "Install Conversion Tools",
        "Convert V8 to LCOV",
    ):
        assert _find_step(test_shard_steps, name)["if"] == "!cancelled()"


def test_all_actions_are_sha_pinned(workflow: dict[str, Any]) -> None:
    """Every action in every job is pinned to a full 40-character commit SHA."""
    for job_name, job in workflow["jobs"].items():
        for step in job["steps"]:
            if "uses" in step:
                assert SHA_PINNED.match(step["uses"]), f"{job_name}: {step['uses']}"


def test_coverage_node_version_is_supported_lts(
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """Coverage conversion must use a supported Node.js LTS line (even major, 22+).

    Node.js 18 and 20 are end-of-life (20 since April 2026). Using a minimum
    instead of a fixed list keeps the test valid when newer LTS lines (e.g. 26)
    are adopted. Raise the floor when Node.js 22 reaches end-of-life (April 2027).
    """
    step = _find_step(test_shard_steps, "Set up Node.js for Coverage Conversion")
    major = int(str(step["with"]["node-version"]).split(".")[0])

    assert major >= 22, f"Node.js {major} is end-of-life"
    assert major % 2 == 0, f"Node.js {major} is not an LTS line"


@pytest.mark.parametrize(
    ("ready_on", "exit_code", "attempts", "head_requests"),
    [(1, 0, 1, 1), (20, 0, 20, 1), (21, 1, 20, 0)],
    ids=["immediately-ready", "ready-on-last-attempt", "never-ready"],
)
def test_wait_step_obeys_retry_boundary(
    test_shard_steps: list[dict[str, Any]],
    ready_on: int,
    exit_code: int,
    attempts: int,
    head_requests: int,
) -> None:
    """Execute the actual wait loop with deterministic HTTP and sleep substitutes."""
    script = _find_step(test_shard_steps, "Wait For WEB Server Response")["run"]
    harness = r"""
ready_on="$1"
probes=0
headers=0
curl() {
  if [[ "$1" == "-I" ]]; then
    headers=$((headers + 1))
    return 0
  fi
  probes=$((probes + 1))
  [[ "$probes" -ge "$ready_on" ]]
}
sleep() { :; }
trap 'echo "probes=$probes headers=$headers"' EXIT
"""
    result = subprocess.run(
        [
            "bash",
            "--noprofile",
            "--norc",
            "-eo",
            "pipefail",
            "-c",
            harness + script,
            "readiness-test",
            str(ready_on),
        ],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    assert result.returncode == exit_code, result.stdout + result.stderr
    assert f"probes={attempts} headers={head_requests}" in result.stdout
    if exit_code:
        assert "did not respond after 20 attempts" in result.stderr
    else:
        assert f"Server ready (attempt {attempts})" in result.stdout


# --- Issue #1194 regression guards ---

EXPECTED_SHARDS = {
    "Core Web Flows": ("tests/*_test.py", "core"),
    "CI & Security": ("tests/ci/*.py", "ci"),
}


def _run_sharded_tests(
    test_shard_steps: list[dict[str, Any]],
    test_path: str,
    cwd: Path,
    pytest_exit_code: int = 0,
) -> subprocess.CompletedProcess[str]:
    """Execute the real Run Sharded Tests script with pytest replaced by a stub.

    The stub only records its arguments, so the test checks the script's own
    branching (files found vs. none) without running a browser.
    """
    script = _find_step(test_shard_steps, "Run Sharded Tests")["run"]
    script = script.replace("${{ matrix.test_path }}", test_path).replace(
        "${{ inputs.pw_timeout }}", "30000"
    )
    harness = (
        'pytest() { printf "pytest-arg: <%s>\\n" "$@"; '
        'echo "pytest-called: $*"; '
        f"return {pytest_exit_code}; "
        "}\n"
    )
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", harness + script],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


def test_shard_matrix_runs_only_core_and_ci_suites(workflow: dict[str, Any]) -> None:
    """The matrix holds exactly the two suites that have tests (#1194)."""
    include = workflow["jobs"]["test-shard"]["strategy"]["matrix"]["include"]
    shards = {
        entry["suite"]: (entry["test_path"], entry["artifact_suffix"])
        for entry in include
    }

    assert shards == EXPECTED_SHARDS
    assert len(include) == len(EXPECTED_SHARDS), "duplicate shard entry"


def test_no_shard_can_opt_out_of_requiring_tests(
    workflow: dict[str, Any],
    test_shard_steps: list[dict[str, Any]],
) -> None:
    """The allow_empty switch is gone from the matrix and the run step (#1194)."""
    include = workflow["jobs"]["test-shard"]["strategy"]["matrix"]["include"]
    script = _find_step(test_shard_steps, "Run Sharded Tests")["run"]

    for entry in include:
        assert "allow_empty" not in entry, entry["suite"]
    assert "allow_empty" not in script


@pytest.mark.parametrize("suite", sorted(EXPECTED_SHARDS))
def test_every_shard_pattern_matches_test_files(suite: str) -> None:
    """Each shard's pattern finds files in the repo, so no shard fails as empty."""
    pattern = EXPECTED_SHARDS[suite][0]

    assert sorted(PROJECT_ROOT.glob(pattern)), f"{suite}: nothing matches {pattern}"


def test_empty_shard_fails_after_writing_zero_test_results(
    test_shard_steps: list[dict[str, Any]],
    tmp_path: Path,
) -> None:
    """A pattern with no matches fails the step but still leaves a 0-test XML.

    The XML lets the Test Results Summary step show which shard broke.
    """
    (tmp_path / "artifacts").mkdir()

    result = _run_sharded_tests(test_shard_steps, "tests/missing/*.py", tmp_path)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "pytest-called" not in result.stdout
    assert "No test files matched pattern: tests/missing/*.py" in result.stdout
    assert "Required suite failed" in result.stderr
    junit = (tmp_path / "artifacts" / "junit.xml").read_text(encoding="utf-8")
    assert junit.startswith('<?xml version="1.0" encoding="utf-8"?>')
    assert 'tests="0"' in junit


def test_shard_with_matching_files_runs_pytest(
    test_shard_steps: list[dict[str, Any]],
    tmp_path: Path,
) -> None:
    """A pattern with matches passes every file to pytest and succeeds."""
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "tests").mkdir()
    for name in ("a_test.py", "b_test.py"):
        (tmp_path / "tests" / name).write_text("", encoding="utf-8")

    result = _run_sharded_tests(test_shard_steps, "tests/*_test.py", tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "pytest-called: tests/a_test.py tests/b_test.py" in result.stdout
    assert "--junitxml=artifacts/junit.xml" in result.stdout
    assert "No test files matched" not in result.stdout


@pytest.mark.parametrize("pytest_exit_code", [1, 2, 5])
def test_nonempty_shard_propagates_pytest_failure(
    test_shard_steps: list[dict[str, Any]],
    tmp_path: Path,
    pytest_exit_code: int,
) -> None:
    """Failed tests, collection errors, and zero collected tests fail the shard."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a_test.py").touch()

    result = _run_sharded_tests(
        test_shard_steps, "tests/*_test.py", tmp_path, pytest_exit_code
    )

    assert result.returncode == pytest_exit_code, result.stdout + result.stderr
    assert "pytest-called" in result.stdout
    assert "No test files matched" not in result.stdout


def test_shard_passes_only_matches_as_individual_arguments(
    test_shard_steps: list[dict[str, Any]], tmp_path: Path
) -> None:
    """Glob expansion excludes unrelated files and preserves spaces in filenames."""
    (tmp_path / "tests").mkdir()
    for name in ("a_test.py", "with space_test.py", "helper.py", "a_test.py.bak"):
        (tmp_path / "tests" / name).touch()

    result = _run_sharded_tests(test_shard_steps, "tests/*_test.py", tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    args = [
        line for line in result.stdout.splitlines() if line.startswith("pytest-arg:")
    ]
    assert args[:2] == [
        "pytest-arg: <tests/a_test.py>",
        "pytest-arg: <tests/with space_test.py>",
    ]
    assert not any("helper.py" in arg or ".bak" in arg for arg in args)


def test_empty_shard_overwrites_stale_success_report(
    test_shard_steps: list[dict[str, Any]], tmp_path: Path
) -> None:
    """An empty shard must leave valid zero-test XML rather than stale success data."""
    (tmp_path / "artifacts").mkdir()
    report = tmp_path / "artifacts" / "junit.xml"
    report.write_text(
        '<testsuites><testsuite tests="42"/></testsuites>', encoding="utf-8"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "helper.py").touch()

    result = _run_sharded_tests(test_shard_steps, "tests/*_test.py", tmp_path)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "pytest-called" not in result.stdout
    root = ET.parse(report).getroot()
    assert root.tag == "testsuites"
    suites = root.findall("testsuite")
    assert len(suites) == 1
    for counter in ("tests", "failures", "errors", "skipped"):
        assert suites[0].get(counter) == "0"


# --- Issue #1189 regression guards ---


def test_ci_builds_and_serves_the_web_thread_off_preset(
    workflow: dict[str, Any],
) -> None:
    """The full suite runs on Web_thread_off (threads off), not on Web_test.

    The threaded Web_test build needs more than the 4 CPUs of a standard GitHub
    runner when WebGL has no GPU: it stalls on 4 CPUs and passes on 8 and 16,
    while Web_thread_off passes on 4 (#1189 Docker runs).
    """
    export = _find_step(workflow["jobs"]["build-web"]["steps"], "Export Godot to Web")

    assert export["with"]["presets_to_export"] == "Web_thread_off"
    assert export["with"]["relative_export_path"] == "./export/web_thread_off"


@pytest.mark.parametrize(
    ("manifest_sha", "exit_code", "message"),
    [
        ("current", 0, "Artifact integrity verified"),
        ("stale", 1, "Commit SHA mismatch"),
        (None, 1, "Build manifest missing"),
    ],
    ids=["current-artifact", "wrong-commit", "legacy-export-only"],
)
def test_web_thread_off_manifest_is_used_to_validate_the_artifact(
    workflow: dict[str, Any],
    test_shard_steps: list[dict[str, Any]],
    tmp_path: Path,
    manifest_sha: str | None,
    exit_code: int,
    message: str,
) -> None:
    """Validate the Web_thread_off export, even if another export's SHA matches."""
    build_steps = workflow["jobs"]["build-web"]["steps"]
    generate = _find_step(build_steps, "Generate Build Integrity Manifest")["run"]
    validate = _find_step(test_shard_steps, "Validate Artifact Integrity")["run"]
    current_sha = "a" * 40
    export_dir = tmp_path / "export" / "web_thread_off"
    export_dir.mkdir(parents=True)
    legacy_dir = export_dir.with_name("web_test")
    legacy_dir.mkdir()
    (legacy_dir / "build_manifest.json").write_text(
        f'{{"commit_sha": "{current_sha}"}}', encoding="utf-8"
    )

    if manifest_sha is not None:
        artifact_sha = current_sha if manifest_sha == "current" else "b" * 40
        generate = generate.replace("${{ github.sha }}", artifact_sha).replace(
            "${{ inputs.godot_version }}", "test-version"
        )
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-e", "-c", generate],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (export_dir / "build_manifest.json").is_file()

    validate = validate.replace("${{ github.sha }}", current_sha)
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-c", validate],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == exit_code, output
    assert message in output
