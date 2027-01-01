# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_deploy_workflows.py

"""Tests for the itch.io production and staging deploy workflows."""

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = PROJECT_ROOT / ".github" / "workflows"
DEPLOY_SECRETS = {
    "ITCHIO_API_KEY": "${{ secrets.ITCHIO_API_KEY }}",
    "PRODUCTION_SALT": "${{ secrets.PRODUCTION_SALT }}",
}


def _load_workflow(name: str) -> dict[str, Any]:
    """Parse a workflow file from .github/workflows into a dictionary."""
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    """Return the trigger mapping; PyYAML parses the ``on`` key as ``True``."""
    return workflow.get("on", workflow.get(True)) or {}


def _deploy_job(job_id: str) -> dict[str, Any]:
    """Return one job of the reusable deploy workflow."""
    return _load_workflow("deploy_to_itch.yml")["jobs"][job_id]


def _named_step(job_id: str, name: str) -> dict[str, Any]:
    """Return the only step with this name in a deploy job."""
    matches = [
        step for step in _deploy_job(job_id)["steps"] if step.get("name") == name
    ]
    assert len(matches) == 1, f"expected exactly one '{name}' step in {job_id}"
    return matches[0]


def _run_step(run: str, cwd: Path, **env: str) -> int:
    """Run a step's script in bash and return its exit code."""
    return subprocess.run(
        ["bash", "-c", run],
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        check=False,
    ).returncode


def _step_index(
    steps: list[dict[str, Any]], matches: Callable[[dict[str, Any]], bool], error: str
) -> int:
    """Return the first matching step index, or raise an assertion with error."""
    for index, step in enumerate(steps):
        if matches(step):
            return index
    raise AssertionError(error)


def test_step_index() -> None:
    """Find the first matching step or raise the supplied error."""
    steps = [{"name": "first"}, {"name": "second"}, {"name": "second"}]
    assert _step_index(steps, lambda step: step["name"] == "second", "missing") == 1
    with pytest.raises(AssertionError, match="missing"):
        _step_index(steps, lambda step: step["name"] == "absent", "missing")


def test_staging_deploy_is_dispatch_only() -> None:
    """Staging deploys only on manual dispatch, with least-privilege permissions."""
    workflow = _load_workflow("deploy_staging.yml")

    assert list(_triggers(workflow)) == ["workflow_dispatch"]
    assert workflow["permissions"] == {"contents": "read"}

    prepare = workflow["jobs"]["prepare"]
    assert prepare["permissions"] == {"contents": "read"}
    assert prepare["runs-on"] == "ubuntu-24.04"
    assert "timeout-minutes" in prepare
    assert "${{ steps.short-sha.outputs.short_sha }}" == prepare["outputs"]["short_sha"]
    short_sha_step = prepare["steps"][0]
    assert "set -euo pipefail" in short_sha_step["run"]
    assert "%.7s" in short_sha_step["run"]
    assert workflow["jobs"]["deploy"]["permissions"] == {
        "actions": "read",
        "contents": "read",
        "security-events": "write",
    }


def test_staging_deploy_targets_staging() -> None:
    """Staging calls the shared deploy with the staging environment and target."""
    workflow = _load_workflow("deploy_staging.yml")
    deploy = workflow["jobs"]["deploy"]

    assert deploy["with"]["build_environment"] == "build-staging"
    assert deploy["with"]["push_environment"] == "itch-staging"
    assert deploy["with"]["itch_target"].endswith("sky-lock-assault-staging:web")
    assert deploy["with"]["version"] == (
        "staging-${{ needs.prepare.outputs.short_sha }}"
    )
    assert deploy["needs"] == ["prepare"]
    assert deploy["secrets"] == DEPLOY_SECRETS, "staging passes only the two named"


