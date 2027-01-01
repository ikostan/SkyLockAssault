# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Regression tests for the repository's Dependabot configuration."""

import codecs
import json
import pathlib
import re
from collections import Counter
from typing import Any

import pytest
import yaml

CONFIG = pathlib.Path(".github/dependabot.yml")
DOCKERFILE = pathlib.Path("Dockerfile")
WORKFLOW_DIR = pathlib.Path(".github/workflows")
# The hand-written lists Dependabot's uv updater edits, per directory
PIP_MANIFESTS = {
    "/": (pathlib.Path("requirements.in"),),
    "/.github/scripts": (
        pathlib.Path(".github/scripts/requirements-docs.in"),
        pathlib.Path(".github/scripts/requirements-lint.in"),
    ),
}
INPUT_FILES = tuple(path for paths in PIP_MANIFESTS.values() for path in paths)
# The hashed lists that get installed, one per input file; the root one is first
REQUIREMENTS_FILES = tuple(path.with_suffix(".txt") for path in INPUT_FILES)
NPM_DIRECTORY = "/.github/scripts/npm"
NPM_MANIFEST = pathlib.Path(".github/scripts/npm/package.json")
NPM_LOCK = pathlib.Path(".github/scripts/npm/package-lock.json")
NPM_MANIFESTS = {NPM_DIRECTORY: NPM_MANIFEST}


def _config() -> dict[str, Any]:
    """Load the repository's Dependabot configuration."""
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def _directories(entry: dict[str, Any]) -> list[str]:
    """Return the folders one Dependabot entry covers."""
    return entry.get("directories") or [entry["directory"]]


def _dependency_is_used(ecosystem: str, dependency_name: str, directory: str) -> bool:
    """Check whether a dependency is directly used by its Dependabot entry."""
    if ecosystem == "github-actions":
        pattern = re.compile(
            rf"""^[\s-]*uses:\s*["']?{re.escape(dependency_name)}(?:/[^@\s"']+)?@""",
            re.MULTILINE,
        )
        return any(
            pattern.search(path.read_text(encoding="utf-8"))
            for path in WORKFLOW_DIR.glob("*.yml")
        )

    if ecosystem == "uv":
        normalized_name = re.sub(r"[-_.]+", "-", dependency_name).lower()
        manifest = "\n".join(
            path.read_text(encoding="utf-8") for path in PIP_MANIFESTS[directory]
        )
        for line in manifest.splitlines():
            match = re.match(r"\s*([A-Za-z0-9_.-]+)", line)
            if (
                match
                and re.sub(r"[-_.]+", "-", match.group(1)).lower() == normalized_name
            ):
                return True
        return False

    if ecosystem == "npm":
        manifest = json.loads(NPM_MANIFESTS[directory].read_text(encoding="utf-8"))
        return dependency_name in _npm_direct_dependencies(manifest)

    if ecosystem == "docker":
        image_name = dependency_name.removeprefix("library/")
        pattern = re.compile(
            rf"^\s*FROM\s+(?:--platform=\S+\s+)?"
            rf"(?:docker\.io/)?(?:library/)?{re.escape(image_name)}(?=[:@\s])",
            re.IGNORECASE,
        )
        return any(
            pattern.search(line)
            for line in DOCKERFILE.read_text(encoding="utf-8").splitlines()
        )

    return False


def test_dependabot_covers_all_ecosystems() -> None:
    """Cover Actions, both pip directories, the npm tools and the root Dockerfile."""
    entries = _config()["updates"]
    directories = {
        ecosystem: {
            directory
            for entry in entries
            if entry["package-ecosystem"] == ecosystem
            for directory in _directories(entry)
        }
        for ecosystem in ("github-actions", "pip", "uv", "npm", "docker")
    }

    assert directories == {
        "github-actions": {"/"},
        "pip": set(),  # pip's updater would recompile the locks with pip-tools
        "uv": {"/", "/.github/scripts"},
        "npm": {NPM_DIRECTORY},
        "docker": {"/"},
    }
    for path in (*INPUT_FILES, *REQUIREMENTS_FILES):
        assert path.is_file()
        path.read_text(encoding="utf-8")

    for entry in entries:
        assert entry["schedule"]["interval"] == "weekly"
        if entry["package-ecosystem"] == "uv":
            # "allow: all" broke the run: held-back packages cannot move
            assert "allow" not in entry
            assert entry["groups"]["pip-minor-patch"]["update-types"] == [
                "minor",
                "patch",
            ]


def test_every_ecosystem_has_a_cooldown() -> None:
    """Require at least seven cooldown days for every configured ecosystem."""
    for entry in _config()["updates"]:
        assert entry["cooldown"]["default-days"] >= 7


def test_each_dependabot_target_is_configured_once() -> None:
    """Catch duplicate entries that the ecosystem coverage sets would hide."""
    target_counts = Counter(
        (entry["package-ecosystem"], directory)
        for entry in _config()["updates"]
        for directory in _directories(entry)
    )
    duplicates = {target: count for target, count in target_counts.items() if count > 1}
    assert not duplicates, f"Duplicate Dependabot targets: {duplicates}"


