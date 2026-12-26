# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/storage_warning_test.py
"""
Blocked Browser Storage Warning Test (Playwright)
=================================================

Overview
--------
Verifies that the main menu logs the storage warning (#650) when the browser
blocks the game's storage, and stays silent when storage works.

Storage is blocked by making ``indexedDB.open`` throw before the engine
starts, so Godot's ``OS.is_userfs_persistent()`` returns ``false``.
"""

from typing import Any

from playwright.sync_api import Page

from tests.test_utils import (
    TEST_TIMEOUT,
    init_page_and_wait_ready,
    wait_for_console_log,
)

STORAGE_WARNING_LOG = "Browser storage is blocked; settings won't be saved."

BLOCK_INDEXED_DB_SCRIPT = """
IDBFactory.prototype.open = () => {
    throw new DOMException("Storage blocked by the test", "SecurityError");
};
"""


def _collect_console(page: Page) -> list[dict[str, str]]:
    """Attach a console listener before the engine boots and return its log list."""
    logs: list[dict[str, str]] = []

    def on_console(msg: Any) -> None:
        """Record the type and text of each console message."""
        logs.append({"type": msg.type, "text": msg.text})

    page.on("console", on_console)
    return logs


# Function-scoped `page` on purpose: the init script and the console listener
# must be in place before the engine starts.
def test_warning_logged_when_storage_is_blocked(page: Page) -> None:
    """The main menu logs one WARNING line when indexedDB cannot be opened."""
    page.add_init_script(BLOCK_INDEXED_DB_SCRIPT)
    logs = _collect_console(page)

    init_page_and_wait_ready(page)

    # The helper lowercases each log line before calling the predicate
    wait_for_console_log(
        logs, lambda text: STORAGE_WARNING_LOG.lower() in text, 0, page
    )

    warnings = [log["text"] for log in logs if STORAGE_WARNING_LOG in log["text"]]
    assert len(warnings) == 1, f"Expected one warning line, got: {warnings}"
    assert "[WARNING]" in warnings[0]


def test_no_warning_with_normal_storage(page: Page) -> None:
    """A normal start does not log the storage warning."""
    logs = _collect_console(page)

    init_page_and_wait_ready(page)
    page.wait_for_function("() => window.mainMenuReady === true", timeout=TEST_TIMEOUT)

    assert not [log for log in logs if STORAGE_WARNING_LOG in log["text"]]
