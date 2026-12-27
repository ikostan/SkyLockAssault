# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_benchmark_pck_size.py
"""Tests for the web ``.pck`` size in the CI benchmark (#649).

``run_web.py`` records the size of ``index.pck`` as ``pck_bytes`` and
``compare.py`` judges it: more than 1 MB over the baseline only warns.
"""

import contextlib
import csv
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_DIR = PROJECT_ROOT / "test/benchmark"

BASE_SIZE = 31_000_000.0
LABEL = "Web .pck size (bytes)"
# One count metric, which --update needs in the baseline.
COUNTS = {"saves": 1.0}


def _load(module_name: str, file_name: str):
    """
    Load a benchmark script as a module (test/benchmark is not a package).

    Args:
        module_name: Name to register the module under.
        file_name: The script's file name in ``test/benchmark/``.

    Returns:
        module: The loaded module.
    """
    spec = importlib.util.spec_from_file_location(
        module_name, BENCHMARK_DIR / file_name
    )
    module = importlib.util.module_from_spec(spec)
    # Dataclasses look their module up in sys.modules while being created.
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def compare():
    """Load compare.py."""
    yield _load("bench_compare_pck", "compare.py")
    sys.modules.pop("bench_compare_pck", None)


@pytest.fixture(scope="module")
def web():
    """Load run_web.py."""
    yield _load("bench_run_web_pck", "run_web.py")
    sys.modules.pop("bench_run_web_pck", None)


def _write_runs(path: Path, metrics: dict) -> Path:
    """
    Write a one-run runs.csv.

    Args:
        path: Where to write it.
        metrics: Column name mapped to value.

    Returns:
        Path: The written file.
    """
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics))
        writer.writeheader()
        writer.writerow(metrics)
    return path


def _write_baseline(path: Path, metrics: dict) -> Path:
    """
    Write a version 1 baseline file.

    Args:
        path: Where to write it.
        metrics: Metric name mapped to baseline value.

    Returns:
        Path: The written file.
    """
    path.write_text(json.dumps({"version": 1, "metrics": metrics}), encoding="utf-8")
    return path


def _size_row(report: str) -> str:
    """
    Return the report's table row for the .pck size.

    Args:
        report: The Markdown report.

    Returns:
        str: The row, or an empty string if the size is not listed.
    """
    return next((line for line in report.splitlines() if LABEL in line), "")


@pytest.mark.parametrize(
    ("now", "icon"),
    [
        (BASE_SIZE, "✅"),
        (BASE_SIZE + 999_999, "✅"),
        (BASE_SIZE + 1_000_000, "✅"),
        (BASE_SIZE + 1_000_001, "⚠️"),
        (BASE_SIZE - 1_000_000, "✅"),
        (BASE_SIZE - 1_000_001, "🟢"),
    ],
)
def test_size_change_only_warns_past_one_megabyte(compare, tmp_path, capsys, now, icon):
    """Only a jump of more than 1 MB changes the status, and the job stays green."""
    results = _write_runs(tmp_path / "runs.csv", {**COUNTS, "pck_bytes": now})
    baseline = _write_baseline(
        tmp_path / "web.json", {**COUNTS, "pck_bytes": BASE_SIZE}
    )
    argv = ["--results", str(results), "--baseline", str(baseline)]
    assert compare.main([*argv, "--profile", "web"]) == 0
    row = _size_row(capsys.readouterr().out)
    assert row.startswith(f"| {icon} | {LABEL} | timing |"), row


def test_results_without_the_size_are_skipped(compare, tmp_path, capsys):
    """Desktop results have no pck_bytes column, so the table has no size row."""
    results = _write_runs(tmp_path / "runs.csv", COUNTS)
    baseline = _write_baseline(
        tmp_path / "desktop.json", {**COUNTS, "pck_bytes": BASE_SIZE}
    )
    argv = ["--results", str(results), "--baseline", str(baseline)]
    assert compare.main([*argv, "--profile", "desktop"]) == 0
    assert not _size_row(capsys.readouterr().out)


def test_first_run_records_the_size_for_the_next(compare, tmp_path, capsys):
    """With no size in the baseline it shows as new, then the history holds it."""
    results = _write_runs(tmp_path / "runs.csv", {**COUNTS, "pck_bytes": BASE_SIZE})
    baseline = _write_baseline(tmp_path / "web.json", COUNTS)
    updated = tmp_path / "updated.json"
    argv = ["--results", str(results), "--profile", "web"]
    update = ["--baseline", str(baseline), "--update", str(updated), "--run-id", "1"]
    assert compare.main([*argv, *update]) == 0
    assert _size_row(capsys.readouterr().out).startswith("| 🆕 |")

    _write_runs(results, {**COUNTS, "pck_bytes": BASE_SIZE + 2_000_000})
    assert compare.main([*argv, "--baseline", str(updated)]) == 0
    row = _size_row(capsys.readouterr().out)
    assert row.startswith("| ⚠️ |"), row
    assert "31,000,000" in row


def test_pck_warning_uses_recent_history_median(compare, tmp_path, capsys):
    """Use the last five runs and ignore pre-tracking rows within that window."""
    baseline = tmp_path / "web.json"
    baseline.write_text(
        json.dumps(
            {
                "version": 2,
                "baseline": {**COUNTS, "pck_bytes": 50_000_000},
                "history": [
                    {"metrics": {"pck_bytes": 100_000_000}},
                    {"metrics": COUNTS},
                    {"metrics": {"pck_bytes": 28_000_000}},
                    {"metrics": {"pck_bytes": 30_000_000}},
                    {"metrics": {"pck_bytes": 32_000_000}},
                    {"metrics": {"pck_bytes": 80_000_000}},
                ],
            }
        ),
        encoding="utf-8",
    )
    results = _write_runs(tmp_path / "runs.csv", {**COUNTS, "pck_bytes": 32_000_001})

    argv = ["--results", str(results), "--baseline", str(baseline), "--profile", "web"]
    assert compare.main(argv) == 0
    row = _size_row(capsys.readouterr().out)
    assert row.startswith(f"| ⚠️ | {LABEL} | timing | 31,000,000 |"), row