def test_production_deploy_targets_production() -> None:
    """Production keeps its environment and the existing main target."""
    workflow = _load_workflow("lint_test_deploy.yml")
    deploy = workflow["jobs"]["deploy-itch"]

    assert deploy["with"]["build_environment"] == "build-production"
    assert deploy["with"]["push_environment"] == "itch-production"
    assert deploy["with"]["itch_target"] == "ikostan/sky-lock-assault:main"
    assert deploy["secrets"] == DEPLOY_SECRETS, "production passes only the two named"


def test_deploy_job_uses_inputs() -> None:
    """The reusable deploy takes its environments and target from inputs."""
    workflow = _load_workflow("deploy_to_itch.yml")
    jobs = workflow["jobs"]
    triggers = _triggers(workflow)
    deploy_step = _named_step("push", "Deploy to itch.io with Butler")

    assert jobs["build"]["environment"] == "${{ inputs.build_environment }}"
    assert jobs["push"]["environment"] == "${{ inputs.push_environment }}"
    assert deploy_step["env"]["ITCH_TARGET"] == "${{ inputs.itch_target }}"
    assert all(
        "ikostan/" not in step.get("run", "")
        for job in jobs.values()
        for step in job.get("steps", [])
    )
    declared = triggers["workflow_call"]["secrets"]
    assert sorted(declared) == sorted(DEPLOY_SECRETS)
    assert all(secret["required"] is False for secret in declared.values())


def test_no_caller_passes_extra_secrets_to_deploy() -> None:
    """Every caller passes only ITCHIO_API_KEY and PRODUCTION_SALT, by name.

    ``secrets: inherit`` would hand every repository secret to branch code.
    A reusable workflow's secret is empty unless the caller passes it, even
    when it lives in an Environment, so staging must pass the two names too;
    the called job's Environment value then takes precedence.
    """
    expected = {
        "deploy_staging.yml": DEPLOY_SECRETS,
        "lint_test_deploy.yml": DEPLOY_SECRETS,
    }
    callers = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job_id, job in (workflow.get("jobs") or {}).items():
            if str(job.get("uses", "")).endswith("deploy_to_itch.yml"):
                callers.append(path.name)
                assert path.name in expected, f"unexpected caller {path.name}"
                assert (
                    job.get("secrets") == expected[path.name]
                ), f"{path.name}:{job_id}"

    assert sorted(callers) == sorted(expected)


def test_butler_step_rejects_missing_api_key() -> None:
    """The Butler push fails fast when the environment has no ITCHIO_API_KEY."""
    deploy_step = _named_step("push", "Deploy to itch.io with Butler")
    run = deploy_step["run"]

    assert deploy_step["env"]["BUTLER_API_KEY"] == "${{ secrets.ITCHIO_API_KEY }}"
    assert deploy_step["env"]["DEPLOY_ENV"] == "${{ inputs.push_environment }}"
    assert '[ -z "${BUTLER_API_KEY:-}" ]' in run
    assert run.index("exit 1") < run.index("butler push")


def test_deploy_actions_are_sha_pinned() -> None:
    """Every deploy action, CodeQL ones included, is pinned to a full commit SHA."""
    uses = [
        step["uses"]
        for name in ("deploy_to_itch.yml", "codeql.yml")
        for job in _load_workflow(name)["jobs"].values()
        # A job that calls a local workflow has no steps.
        for step in job.get("steps", [])
        if "uses" in step
    ]
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", ref), ref


def test_deploy_values_reach_shell_through_env_only() -> None:
    """Expressions cannot be interpreted as shell source."""
    for job in _load_workflow("deploy_to_itch.yml")["jobs"].values():
        for step in job.get("steps", []):
            assert "${{" not in step.get("run", ""), step.get("name")


