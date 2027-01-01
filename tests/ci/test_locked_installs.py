# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_locked_installs.py
"""Every Python install checks exact file hashes (#1595)."""

import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github/workflows"
LOCKS = (
    "requirements.txt",
    ".github/scripts/requirements-docs.txt",
    ".github/scripts/requirements-lint.txt",
)
# pip takes options, some with a value, before the word "install"
PIP_INSTALL = re.compile(
    r"\bpip3?(?:\s+-\S+(?:\s+(?!install\b)[^-\s]\S*)?)*\s+install\b"
)
PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)")
HASH = re.compile(r"\s--hash=sha256:[0-9a-f]{64}(?!\S)")


def _commands(script: str) -> list[str]:
    """Split a shell script into commands, joining continued lines."""
    joined = re.sub(r"\\\n\s*", " ", script)
    lines = [line.strip() for line in joined.splitlines()]
    return [
        part.strip()
        for line in lines
        if not line.startswith("#")
        for part in re.split(r"&&|\|\||;", line)
    ]


def _has_hash(line: str) -> bool:
    """Check for a hash that pip reads, so not one inside a comment."""
    return bool(HASH.search(line.split("#", 1)[0]))


def _pins(path: Path) -> dict[str, set[str]]:
    """Return normalized package names and pinned versions from a file."""
    versions: dict[str, set[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if match := PIN.match(line):
            name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
            versions.setdefault(name, set()).add(match.group(2))
    return versions


def _clashes(locks: list[dict[str, set[str]]]) -> list[str]:
    """Return packages that two lists pin to different versions."""
    seen: dict[str, set[str]] = {}
    clashes = set()
    for lock in locks:
        for name, versions in lock.items():
            if seen.setdefault(name, versions) != versions:
                clashes.add(name)
    return sorted(clashes)


def _pip_installs() -> list[tuple[str, str]]:
    """Return ``(where, command)`` for every pip install in CI and Docker."""
    found = []
    for path in sorted(WORKFLOW_DIR.glob("*.y*ml")):
        jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
        for job_id, job in jobs.items():
            for step in job.get("steps", []):
                found += [
                    (f"{path.name}:{job_id}", command)
                    for command in _commands(step.get("run", ""))
                    if PIP_INSTALL.search(command)
                ]
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    found += [
        ("Dockerfile", command.removeprefix("RUN "))
        for command in _commands(dockerfile)
        if PIP_INSTALL.search(command)
    ]
    return found


def _is_locked(command: str) -> bool:
    """Check that a pip install takes only hashed requirement files."""
    match = PIP_INSTALL.search(command)
    if not match:
        return False
    words = command[match.end() :].split()
    if "--require-hashes" not in words or "--upgrade" in words or "-U" in words:
        return False
    files = [words[i + 1] for i, word in enumerate(words[:-1]) if word == "-r"]
    # Anything that isn't a flag, a flag's value or a listed file is a package name
    takes_value = {"-r", "--progress-bar", "--timeout", "--retries"}
    loose = [
        word
        for i, word in enumerate(words)
        if not word.startswith("-") and (i == 0 or words[i - 1] not in takes_value)
    ]
    # The Dockerfile copies each list to /tmp under the same file name
    allowed = {*LOCKS, *(f"/tmp/{Path(lock).name}" for lock in LOCKS)}
    return bool(files) and not loose and all(f in allowed for f in files)


def test_the_search_finds_the_known_installs() -> None:
    """An empty search would make the check below pass for nothing."""
    places = {where.split(":")[0] for where, _ in _pip_installs()}
    assert places >= {
        "Dockerfile",
        "benchmark.yml",
        "bi_weekly_gd_docstrings.yml",
        "browser_test.yml",
        "gdlint.yml",
        "lint_test_on_pull.yml",
        "test_ci_scripts.yml",
        "yamllint.yml",
    }


def test_every_pip_install_is_locked() -> None:
    """No workflow or Dockerfile step installs anything without a hash."""
    unlocked = [pair for pair in _pip_installs() if not _is_locked(pair[1])]
    assert not unlocked, unlocked


@pytest.mark.parametrize(
    "command",
    (
        "pip install pytest",
        "pip install -r requirements.txt",
        "pip install --require-hashes -r requirements.txt pytest",
        "pip install --require-hashes -r other.txt",
        "pip install --require-hashes -r /elsewhere/requirements.txt",
        "python -m pip install --upgrade pip",
        "pip3 install --require-hashes --upgrade -r requirements.txt",
        "uv pip install pytest",
    ),
)
def test_lock_check_rejects_loose_installs(command: str) -> None:
    """The check above catches each way an install could go unchecked."""
    assert not _is_locked(command)


@pytest.mark.parametrize(
    "command",
    (
        "pip install pytest",
        "python -m pip --disable-pip-version-check install pytest",
        "pip3 -q --timeout 5 install pytest",
    ),
)
def test_search_sees_options_before_install(command: str) -> None:
    """An install the search misses is never checked."""
    assert PIP_INSTALL.search(command)


def test_an_added_dockerfile_install_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unhashed install with a pip option is found and rejected."""
    added = "python -m pip --disable-pip-version-check install pytest"
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    (tmp_path / "Dockerfile").write_text(
        f"{dockerfile}\nRUN {added}\n", encoding="utf-8"
    )
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)

    assert ("Dockerfile", added) in _pip_installs()
    assert not _is_locked(added)


@pytest.mark.parametrize("lock", LOCKS)
def test_every_locked_package_has_a_hash(lock: str) -> None:
    """pip refuses a hashed install as soon as one package has none."""
    joined = re.sub(r"\\\n\s*", " ", (ROOT / lock).read_text(encoding="utf-8"))
    pins = [line for line in joined.splitlines() if PIN.match(line)]
    assert pins
    assert all(map(_has_hash, pins))


def test_hash_check_ignores_comments() -> None:
    """pip drops comments, so a hash written there protects nothing."""
    digest = "--hash=sha256:" + "a" * 64
    assert _has_hash(f"six==1.17.0 {digest}")
    assert not _has_hash(f"six==1.17.0  # {digest}")


def test_shared_packages_have_one_version() -> None:
    """Installed in turn, the later list would swap the earlier version."""
    clashes = _clashes([_pins(ROOT / lock) for lock in LOCKS])
    assert not clashes, f"Update these in every lock: {clashes}"


def test_version_clash_is_reported() -> None:
    """The check above catches a package updated in only one list."""
    old, new = {"idna": {"1.0"}}, {"idna": {"2.0"}}
    assert _clashes([old, new]) == ["idna"]
    assert _clashes([old, {"six": {"2.0"}}, old]) == []


@pytest.mark.parametrize("lock", LOCKS)
def test_lock_header_keeps_the_compile_options(lock: str) -> None:
    """Dependabot reads these options back when it regenerates the file."""
    name = Path(lock).name
    command = (
        "#    uv pip compile --universal --python-version 3.12 --generate-hashes "
        f"--output-file {name} {name.removesuffix('.txt')}.in"
    )
    assert command in (ROOT / lock).read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("lock", LOCKS)
def test_lock_matches_its_input_file(lock: str) -> None:
    """A version changed by hand in the .in file needs a regenerated lock."""

    wanted = _pins((ROOT / lock).with_suffix(".in"))
    locked = _pins(ROOT / lock)
    assert wanted
    assert {name: locked.get(name) for name in wanted} == wanted