def test_medians_without_the_size_leave_the_row_out(web, tmp_path):
    """Desktop runs have no pck_bytes, so their medians.md does not list it."""
    web.write_reports(tmp_path, [{"saves": 1.0}], 0, "fresh")
    assert LABEL not in (tmp_path / "medians.md").read_text(encoding="utf-8")


def _fake_playwright():
    """
    Stand in for ``sync_playwright()``, so no browser is launched.

    Returns:
        contextlib.nullcontext: A context manager yielding a fake Playwright.
    """
    browser = SimpleNamespace(
        browser_type=SimpleNamespace(name="chromium"),
        version="0",
        close=lambda: None,
    )
    chromium = SimpleNamespace(launch=lambda **_kwargs: browser)
    return contextlib.nullcontext(SimpleNamespace(chromium=chromium))


def _write_build(build_dir: Path, pck_size: int) -> None:
    """
    Write a minimal web build folder.

    Args:
        build_dir: The build folder.
        pck_size: Size of ``index.pck`` in bytes.
    """
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "index.html").write_text("", encoding="utf-8")
    (build_dir / "index.pck").write_bytes(b"\0" * pck_size)


def _fake_run(web, monkeypatch) -> None:
    """
    Replace the server, the browser and the game run with stand-ins.

    Args:
        web: The run_web module.
        monkeypatch: pytest's monkeypatch fixture.
    """
    monkeypatch.setattr(web, "serve", lambda _build: contextlib.nullcontext("url"))
    monkeypatch.setattr(web, "sync_playwright", _fake_playwright)
    monkeypatch.setattr(web, "run_once", lambda *_args: (True, "valid"))
    monkeypatch.setattr(web, "collect_metrics", lambda _run_dir: {"saves": 1.0})


@pytest.mark.parametrize("no_export", [False, True])
def test_pck_bytes_matches_the_file_size(web, monkeypatch, tmp_path, no_export):
    """Every run records the size of index.pck, exported now or reused."""
    build_dir, out = tmp_path / "build", tmp_path / "out"
    argv = ["run_web.py", "--build", str(build_dir), "--out", str(out), "--runs", "2"]
    if no_export:
        _write_build(build_dir, 1234)
        argv.append("--no-export")
    else:
        argv += ["--godot", "godot"]
        monkeypatch.setattr(web.shutil, "which", lambda name: name)

        def fake_export(_godot, folder, _out):
            """Write the build that an export would."""
            _write_build(folder, 1234)
            return True

        monkeypatch.setattr(web, "export_build", fake_export)
    _fake_run(web, monkeypatch)
    monkeypatch.setattr(sys, "argv", argv)

    assert web.main() == 0
    with (out / "runs.csv").open(newline="", encoding="utf-8") as handle:
        sizes = [float(row["pck_bytes"]) for row in csv.DictReader(handle)]
    assert sizes == [1234.0, 1234.0]
    medians = (out / "medians.md").read_text(encoding="utf-8")
    assert f"| {LABEL} | 1,234 | 1,234 | 1,234 |" in medians


@pytest.mark.parametrize(
    ("filename", "as_directory"),
    [
        pytest.param("index.html", False, id="missing-html"),
        pytest.param("index.pck", False, id="missing-pck"),
        pytest.param("index.pck", True, id="pck-is-directory"),
    ],
)
def test_incomplete_build_is_rejected_before_serving(
    web, monkeypatch, tmp_path, capsys, filename, as_directory
):
    """A reused build needs both files before the server can start."""
    build_dir = tmp_path / "build"
    _write_build(build_dir, 1)
    (build_dir / filename).unlink()
    if as_directory:
        (build_dir / filename).mkdir()
    argv = ["run_web.py", "--no-export", "--build", str(build_dir)]
    monkeypatch.setattr(sys, "argv", [*argv, "--out", str(tmp_path / "out")])
    monkeypatch.setattr(
        web, "serve", lambda _: pytest.fail("incomplete build was served")
    )

    assert web.main() == 1
    assert "No web build" in capsys.readouterr().out


def test_partial_run_reports_size_for_valid_rows_only(web, monkeypatch, tmp_path):
    """An invalid run still fails the benchmark, but valid rows keep their size."""
    build_dir, out = tmp_path / "build", tmp_path / "out"
    _write_build(build_dir, 17)
    (build_dir / "index.wasm").write_bytes(b"x" * 128)
    _fake_run(web, monkeypatch)
    outcomes = iter([(True, "valid"), (False, "invalid"), (True, "valid")])

    def fake_run_once(*_args):
        """Return the next simulated benchmark outcome."""
        try:
            return next(outcomes)
        except StopIteration:
            return pytest.fail("benchmark ran more than three times")

    monkeypatch.setattr(web, "run_once", fake_run_once)
    monkeypatch.setattr(
        web, "collect_metrics", lambda run_dir: {"run": run_dir.name, "saves": 1.0}
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_web.py",
            "--no-export",
            "--build",
            str(build_dir),
            "--out",
            str(out),
            "--runs",
            "3",
            "--keep-going",
        ],
    )

    assert web.main() == 1
    with (out / "runs.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [(row["run"], float(row["pck_bytes"])) for row in rows] == [
        ("run_1", 17.0),
        ("run_3", 17.0),
    ]