def test_butler_checksum_runs_on_every_run(tmp_path: Path) -> None:
    """Every push downloads Butler and verifies it before extraction or use."""
    steps = _deploy_job("push")["steps"]
    assert not any("actions/cache" in step.get("uses", "") for step in steps)
    download_index = _step_index(
        steps,
        lambda step: "-o butler.zip" in step.get("run", ""),
        "expected a Butler download step",
    )
    assert "if" not in steps[download_index]
    assert "--retry 3 " in steps[download_index]["run"]
    assert "--retry-all-errors" in steps[download_index]["run"]
    verify_index = _step_index(
        steps,
        lambda step: 'butler.zip" | sha256sum -c' in step.get("run", ""),
        "expected a Butler checksum verification step",
    )
    verify = steps[verify_index]
    assert "if" not in verify
    assert "BUTLER_SHA256" in verify["run"]
    unzip_index = _step_index(
        steps,
        lambda step: "unzip butler.zip" in step.get("run", ""),
        "expected a step that unzips butler.zip",
    )
    execute_index = _step_index(
        steps,
        lambda step: "./butler/butler" in step.get("run", ""),
        "expected a Butler execution step",
    )
    assert download_index < verify_index < unzip_index < execute_index

    data = b"test archive"
    (tmp_path / "butler.zip").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    for checksum, expected in ((digest, 0), ("0" * 64, 1)):
        assert _run_step(verify["run"], tmp_path, BUTLER_SHA256=checksum) == expected


@pytest.mark.parametrize(
    ("version", "valid"),
    [
        ("v1.2.3", True),
        ("staging-abcdef0", True),
        ("staging-" + "a" * 40, True),
        ("staging-abcdef", False),
        ("staging-" + "a" * 41, False),
        ('v1.0"; echo x', False),
        ("v1.2.3\n", False),
        ("v1.2.3/extra", False),
    ],
)
def test_version_is_checked_before_injection(version: str, valid: bool) -> None:
    """Only accepted version formats can reach project.godot injection."""
    steps = _deploy_job("build")["steps"]
    check_index = _step_index(
        steps,
        lambda step: step.get("name") == "Validate Version",
        "expected a Validate Version step",
    )
    injection_index = _step_index(
        steps,
        lambda step: step.get("name") == "Inject Version into project.godot",
        "expected an Inject Version into project.godot step",
    )
    check = steps[check_index]
    assert check_index < injection_index
    assert "if" not in check
    assert check["env"]["VERSION"] == "${{ inputs.version }}"
    assert steps[injection_index]["env"]["VERSION"] == "${{ inputs.version }}"
    result = subprocess.run(
        ["bash", "-c", check["run"]],
        env={**os.environ, "VERSION": version},
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) is valid


def test_push_needs_build() -> None:
    """The deploy is split, and nothing is pushed before the build succeeds."""
    jobs = _load_workflow("deploy_to_itch.yml")["jobs"]

    assert sorted(jobs) == ["build", "codeql", "push"]
    assert "build" in jobs["push"]["needs"]
    assert "if" not in jobs["push"]


def test_push_waits_for_codeql() -> None:
    """Nothing is pushed until CodeQL has passed on the built export."""
    jobs = _load_workflow("deploy_to_itch.yml")["jobs"]

    assert jobs["codeql"]["uses"] == "./.github/workflows/codeql.yml"
    assert jobs["codeql"]["needs"] == ["build"]
    assert jobs["push"]["needs"] == ["build", "codeql"]