@pytest.mark.parametrize("directory", ("/", "/.github/scripts"))
def test_pip_groups_apply_to_version_updates(directory: str) -> None:
    """Keep routine pip updates grouped separately from security updates."""
    (entry,) = (
        entry
        for entry in _config()["updates"]
        if entry["package-ecosystem"] == "uv" and directory in _directories(entry)
    )
    group = entry["groups"]["pip-minor-patch"]
    assert group.get("applies-to", "version-updates") == "version-updates"


def test_pip_folders_share_one_entry() -> None:
    """Two entries would open two pull requests for one shared package."""
    (entry,) = (
        item for item in _config()["updates"] if item["package-ecosystem"] == "uv"
    )
    assert sorted(entry["directories"]) == sorted(PIP_MANIFESTS)


def test_root_requirements_has_no_encoding_markers() -> None:
    """Keep the root manifest free of a BOM and UTF-16 NUL bytes."""
    manifest = REQUIREMENTS_FILES[0].read_bytes()
    assert not manifest.startswith(codecs.BOM_UTF8), "Unexpected UTF-8 BOM"
    assert b"\x00" not in manifest, "Unexpected NUL byte in the requirements manifest"


@pytest.mark.parametrize("directory", ("/", "/.github/scripts"))
def test_gdtoolkit_version_updates_are_ignored(directory: str) -> None:
    """Leave gdtoolkit upgrades to a person, but keep security updates."""
    (entry,) = (
        entry
        for entry in _config()["updates"]
        if entry["package-ecosystem"] == "uv" and directory in _directories(entry)
    )
    (rule,) = (
        item for item in entry["ignore"] if item["dependency-name"] == "gdtoolkit"
    )
    assert "versions" not in rule, "A versions rule would block security updates"
    assert set(rule["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
        "version-update:semver-patch",
    }


def _gdtoolkit_pins(text: str) -> list[str]:
    """Return each complete gdtoolkit version pinned outside a comment."""
    pins: list[str] = []
    for line in text.splitlines():
        code = line.split("#", 1)[0]
        pins += re.findall(r"""\bgdtoolkit==([^\s"';#]+)""", code)
    return pins


def test_gdtoolkit_pin_check_sees_every_pin_on_a_line():
    """Both pins on one line are returned, and a commented one is not."""
    text = 'pip install "gdtoolkit==4.6.0 gdtoolkit==4.5.0"  # gdtoolkit==1.0'
    assert _gdtoolkit_pins(text) == ["4.6.0", "4.5.0"]


def _pins_agree(texts: list[str]) -> bool:
    """Check that every text pins gdtoolkit once, all on the same version."""
    pins = [_gdtoolkit_pins(text) for text in texts]
    return all(len(found) == 1 for found in pins) and (
        len({found[0] for found in pins}) == 1
    )


def test_gdtoolkit_pins_match() -> None:
    """Keep gdtoolkit on one version everywhere it is pinned."""
    texts = {
        str(path): path.read_text(encoding="utf-8")
        for path in (*INPUT_FILES, *REQUIREMENTS_FILES)
    }
    assert _pins_agree(list(texts.values())), {
        path: _gdtoolkit_pins(text) for path, text in texts.items()
    }


@pytest.mark.parametrize("suffix", ("rc1", "a1", ".post1", ".dev1", "+local.1"))
def test_gdtoolkit_pin_check_sees_version_suffixes(suffix: str) -> None:
    """A suffix on any one pin counts as a mismatch."""
    plain = "gdtoolkit==4.5.0\n"
    workflow = f'          pip install "gdtoolkit==4.5.0{suffix}"\n'
    assert _pins_agree([plain, plain, plain])
    assert _gdtoolkit_pins(workflow) == [f"4.5.0{suffix}"]
    assert not _pins_agree([plain, plain, workflow])


def test_ubuntu_stays_on_24_04() -> None:
    """Ignore Ubuntu major/minor updates and pin the current image by digest."""
    try:
        docker = next(
            entry
            for entry in _config()["updates"]
            if entry["package-ecosystem"] == "docker"
        )
    except StopIteration as exc:
        raise AssertionError(
            "Docker ecosystem is missing from Dependabot configuration"
        ) from exc
    ubuntu_ignores = [
        item for item in docker.get("ignore", []) if item["dependency-name"] == "ubuntu"
    ]
    assert len(ubuntu_ignores) == 1, "Expected one Ubuntu ignore rule"
    (ubuntu_ignore,) = ubuntu_ignores
    assert "versions" not in ubuntu_ignore, "Ubuntu digest refreshes must stay eligible"
    assert set(ubuntu_ignore["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
    }

    base_images = re.findall(
        r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)",
        DOCKERFILE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert any(
        re.fullmatch(r"ubuntu:24\.04@sha256:[0-9a-f]{64}", image)
        for image in base_images
    )


def test_pip_ignore_is_checked_only_in_its_own_directory(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A package listed only in the other pip directory doesn't count."""
    root = tmp_path / "requirements.in"
    docs = tmp_path / "requirements-docs.in"
    root.write_text("root-only==1.0\n", encoding="utf-8")
    docs.write_text("docs-only==1.0\n", encoding="utf-8")
    monkeypatch.setitem(PIP_MANIFESTS, "/", (root,))
    monkeypatch.setitem(PIP_MANIFESTS, "/.github/scripts", (docs,))

    assert _dependency_is_used("uv", "root-only", "/")
    assert not _dependency_is_used("uv", "docs-only", "/")
    assert _dependency_is_used("uv", "docs-only", "/.github/scripts")
    assert not _dependency_is_used("uv", "root-only", "/.github/scripts")


def test_npm_ignore_is_checked_only_in_its_own_directory(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tool listed only in another npm directory doesn't count."""
    other = tmp_path / "package.json"
    other.write_text('{"dependencies": {"other-only": "1.0.0"}}', encoding="utf-8")
    monkeypatch.setitem(NPM_MANIFESTS, "/other", other)

    assert _dependency_is_used("npm", "other-only", "/other")
    assert not _dependency_is_used("npm", "nyc", "/other")
    assert _dependency_is_used("npm", "nyc", NPM_DIRECTORY)
    assert not _dependency_is_used("npm", "other-only", NPM_DIRECTORY)


def test_no_stale_ignores() -> None:
    """Every ignored dependency must still be directly used in its ecosystem."""
    for entry in _config()["updates"]:
        ecosystem = entry["package-ecosystem"]
        for directory in _directories(entry):
            for ignored in entry.get("ignore", []):
                name = ignored["dependency-name"]
                assert _dependency_is_used(ecosystem, name, directory), (
                    f"Ignore rule for unused {ecosystem} dependency {name!r} "
                    f"in {directory}"
                )


def _npm_direct_dependencies(data: dict[str, Any]) -> dict[str, str]:
    """Return the runtime and development dependencies of an npm manifest."""
    return {**data.get("dependencies", {}), **data.get("devDependencies", {})}


def test_npm_tools_are_pinned_to_exact_versions() -> None:
    """No ranges or tags: each tool names one version."""
    manifest = json.loads(NPM_MANIFEST.read_text(encoding="utf-8"))
    tools = _npm_direct_dependencies(manifest)
    assert set(tools) == {"markdownlint-cli2", "nyc", "v8-to-istanbul"}
    for name, version in tools.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"{name}: {version!r}"


def test_npm_lock_matches_the_manifest() -> None:
    """``npm ci`` fails when the lock file and the manifest disagree."""
    manifest = json.loads(NPM_MANIFEST.read_text(encoding="utf-8"))
    packages = json.loads(NPM_LOCK.read_text(encoding="utf-8"))["packages"]
    for key in ("dependencies", "devDependencies"):
        assert packages[""][key] == manifest[key]
    for name, version in _npm_direct_dependencies(manifest).items():
        assert packages[f"node_modules/{name}"]["version"] == version


def test_npm_lock_records_a_hash_for_every_package() -> None:
    """Every locked download comes from the npm registry and carries a hash."""
    packages = json.loads(NPM_LOCK.read_text(encoding="utf-8"))["packages"]
    locked = {path: entry for path, entry in packages.items() if path}
    assert locked, "The lock file lists no packages"
    for path, entry in locked.items():
        assert entry.get("integrity", "").startswith("sha512-"), path
        assert entry.get("resolved", "").startswith("https://registry.npmjs.org/"), path


def test_every_npm_install_uses_npm_ci() -> None:
    """``npm install`` can pick up versions that nobody reviewed."""
    files = [DOCKERFILE, *WORKFLOW_DIR.glob("*.yml")]
    offenders: list[str] = []
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            code = line.split("#", 1)[0]
            if re.search(r"\bnpm\s+(?:install|i|add)\b", code):
                offenders.append(f"{path}: {line.strip()}")
    assert not offenders, offenders
    for path in (DOCKERFILE, WORKFLOW_DIR / "browser_test.yml"):
        assert "npm ci --prefix" in path.read_text(encoding="utf-8"), path


def test_markdownlint_version_updates_are_ignored() -> None:
    """Leave markdownlint-cli2 upgrades to a person, but keep security updates."""
    entries = [
        entry for entry in _config()["updates"] if entry["package-ecosystem"] == "npm"
    ]
    assert len(entries) == 1, "Expected one npm entry"
    rules = [
        item
        for item in entries[0].get("ignore", [])
        if item["dependency-name"] == "markdownlint-cli2"
    ]
    assert len(rules) == 1, "Expected one markdownlint-cli2 ignore rule"
    (rule,) = rules
    assert "versions" not in rule, "A versions rule would block security updates"
    assert set(rule["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
        "version-update:semver-patch",
    }
