# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Tests for the index.js patch applied to Godot web exports (#1239)."""

import configparser
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ".github/scripts/patch_index_js.sh"

PROXY = 'Module[handler]=(...args)=>{postMessage({cmd:"callHandler",handler,args})}'
GUARDED = f'if (["print","printErr"].includes(handler)) {{ {PROXY} }}'
UNPATCHED_JS = f"var a=1;for(const handler of knownHandlers){{{PROXY}}}var b=2;\n"
PATCHED_JS = UNPATCHED_JS.replace(PROXY, GUARDED)
OTHER_JS = "var a=1;var b=2;\n"

# (file that calls the script, folder it passes, export preset of that folder)
CALLERS = (
    (".github/workflows/browser_test.yml", "export/web_thread_off", "Web_thread_off"),
    (".github/workflows/browser_test.yml", "export/web_test", "Web_test"),
    (".github/workflows/codeql.yml", "export/web", "Web"),
    (".github/workflows/deploy_to_itch.yml", "$ARCHIVE_DIR/patched_build", "Web"),
    ("workspace/test_injection.sh", "export/web", "Web"),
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


def _commands(path: str) -> str:
    """Return a file's text without comment lines, continued lines joined."""
    text = (ROOT / path).read_text(encoding="utf-8")
    text = re.sub(r"(?m)^[ \t]*#.*$", "", text)
    return re.sub(r"\s*\\\n\s*", " ", text)


def _calls(text: str, call: str) -> bool:
    """Tell whether text holds the call with the mode as a whole word."""
    return re.search(re.escape(call) + r"(?![\w-])", text) is not None


def _thread_mode(preset: str) -> str:
    """Return the mode that matches a preset in export_presets.cfg."""
    presets = configparser.ConfigParser(interpolation=None)
    presets.read(ROOT / "export_presets.cfg", encoding="utf-8")
    for section in presets.sections():
        if presets[section].get("name", "").strip('"') == preset:
            options = presets[f"{section}.options"]
            threads = options["variant/thread_support"] == "true"
            return "threaded" if threads else "nothreads"
    raise AssertionError(f"no export preset named {preset!r}")


@pytest.mark.parametrize(("path", "web_dir", "preset"), CALLERS)
def test_caller_passes_the_preset_thread_mode(
    path: str, web_dir: str, preset: str
) -> None:
    """Each caller's mode follows the thread support of the preset it exports."""
    call = f'patch_index_js.sh "{web_dir}" {_thread_mode(preset)}'

    assert _calls(_commands(path), call)


@pytest.mark.parametrize(
    ("text", "expected"),
    (
        ('bash patch_index_js.sh "export/web" threaded', True),
        ('bash patch_index_js.sh "export/web" threaded; ls', True),
        ('bash patch_index_js.sh "export/web" threaded-old', False),
        ('bash patch_index_js.sh "export/web" threadedx', False),
    ),
)
def test_caller_check_needs_the_whole_mode(text: str, expected: bool) -> None:
    """A longer mode, which the script rejects, does not pass the check."""
    assert _calls(text, 'patch_index_js.sh "export/web" threaded') is expected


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