def test_codeql_scans_the_deployed_export(tmp_path: Path) -> None:
    """CodeQL scans the artifact that push sends, and builds nothing of its own."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()
    steps = job["steps"]

    def _find(key: str, part: str) -> int:
        """Return the index of the first step whose field contains part."""
        return _step_index(
            steps, lambda step: part in step.get(key, ""), f"no step with {part}"
        )

    checkout = _find("uses", "actions/checkout@")
    download = _find("uses", "download-artifact@")
    unzip = _find("name", "Unzip Web Export")
    init = _find("uses", "codeql-action/init@")
    analyze = _find("uses", "codeql-action/analyze@")

    assert steps[download]["with"]["name"] == "web-export"
    # Checkout empties the workspace, so it comes before the files arrive.
    assert checkout < download < unzip < analyze
    assert checkout < init < analyze
    for index in (download, unzip):
        assert "if" not in steps[index]
        assert "continue-on-error" not in steps[index]

    # Put a sample zip where the download step puts it, then run the unzip step.
    folder = tmp_path / steps[download]["with"]["path"]
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "Web.zip", "w") as archive:
        archive.writestr("index.js", "var a = 1;")
    assert _run_step(steps[unzip]["run"], tmp_path) == 0

    # The extracted file must be inside what CodeQL is configured to scan.
    config_file = PROJECT_ROOT / steps[init]["with"]["config-file"]
    patterns = yaml.safe_load(config_file.read_text(encoding="utf-8"))["paths"]
    scanned = [
        path
        for path in tmp_path.rglob("index.js")
        if any(
            fnmatch.fnmatchcase(path.relative_to(tmp_path).as_posix(), pattern)
            for pattern in patterns
        )
    ]
    assert scanned, f"index.js is outside the scanned paths {patterns}"
    script = "\n".join(step.get("run", "") for step in steps)
    assert "patch_index_js.sh" not in script
    assert not any("godot" in step.get("uses", "") for step in steps)


def test_codeql_scans_minified_files() -> None:
    """Godot's index.js is minified; without this CodeQL skips it."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()

    assert job["env"]["CODEQL_EXTRACTOR_JAVASCRIPT_ALLOW_MINIFIED_FILES"] == "true"


def test_codeql_gate_runs_after_analyze() -> None:
    """The gate reads the alerts after the upload, and its failure counts."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()
    steps = job["steps"]
    analyze = _step_index(
        steps,
        lambda step: "codeql-action/analyze@" in step.get("uses", ""),
        "expected a CodeQL analyze step",
    )
    gate = _step_index(
        steps,
        lambda step: "code-scanning/alerts" in step.get("run", ""),
        "expected a gate step",
    )

    wait = _step_index(
        steps,
        lambda step: "code-scanning/sarifs" in step.get("run", ""),
        "expected a step that waits for the upload to be processed",
    )

    assert analyze < wait < gate
    assert steps[wait]["env"]["SARIF_ID"] == (
        "${{ steps." + steps[analyze]["id"] + ".outputs.sarif-id }}"
    )
    assert "continue-on-error" not in job
    for index in (analyze, wait, gate):
        assert "continue-on-error" not in steps[index]
        assert "if" not in steps[index]


@pytest.mark.parametrize(
    ("sarif_id", "statuses", "code"),
    [
        ("abc", "complete", 0),
        ("abc", "pending error complete", 0),
        ("abc", "failed", 1),
        ("abc", "pending", 1),
        ("abc", "error", 1),
        ("", "complete", 1),
    ],
    ids=("complete", "slow", "failed", "never-done", "api-down", "no-upload"),
)
def test_codeql_waits_for_processing(
    tmp_path: Path, sarif_id: str, statuses: str, code: int
) -> None:
    """The gate is reached only once GitHub has processed this run's upload."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()
    try:
        run = next(
            step["run"]
            for step in job["steps"]
            if "code-scanning/sarifs" in step.get("run", "")
        )
    except StopIteration:
        pytest.fail("Missing SARIF processing step", pytrace=False)
    # Stand in for the API: one status per call, then the last one again.
    # "error" is a failed call. A file counts calls, as $(...) is a subshell.
    stub = """
sleep() { :; }
gh() {
  echo >> calls
  read -ra all <<< "$STATUSES"
  n=$(wc -l < calls)
  status=${all[n - 1]:-${all[-1]}}
  [ "$status" = error ] && return 1
  echo "$status"
}
"""

    assert (
        _run_step(
            stub + run,
            tmp_path,
            SARIF_ID=sarif_id,
            STATUSES=statuses,
            GITHUB_REPOSITORY="o/r",
        )
        == code
    )


