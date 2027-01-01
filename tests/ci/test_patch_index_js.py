# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Tests for the index.js patch applied to Godot web exports (#1239)."""

import configparser
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ".github/scripts/patch_index_js.sh"

PROXY = 'Module[handler]=(...args)=>{postMessage({cmd:"callHandler",handler,args})}'
GUARDED = f'if (["print","printErr"].includes(handler)) {{ {PROXY} }}'
UNPATCHED_JS = f"var a=1;for(const handler of knownHandlers){{{PROXY}}}var b=2;\n"
PATCHED_JS = UNPATCHED_JS.replace(PROXY, GUARDED)
OTHER_JS = "var a=1;var b=2;\n"

# (file that calls the script, folder it passes)
CALLERS = (
    (".github/workflows/browser_test.yml", "export/web_thread_off"),
    (".github/workflows/browser_test.yml", "export/web_test"),
    (".github/workflows/codeql.yml", "export/web"),
    (".github/workflows/deploy_to_itch.yml", "$ARCHIVE_DIR/patched_build"),
    ("workspace/test_injection.sh", "export/web"),
)


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the patch script from the project root."""
    return subprocess.run(
        ["bash", SCRIPT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _export(tmp_path: Path, content: str) -> tuple[str, Path]:
    """Write a fixture index.js and return its folder and path."""
    index_js = tmp_path / "index.js"
    index_js.write_bytes(content.encode("utf-8"))
    return tmp_path.as_posix(), index_js


def test_pattern_is_guarded(tmp_path: Path) -> None:
    """The worker proxy is wrapped so that only print and printErr pass."""
    web_dir, index_js = _export(tmp_path, UNPATCHED_JS)

    result = _run(web_dir, "threaded")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Patch applied successfully." in result.stdout
    assert index_js.read_bytes().decode("utf-8") == PATCHED_JS


def test_already_patched_file_is_left_alone(tmp_path: Path) -> None:
    """A second run changes nothing and passes."""
    web_dir, index_js = _export(tmp_path, PATCHED_JS)

    result = _run(web_dir, "threaded")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "already patched" in result.stdout
    assert index_js.read_bytes().decode("utf-8") == PATCHED_JS


def test_half_patched_file_fails(tmp_path: Path) -> None:
    """A guarded proxy does not hide a second, unguarded one on the same line."""
    content = f"{GUARDED};{PROXY};\n"
    web_dir, index_js = _export(tmp_path, content)

    result = _run(web_dir, "threaded")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "unpatched proxies" in result.stderr
    assert index_js.read_bytes().decode("utf-8") == content


@pytest.mark.parametrize(
    "content", (UNPATCHED_JS, PATCHED_JS), ids=("unpatched", "patched")
)
def test_nothreads_export_with_the_pattern_is_left_unchanged(
    tmp_path: Path, content: str
) -> None:
    """A build without threads is never rewritten, whatever index.js holds."""
    web_dir, index_js = _export(tmp_path, content)

    result = _run(web_dir, "nothreads")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "left unchanged" in result.stdout
    assert index_js.read_bytes().decode("utf-8") == content


def test_threaded_export_without_the_pattern_fails(tmp_path: Path) -> None:
    """A changed engine output must stop a threaded build, not pass silently."""
    web_dir, index_js = _export(tmp_path, OTHER_JS)

    result = _run(web_dir, "threaded")

    assert result.returncode == 1, result.stdout + result.stderr
    assert PROXY in result.stderr
    assert "Godot version" in result.stderr
    assert index_js.read_bytes().decode("utf-8") == OTHER_JS


def test_nothreads_export_without_the_pattern_passes(tmp_path: Path) -> None:
    """A build without threads has no worker proxy to patch."""
    web_dir, index_js = _export(tmp_path, OTHER_JS)

    result = _run(web_dir, "nothreads")

    assert result.returncode == 0, result.stdout + result.stderr
    assert index_js.read_bytes().decode("utf-8") == OTHER_JS


def test_missing_index_js_fails(tmp_path: Path) -> None:
    """An export folder without index.js is an error."""
    result = _run(tmp_path.as_posix(), "threaded")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "index.js not found" in result.stdout


@pytest.mark.parametrize(
    "extra_args", ((), ("",), ("thread",), ("Threaded",)), ids=repr
)
def test_missing_or_unknown_thread_mode_fails(
    tmp_path: Path, extra_args: tuple[str, ...]
) -> None:
    """The caller has to say which kind of export it built."""
    web_dir, index_js = _export(tmp_path, UNPATCHED_JS)

    result = _run(web_dir, *extra_args)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Usage:" in result.stderr
    assert index_js.read_bytes().decode("utf-8") == UNPATCHED_JS


def test_missing_arguments_fail() -> None:
    """Running the script bare prints how to call it."""
    result = _run()

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Usage:" in result.stderr


def _steps(path: str) -> list[dict[str, Any]]:
    """Return the steps of every job in a workflow."""
    workflow = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    return [step for job in workflow["jobs"].values() for step in job.get("steps", [])]


def _commands(path: str) -> str:
    """Return the shell code a file runs: no comments, continued lines joined."""
    if path.endswith(".sh"):
        text = (ROOT / path).read_text(encoding="utf-8")
    else:
        text = "\n".join(step.get("run", "") for step in _steps(path))
    text = re.sub(r"(?m)^[ \t]*#.*$", "", text)
    return re.sub(r"\s*\\\n\s*", " ", text)


def _modes(commands: str, web_dir: str) -> list[str]:
    """Return the mode of each command that patches web_dir."""
    call = rf'(?m)^[ \t]*bash \S*patch_index_js\.sh "{re.escape(web_dir)}"'
    return re.findall(call + r" ([^\s;&|]+)", commands)


def _exported_presets(path: str) -> list[str]:
    """Return the presets a file exports."""
    if path.endswith(".sh"):
        return re.findall(r'--export-(?:release|debug) "([^"]+)"', _commands(path))
    return [
        name
        for step in _steps(path)
        for name in step.get("with", {}).get("presets_to_export", "").split(",")
        if name
    ]


def _preset(name: str) -> tuple[str, bool]:
    """Return a preset's export folder and thread support."""
    presets = configparser.ConfigParser(interpolation=None)
    presets.read(ROOT / "export_presets.cfg", encoding="utf-8")
    for section in presets.sections():
        if presets[section].get("name", "").strip('"') == name:
            export_path = presets[section]["export_path"].strip('"')
            threads = presets[f"{section}.options"]["variant/thread_support"]
            return export_path.rsplit("/", 1)[0], threads == "true"
    raise AssertionError(f"no export preset named {name!r}")


