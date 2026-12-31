# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_deploy_workflows.py

"""Structural tests for the itch.io production and staging deploy workflows."""

import hashlib
import os
import re
import subprocess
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
    """Staging deploys only on manual dispatch, with read-only permissions."""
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
        for step in job["steps"]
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
    """Every deploy action is pinned to a full commit SHA."""
    jobs = _load_workflow("deploy_to_itch.yml")["jobs"]
    uses = [
        step["uses"] for job in jobs.values() for step in job["steps"] if "uses" in step
    ]
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", ref), ref


def test_deploy_values_reach_shell_through_env_only() -> None:
    """Expressions cannot be interpreted as shell source."""
    for job in _load_workflow("deploy_to_itch.yml")["jobs"].values():
        for step in job["steps"]:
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

    assert sorted(jobs) == ["build", "push"]
    assert jobs["push"]["needs"] == ["build"]
    assert "if" not in jobs["push"]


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


def test_push_verifies_artifact_hash(tmp_path: Path) -> None:
    """The zip must match the build job's checksum before Butler runs."""
    package = _named_step("build", "Package Web Export")
    verify = _named_step("push", "Verify Web Export checksum")
    build = _deploy_job("build")
    steps = _deploy_job("push")["steps"]

    assert build["outputs"]["zip_sha256"] == ("${{ steps.package.outputs.zip_sha256 }}")
    assert package["id"] == "package"
    assert verify["env"]["ZIP_SHA256"] == "${{ needs.build.outputs.zip_sha256 }}"
    assert "if" not in verify
    assert steps.index(verify) < steps.index(
        _named_step("push", "Deploy to itch.io with Butler")
    )

    source = tmp_path / "source.zip"
    source.write_bytes(b"built game")
    output = tmp_path / "output.txt"
    assert (
        _run_step(
            package["run"],
            tmp_path,
            ARCHIVE_FILE=str(source),
            VERSION="v1.2.3",
            GITHUB_OUTPUT=str(output),
        )
        == 0
    )
    digest = hashlib.sha256(b"built game").hexdigest()
    assert output.read_text(encoding="utf-8") == f"zip_sha256={digest}\n"

    for checksum, expected in ((digest, 0), ("0" * 64, 1), ("", 1)):
        assert _run_step(verify["run"], tmp_path, ZIP_SHA256=checksum) == expected


def test_push_uses_version_file() -> None:
    """The version travels in the artifact; the push job never reads the input."""
    package = _named_step("build", "Package Web Export")
    upload = _named_step("build", "Upload Web Export")
    download = _named_step("push", "Download Web Export")
    run = _named_step("push", "Deploy to itch.io with Butler")["run"]
    push = _deploy_job("push")

    assert package["env"]["VERSION"] == "${{ inputs.version }}"
    assert "web-export/version.txt" in package["run"]
    assert upload["with"]["name"] == download["with"]["name"] == "web-export"
    assert upload["with"]["path"] == "web-export/"
    assert download["with"]["path"] == "web-export"
    assert upload["with"]["retention-days"] == 1
    assert "--userversion-file web-export/version.txt" in run
    assert "--userversion " not in run
    assert "inputs.version" not in yaml.dump(push)


@pytest.mark.parametrize(
    ("content", "valid"),
    [
        (b"v1.2.3\n", True),
        (b"staging-abcdef0\n", True),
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
    tmp_path: Path, content: bytes, valid: bool
) -> None:
    """Only one well-formed version line reaches Butler."""
    check = _named_step("push", "Validate version file")
    steps = _deploy_job("push")["steps"]
    (tmp_path / "web-export").mkdir()
    (tmp_path / "web-export" / "version.txt").write_bytes(content)

    assert steps.index(check) < steps.index(
        _named_step("push", "Deploy to itch.io with Butler")
    )
    assert (_run_step(check["run"], tmp_path) == 0) is valid


def test_push_step_limits_fit_inside_the_job_limit() -> None:
    """A slow step fails on its own limit, not on the job's."""
    push = _deploy_job("push")
    step_limits = [step.get("timeout-minutes", 0) for step in push["steps"]]

    assert sum(step_limits) < push["timeout-minutes"]