def test_codeql_scans_one_run_at_a_time_per_ref() -> None:
    """Another run on the ref can't upload between this upload and its gate."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()

    # On the job that holds both steps, so the lock covers upload and gate.
    assert job["concurrency"] == {
        "group": "codeql-web-export-${{ github.ref }}",
        "cancel-in-progress": False,
        "queue": "max",
    }


WEB = "/language:javascript-web-export"


def _row(severity: str, category: str = WEB) -> str:
    """Return one alert as the gate's API query prints it."""
    return "\t".join((severity, "js/a", "a.js", "1", "url", category))


def _run_gate(tmp_path: Path, alerts: str, analyses: list[dict[str, str]]) -> int:
    """Run the gate step with the API stubbed; `gh --jq` is done by real jq."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()
    (tmp_path / "analyses.json").write_text(json.dumps(analyses), encoding="utf-8")
    stub = """
gh() {
  case "$*" in
    */code-scanning/analyses*) jq -r "${@: -1}" analyses.json ;;
    *) printf "%s" "$ALERTS" ;;
  esac
}
"""
    return _run_step(
        stub + job["steps"][-1]["run"],
        tmp_path,
        ALERTS=alerts,
        CATEGORY=job["env"]["CATEGORY"],
        SARIF_ID="mine",
        GITHUB_SHA="abc",
        GITHUB_REPOSITORY="o/r",
        GITHUB_REF="refs/heads/main",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary.md"),
    )


def _analysis(sarif_id: str, sha: str = "abc", category: str = WEB) -> dict[str, str]:
    """Return one entry of the analyses list."""
    return {"sarif_id": sarif_id, "commit_sha": sha, "category": category}


@pytest.mark.parametrize(
    ("alerts", "code"),
    [
        ("", 0),
        (_row("medium"), 0),
        (_row("none"), 0),
        (_row("high"), 1),
        (_row("low") + "\n" + _row("critical"), 1),
        (_row("high", "/language:python"), 0),
        (_row("critical", "/language:actions") + "\n" + _row("low"), 0),
    ],
    ids=(
        "no-alerts",
        "medium",
        "no-severity",
        "high",
        "critical",
        "python-high",
        "workflow-critical",
    ),
)
def test_codeql_gate_result(tmp_path: Path, alerts: str, code: int) -> None:
    """Only a high or critical alert in the export fails; every alert is listed."""
    assert _run_gate(tmp_path, alerts, [_analysis("mine")]) == code
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert summary.count("- **") == len(alerts.splitlines())


@pytest.mark.parametrize(
    ("analyses", "code"),
    [
        ([_analysis("x", category="/language:python"), _analysis("mine")], 0),
        ([_analysis("newer", "def"), _analysis("mine")], 1),
        ([_analysis("mine", "def")], 1),
        ([_analysis("other")], 1),
        ([_analysis("mine", category="/language:python")], 1),
        ([], 1),
    ],
    ids=(
        "source-scan-is-newer",
        "newer-export-scan",
        "other-commit",
        "other-upload",
        "other-category",
        "none",
    ),
)
def test_codeql_gate_needs_its_own_analysis(
    tmp_path: Path, analyses: list[dict[str, str]], code: int
) -> None:
    """A clean alert list counts only if the newest export analysis is this run's."""
    assert _run_gate(tmp_path, "", analyses) == code


def test_codeql_gate_fails_when_the_api_call_fails(tmp_path: Path) -> None:
    """An unreadable alert list must not look like an empty one."""
    (job,) = _load_workflow("codeql.yml")["jobs"].values()

    assert (
        _run_step(
            "gh() { return 1; }\n" + job["steps"][-1]["run"],
            tmp_path,
            GITHUB_REPOSITORY="o/r",
            GITHUB_REF="refs/heads/main",
            GITHUB_STEP_SUMMARY=str(tmp_path / "summary.md"),
        )
        != 0
    )