def _preset_for(exported: list[str], web_dir: str) -> str:
    """Pick the exported preset whose build ends up in web_dir.

    A folder that is no preset's export folder (the unzipped deploy archive)
    is only clear when the file exports a single preset.
    """
    same_folder = [name for name in exported if _preset(name)[0] == web_dir]
    if same_folder:
        return same_folder[0]
    assert len(exported) == 1, f"cannot tell which of {exported} is in {web_dir!r}"
    return exported[0]


@pytest.mark.parametrize(("path", "web_dir"), CALLERS)
def test_caller_passes_the_preset_thread_mode(path: str, web_dir: str) -> None:
    """Each caller's mode follows the thread support of the preset it exports."""
    preset = _preset_for(_exported_presets(path), web_dir)
    expected = "threaded" if _preset(preset)[1] else "nothreads"

    assert _modes(_commands(path), web_dir) == [expected]


@pytest.mark.parametrize(
    ("line", "modes"),
    (
        ('bash patch_index_js.sh "export/web" threaded', ["threaded"]),
        ('bash patch_index_js.sh "export/web" threaded; ls', ["threaded"]),
        ('bash patch_index_js.sh "export/web" threaded-old', ["threaded-old"]),
        ('bash patch_index_js.sh "export/web" threadedx', ["threadedx"]),
        ('# bash patch_index_js.sh "export/web" threaded', []),
        ("echo 'bash patch_index_js.sh \"export/web\" threaded'", []),
    ),
)
def test_caller_check_reads_the_whole_mode_of_real_commands(
    line: str, modes: list[str]
) -> None:
    """A longer mode is not cut short, and quoted or commented calls do not count."""
    assert _modes(line, "export/web") == modes


def test_preset_follows_what_the_file_exports() -> None:
    """Exporting another preset changes the expected mode, even in the same folder."""
    assert _preset_for(["Web_thread_off"], "export/web") == "Web_thread_off"


def test_every_caller_is_checked() -> None:
    """A new call of the script has to be added to CALLERS."""
    files = [
        *(ROOT / ".github" / "workflows").glob("*.yml"),
        *(ROOT / "workspace").glob("*.sh"),
    ]
    calls = sum(
        len(re.findall(r"bash \S*patch_index_js\.sh", path.read_text("utf-8")))
        for path in files
    )

    assert calls == len(CALLERS)
