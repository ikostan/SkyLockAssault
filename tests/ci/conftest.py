# Copyright (C) 2025 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/conftest.py
"""CI-specific pytest configuration and browser launch arguments."""

import os
import tempfile
from collections.abc import Iterator
from types import ModuleType

import pytest
from playwright.sync_api import Browser, Page

# Imported so that pytest finds the fixtures
from tests.ci.docs_bot_helpers import (  # noqa: F401  # pylint: disable=unused-import
    docs,
    scripts_tree,
    sleeps,
    validator,
)
from tests.ci.loading_machine_helpers import load_generator, machine_part
from tests.ci.shell_helpers import ENGINE_STUB, SHELL_PATH, SHELL_URL
from tests.test_utils import ARTIFACTS_DIR, PROJECT_ROOT


@pytest.fixture(scope="session")
def browser_type_launch_args():
    """Configures Playwright Chromium flags to prevent memory leaks

    and container OOM errors.
    """
    return {
        "args": [
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--js-flags=--max-old-space-size=2048",
        ]
    }


@pytest.fixture
def repo_tmp():
    """Creates an isolated temporary directory INSIDE artifacts/.

    Yields a relative POSIX path (e.g. 'artifacts/tmp_xyz') so WSL bash can easily
    digest it without encountering Windows absolute path translation errors while
    keeping the project root pristine.
    """
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ARTIFACTS_DIR) as tmpdir:
        rel_path = os.path.relpath(tmpdir, PROJECT_ROOT).replace("\\", "/")
        yield rel_path


# ---------------------------------------------------------------- web shells


@pytest.fixture(name="exported_shell", scope="module")
def fixture_exported_shell(request: pytest.FixtureRequest) -> str:
    """Supply the two template substitutions needed by the inline script."""
    shell_path = getattr(request, "param", SHELL_PATH)
    return (
        shell_path.read_text(encoding="utf-8")
        .replace("$GODOT_URL", "index.js")
        .replace("$GODOT_CONFIG", '{"executable": "index", "args": ["--example"]}')
    )


@pytest.fixture(name="shell_page")
def fixture_shell_page(
    browser_instance: Browser, exported_shell: str
) -> Iterator[Page]:
    """Serve both shell resources through Playwright without a server or WASM."""
    with browser_instance.new_context() as context:
        page = context.new_page()
        page.route(
            SHELL_URL,
            lambda route: route.fulfill(content_type="text/html", body=exported_shell),
        )
        page.route(
            "https://shell.test/index.js",
            lambda route: route.fulfill(
                content_type="application/javascript", body=ENGINE_STUB
            ),
        )
        yield page


# --------------------------------------------------------- loading-screen machine


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    """The loading-screen machine generator script, imported as a module (#1382)."""
    return load_generator()


@pytest.fixture(scope="module")
def pump_part() -> ModuleType:
    """The machine's pump module (#1383)."""
    return machine_part("pump")


@pytest.fixture(scope="module")
def conveyor_part() -> ModuleType:
    """The machine's conveyor module (#1384)."""
    return machine_part("conveyor")


@pytest.fixture(scope="module")
def tear_part() -> ModuleType:
    """The machine's oil tear module (#1385)."""
    return machine_part("tear")


@pytest.fixture(scope="module")
def railway_part() -> ModuleType:
    """The machine's carts, rails, tunnels and shutters, drawn (#1390)."""
    return machine_part("railway")


@pytest.fixture(scope="module")
def railway_timing() -> ModuleType:
    """Where the carts and tunnels stand and when they move (#1390)."""
    return machine_part("railway_timing")


@pytest.fixture(scope="module")
def crates_part() -> ModuleType:
    """The machine's hopper, gate and crates (#1392)."""
    return machine_part("crates")


@pytest.fixture(scope="module")
def spit_part() -> ModuleType:
    """Godot's jaw and the crates he spits into the hopper (#1386)."""
    return machine_part("spit")