def test_push_job_runs_no_repo_code() -> None:
    """The job holding the key checks nothing out and uses one GitHub action."""
    push = _deploy_job("push")
    uses = [step["uses"] for step in push["steps"] if "uses" in step]

    assert push["permissions"] == {}
    assert [ref.split("@")[0] for ref in uses] == ["actions/download-artifact"]
    assert all(".github/" not in step.get("run", "") for step in push["steps"])


@pytest.mark.parametrize(
    ("secret", "job_id"), [("ITCHIO_API_KEY", "push"), ("PRODUCTION_SALT", "build")]
)
def test_secrets_stay_in_their_job(secret: str, job_id: str) -> None:
    """Each secret is referenced by one job only."""
    jobs = _load_workflow("deploy_to_itch.yml")["jobs"]
    users = [
        name for name, job in jobs.items() if f"secrets.{secret}" in yaml.dump(job)
    ]

    assert users == [job_id]


@pytest.mark.parametrize("version", ["v1.2.3", "staging-abcdef0"])
def test_push_verifies_artifact_hash(tmp_path: Path, version: str) -> None:
    """The packaged files preserve the build output and detect archive changes."""
    package = _named_step("build", "Package Web Export")
    verify = _named_step("push", "Verify Web Export checksum")
    build = _deploy_job("build")

    assert build["outputs"]["zip_sha256"] == ("${{ steps.package.outputs.zip_sha256 }}")
    assert package["id"] == "package"
    assert verify["env"]["ZIP_SHA256"] == "${{ needs.build.outputs.zip_sha256 }}"

    source = tmp_path / "export with spaces.zip"
    source.write_bytes(b"built game")
    output = tmp_path / "output.txt"
    assert (
        _run_step(
            package["run"],
            tmp_path,
            ARCHIVE_FILE=str(source),
            VERSION=version,
            GITHUB_OUTPUT=str(output),
        )
        == 0
    )
    digest = hashlib.sha256(b"built game").hexdigest()
    assert output.read_text(encoding="utf-8") == f"zip_sha256={digest}\n"
    artifact = tmp_path / "web-export"
    archive = artifact / "Web.zip"
    assert archive.read_bytes() == source.read_bytes()
    assert (artifact / "version.txt").read_bytes() == f"{version}\n".encode("utf-8")

    for checksum, expected in ((digest, 0), ("0" * 64, 1), ("", 1)):
        assert _run_step(verify["run"], tmp_path, ZIP_SHA256=checksum) == expected

    archive.write_bytes(b"other game")
    assert _run_step(verify["run"], tmp_path, ZIP_SHA256=digest) != 0
    archive.unlink()
    assert _run_step(verify["run"], tmp_path, ZIP_SHA256=digest) != 0


def test_package_missing_archive_does_not_publish_checksum(tmp_path: Path) -> None:
    """A missing export fails the build handoff before emitting a checksum."""
    package = _named_step("build", "Package Web Export")
    output = tmp_path / "output.txt"
    output.touch()

    assert (
        _run_step(
            package["run"],
            tmp_path,
            ARCHIVE_FILE=str(tmp_path / "missing.zip"),
            VERSION="v1.2.3",
            GITHUB_OUTPUT=str(output),
        )
        != 0
    )
    assert output.read_bytes() == b""


def test_push_uses_version_file() -> None:
    """The version travels in the artifact; the push job never reads the input."""
    package = _named_step("build", "Package Web Export")
    upload = _named_step("build", "Upload Web Export")
    download = _named_step("push", "Download Web Export")
    run = _named_step("push", "Deploy to itch.io with Butler")["run"]
    push = _deploy_job("push")
    build_steps = _deploy_job("build")["steps"]

    assert build_steps.index(package) < build_steps.index(upload)
    assert upload["uses"].split("@")[0] == "actions/upload-artifact"
    assert package["env"]["VERSION"] == "${{ inputs.version }}"
    assert "web-export/version.txt" in package["run"]
    assert upload["with"]["name"] == download["with"]["name"] == "web-export"
    assert upload["with"]["path"] == "web-export/"
    assert download["with"]["path"] == "web-export"
    assert upload["with"]["retention-days"] == 1
    assert upload["with"]["if-no-files-found"] == "error"
    assert "--userversion-file web-export/version.txt" in run
    assert "--userversion " not in run
    assert "inputs.version" not in yaml.dump(push)


