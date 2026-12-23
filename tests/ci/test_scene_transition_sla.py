# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Test PW-TRANS-01's build detection without launching the game."""

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Error, Page

from tests.scene_transition_lifecycle_test import _start_sla_ms

EXPORT_URL = "https://export.test/game/"


@pytest.fixture
def export_page(browser_instance: Browser) -> Iterator[Page]:
    """Serve a blank export page at a nested URL; each test supplies index.js."""
    with browser_instance.new_context() as context:
        page = context.new_page()
        page.route(
            EXPORT_URL,
            lambda route: route.fulfill(
                content_type="text/html", body="<!doctype html>"
            ),
        )
        page.goto(EXPORT_URL)
        yield page


@pytest.mark.parametrize(
    ("script", "expected_ms"),
    [
        pytest.param("var Module = {};", 2500.0, id="single-threaded"),
        pytest.param("var PThread = {};", 5000.0, id="threaded"),
    ],
)
def test_start_sla_matches_export(
    export_page: Page, script: str, expected_ms: float
) -> None:
    """PThread in index.js selects the threaded limit; without it, the normal one."""
    export_page.route(
        EXPORT_URL + "index.js",
        lambda route: route.fulfill(content_type="application/javascript", body=script),
    )

    assert _start_sla_ms(export_page) == expected_ms


def test_start_sla_rejects_missing_export_script(export_page: Page) -> None:
    """A missing index.js raises an error instead of choosing a limit."""
    export_page.route(
        EXPORT_URL + "index.js",
        lambda route: route.fulfill(status=404, body="PThread"),
    )

    with pytest.raises(Error, match=r"index\.js: HTTP 404"):
        _start_sla_ms(export_page)