@pytest.mark.parametrize(
    ("content", "valid"),
    [
        (b"v1.2.3\n", True),
        (b"staging-abcdef0\n", True),
        (b"staging-" + b"a" * 40 + b"\n", True),
        (b"staging-" + b"a" * 41 + b"\n", False),
        (None, False),
        (b"", False),
        (b"v1.2.3", False),
        (b"v1.2.3\n\n", False),
        (b"v1.2.3\nextra\n", False),
        (b"v1.2.3\r\n", False),
        (b"\xef\xbb\xbfv1.2.3\n", False),
        (b'v1.0"; echo x\n', False),
        (b"v1.2\x00.3\n", False),
        (b"v1.2.3\x00\n", False),
    ],
)
def test_version_file_is_checked_before_push(
    tmp_path: Path, content: bytes | None, valid: bool
) -> None:
    """The downloaded version file must contain one well-formed line."""
    check = _named_step("push", "Validate version file")
    (tmp_path / "web-export").mkdir()
    if content is not None:
        (tmp_path / "web-export" / "version.txt").write_bytes(content)

    assert (_run_step(check["run"], tmp_path) == 0) is valid


def test_push_requires_artifact_checks_before_running_butler() -> None:
    """Both checks must succeed after download and before Butler can run."""
    steps = _deploy_job("push")["steps"]
    download = _named_step("push", "Download Web Export")
    checksum = _named_step("push", "Verify Web Export checksum")
    version = _named_step("push", "Validate version file")
    setup = _named_step("push", "Setup Butler Execution Environment")
    deploy = _named_step("push", "Deploy to itch.io with Butler")

    for check in (checksum, version):
        assert steps.index(download) < steps.index(check) < steps.index(setup)
    assert steps.index(setup) < steps.index(deploy)
    for step in (download, checksum, version, deploy):
        assert "if" not in step
        assert step.get("continue-on-error", False) is False


@pytest.mark.parametrize(
    ("key", "butler_status", "expected_status"),
    [("test-key", 0, 0), ("test-key", 7, 7), ("", 0, 1)],
    ids=["push-succeeds", "push-fails", "key-is-empty"],
)
def test_butler_push_uses_artifact_files(
    tmp_path: Path, key: str, butler_status: int, expected_status: int
) -> None:
    """Exercise the push command with a local stand-in for Butler."""
    deploy = _named_step("push", "Deploy to itch.io with Butler")
    arguments = tmp_path / "butler-arguments"
    target = "test-account/test-game:web"
    fake_butler = """
butler() {
    printf '%s\\n' "$@" > "$BUTLER_ARGUMENTS"
    return "$BUTLER_STATUS"
}
"""

    assert (
        _run_step(
            fake_butler + deploy["run"],
            tmp_path,
            BUTLER_API_KEY=key,
            BUTLER_ARGUMENTS=str(arguments),
            BUTLER_STATUS=str(butler_status),
            DEPLOY_ENV="itch-staging",
            ITCH_TARGET=target,
        )
        == expected_status
    )
    if key:
        assert arguments.read_text(encoding="utf-8").splitlines() == [
            "push",
            "web-export/Web.zip",
            target,
            "--userversion-file",
            "web-export/version.txt",
        ]
    else:
        assert not arguments.exists()


def test_push_step_limits_fit_inside_the_job_limit() -> None:
    """A slow step fails on its own limit, not on the job's."""
    push = _deploy_job("push")
    step_limits = [step.get("timeout-minutes", 0) for step in push["steps"]]

    assert sum(step_limits) < push["timeout-minutes"]
