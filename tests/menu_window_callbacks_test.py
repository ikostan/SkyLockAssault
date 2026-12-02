# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/menu_window_callbacks_test.py
"""
Menu Window Callback Lifecycle Tests (#1166)
============================================

Menus register ``window.*`` callbacks so Playwright can drive them. When a menu
is freed, its callbacks must be set to ``null``, and a new instance of the
same menu must keep working.

- PW-CB-01: Main and Pause callbacks across two game cycles.
- PW-CB-02: Options and Controls callbacks after Back, and after reopening.
- PW-CB-03: Options and Controls reopened in the same frame as their Back.
- PW-CB-04: A second Options Back click after cleanup does nothing (DOM path).
- PW-CB-05: Advanced callbacks after Back, and after reopening (#1182).
- PW-CB-06: Advanced reopened in the same JS call as its Back keeps its callbacks
  and overlay (#1282 review).

Prerequisites
-------------
- http://localhost:8080/index.html (HTML5 export with overlays).

Running
-------
pytest tests/menu_window_callbacks_test.py -q
"""

from playwright.sync_api import Page

from tests.scene_transition_lifecycle_test import (
    _dump_failure_artifacts,
    _gameplay_ready_predicate,
    _main_menu_ready_predicate,
    _return_to_main_menu_from_gameplay,
    _save_coverage,
    _setup_mock_page,
)
from tests.test_utils import TEST_TIMEOUT, open_options_menu, wait_for_console_log

MAIN_MENU_CALLBACKS: tuple[str, ...] = ("startPressed", "optionsPressed", "quitPressed")
PAUSE_MENU_CALLBACKS: tuple[str, ...] = (
    "togglePause",
    "mainMenuPressed",
    "resumePressed",
    "pauseOptionsPressed",
)
OPTIONS_MENU_CALLBACKS: tuple[str, ...] = (
    "optionsBackPressed",
    "controlsPressed",
    "audioPressed",
    "advancedPressed",
    "gameplayPressed",
)
KEY_MAPPING_CALLBACKS: tuple[str, ...] = ("controlsBackPressed",)
ADVANCED_CALLBACKS: tuple[str, ...] = (
    "changeLogLevel",
    "toggleFps",
    "advancedBackPressed",
    "advancedResetPressed",
)
ADVANCED_OVERLAY_IDS: tuple[str, ...] = (
    "log-level-select",
    "advanced-back-button",
    "advanced-reset-button",
    "fps-toggle",
)


def _callback_states(page: Page, names: tuple[str, ...]) -> dict[str, str]:
    """Return 'null', 'undefined' or the typeof of each window callback."""
    return page.evaluate(
        "(names) => Object.fromEntries(names.map((n) => "
        "[n, window[n] === null ? 'null' : typeof window[n]]))",
        list(names),
    )


def _assert_callbacks(
    page: Page, names: tuple[str, ...], state: str, when: str
) -> None:
    """Assert every named window callback is in the given state."""
    states = _callback_states(page, names)
    wrong = {name: s for name, s in states.items() if s != state}
    assert not wrong, f"{when}: expected {state} for {list(names)}, got {wrong}"


def _start_game(page: Page, logs: list[dict[str, str]]) -> None:
    """Press Start on the main menu and wait until gameplay is wired."""
    page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)
    page.wait_for_function(
        "() => typeof window.startPressed === 'function'", timeout=TEST_TIMEOUT
    )
    idx = len(logs)
    page.evaluate("window.startPressed([])")
    wait_for_console_log(
        logs, _gameplay_ready_predicate, idx, page, timeout_ms=TEST_TIMEOUT
    )


def _return_to_main_menu(page: Page, logs: list[dict[str, str]]) -> None:
    """Leave gameplay through the Pause menu's callback and wait for the main menu."""
    idx = len(logs)
    _return_to_main_menu_from_gameplay(page)
    wait_for_console_log(
        logs, _main_menu_ready_predicate, idx, page, timeout_ms=TEST_TIMEOUT
    )
    page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)


def _open_and_close_audio(page: Page) -> None:
    """Proves the Options callbacks work: Audio opens, and its Back returns."""
    page.evaluate("window.audioPressed([])")
    page.wait_for_selector("#master-slider", state="visible", timeout=TEST_TIMEOUT)
    page.evaluate("window.audioBackPressed([])")
    page.wait_for_selector("#master-slider", state="hidden", timeout=TEST_TIMEOUT)


def _open_controls(page: Page) -> None:
    """Open Key Mapping from Options and wait for its Back callback."""
    page.evaluate("window.controlsPressed([])")
    page.wait_for_selector(
        "#controls-back-button", state="visible", timeout=TEST_TIMEOUT
    )
    page.wait_for_function(
        "() => typeof window.controlsBackPressed === 'function'",
        timeout=TEST_TIMEOUT,
    )


def _open_advanced(page: Page) -> None:
    """Open Advanced from Options and wait for its callbacks and overlay."""
    page.evaluate("window.advancedPressed([])")
    page.wait_for_function(
        "() => typeof window.advancedBackPressed === 'function'",
        timeout=TEST_TIMEOUT,
    )
    page.wait_for_selector("#log-level-select", state="visible", timeout=TEST_TIMEOUT)


def _wait_godot_frames(page: Page, frames: int = 3) -> None:
    """
    Wait for a few animation frames. Godot's web main loop runs one frame per
    requestAnimationFrame, so a queue_free() from a JS call has been processed
    after this. Used where no log line marks the free on every build.
    """
    page.evaluate(
        "(n) => new Promise((resolve) => {"
        " const step = (left) => left === 0 ? resolve()"
        " : requestAnimationFrame(() => step(left - 1));"
        " step(n); })",
        frames,
    )


def _overlay_displays(page: Page, ids: tuple[str, ...]) -> dict[str, str]:
    """Return the computed CSS display of each overlay element."""
    return page.evaluate(
        "(ids) => Object.fromEntries(ids.map((id) => [id,"
        " window.getComputedStyle(document.getElementById(id)).display]))",
        list(ids),
    )


def test_pw_cb_01_main_and_pause_callbacks_across_game_cycles(page: Page) -> None:
    """
    PW-CB-01: Starting a game clears the Main menu's callbacks; returning to the
    Main menu clears the Pause menu's and registers working Main menu callbacks;
    a second game registers working Pause callbacks.
    """
    logs: list[dict[str, str]] = []
    cdp_session = None
    try:
        cdp_session = _setup_mock_page(page, logs)

        # Game 1
        _start_game(page, logs)
        _assert_callbacks(page, MAIN_MENU_CALLBACKS, "null", "After Start")
        _assert_callbacks(page, PAUSE_MENU_CALLBACKS, "function", "In game 1")

        _return_to_main_menu(page, logs)
        _assert_callbacks(page, PAUSE_MENU_CALLBACKS, "null", "After return to Main")
        _assert_callbacks(page, MAIN_MENU_CALLBACKS, "function", "Main menu reloaded")

        # The reloaded Main menu's callbacks work.
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        page.evaluate("window.optionsBackPressed([])")
        page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)

        # Game 2: the new Pause menu's callbacks work.
        _start_game(page, logs)
        _assert_callbacks(page, PAUSE_MENU_CALLBACKS, "function", "In game 2")
        idx = len(logs)
        page.evaluate("window.resumePressed([])")  # shows the Pause menu
        page.evaluate("window.resumePressed([])")  # hides it again
        wait_for_console_log(
            logs,
            lambda text: "resume button pressed" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
        _return_to_main_menu(page, logs)
        _assert_callbacks(page, PAUSE_MENU_CALLBACKS, "null", "After game 2")
    except Exception as e:
        print(f"Test PW-CB-01 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_01")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_01")


def test_pw_cb_02_options_and_controls_callbacks_after_back(page: Page) -> None:
    """
    PW-CB-02: Closing Options or Controls clears their callbacks, and the
    reopened menus register working ones.
    """
    logs: list[dict[str, str]] = []
    cdp_session = None
    try:
        # Setup opens Options and closes it with Back.
        cdp_session = _setup_mock_page(page, logs)
        _assert_callbacks(page, OPTIONS_MENU_CALLBACKS, "null", "After Options -> Back")

        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        _assert_callbacks(page, OPTIONS_MENU_CALLBACKS, "function", "Options reopened")

        # Controls -> Back, then reopen Controls.
        _open_controls(page)
        page.evaluate("window.controlsBackPressed([])")
        page.wait_for_selector(
            "#controls-back-button", state="hidden", timeout=TEST_TIMEOUT
        )
        _assert_callbacks(page, KEY_MAPPING_CALLBACKS, "null", "After Controls -> Back")
        _open_controls(page)
        page.evaluate("window.controlsBackPressed([])")
        page.wait_for_selector(
            "#controls-back-button", state="hidden", timeout=TEST_TIMEOUT
        )

        # The reopened Options menu's callbacks still work.
        _open_and_close_audio(page)
        page.evaluate("window.optionsBackPressed([])")
        page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)
        _assert_callbacks(page, OPTIONS_MENU_CALLBACKS, "null", "After second Back")
    except Exception as e:
        print(f"Test PW-CB-02 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_02")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_02")


def test_pw_cb_03_reopen_in_same_frame_keeps_new_callbacks(page: Page) -> None:
    """
    PW-CB-03: Back and reopen in one JS call, so the new instance registers its
    callbacks before the old one is freed. The new callbacks must survive.
    """
    logs: list[dict[str, str]] = []
    cdp_session = None
    try:
        cdp_session = _setup_mock_page(page, logs)
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )

        # Controls: Back and reopen in the same frame. Wait until the old
        # instance has left the tree, so its cleanup has run before the check.
        _open_controls(page)
        idx = len(logs)
        page.evaluate("window.controlsBackPressed([]); window.controlsPressed([]);")
        wait_for_console_log(
            logs,
            lambda text: "key mapping menu exited (left the tree)" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
        _assert_callbacks(
            page, KEY_MAPPING_CALLBACKS, "function", "Controls reopened in same frame"
        )
        page.evaluate("window.controlsBackPressed([])")
        page.wait_for_selector(
            "#controls-back-button", state="hidden", timeout=TEST_TIMEOUT
        )

        # Options: Back and reopen in the same frame, then wait for the old
        # instance's exit (Back's own teardown log has no "(left the tree)").
        idx = len(logs)
        page.evaluate("window.optionsBackPressed([]); window.optionsPressed([]);")
        wait_for_console_log(
            logs,
            lambda text: "options menu exited (left the tree)" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
        _assert_callbacks(
            page, OPTIONS_MENU_CALLBACKS, "function", "Options reopened in same frame"
        )
        # The old instance's exit must not reset the reopened Options' state.
        stale_resets = [
            log["text"]
            for log in logs[idx:]
            if "options instance exited unexpectedly" in log["text"].lower()
        ]
        assert not stale_resets, f"Old Options exit reset the new one: {stale_resets}"
        _open_and_close_audio(page)

        # The reopened Options still has its parent on the stack, so Back shows it.
        idx = len(logs)
        page.evaluate("window.optionsBackPressed([])")
        wait_for_console_log(
            logs,
            lambda text: "showing menu:" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
    except Exception as e:
        print(f"Test PW-CB-03 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_03")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_03")


def test_pw_cb_04_options_back_click_after_cleanup_is_ignored(page: Page) -> None:
    """
    PW-CB-04: Options Back clicked twice through the DOM in one JS task. The
    first click navigates back and clears window.optionsBackPressed; the second
    must do nothing instead of throwing a TypeError.
    """
    logs: list[dict[str, str]] = []
    page_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    cdp_session = None
    try:
        cdp_session = _setup_mock_page(page, logs)
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )

        # Record the callback between the clicks: cleanup must have run before the
        # second click, not merely by the time the test checks afterwards.
        state_between_clicks = page.evaluate(
            "() => { const el = document.getElementById('options-back-button');"
            " el.click();"
            " const cb = window.optionsBackPressed;"
            " const state = cb === null ? 'null' : typeof cb;"
            " el.click(); return state; }"
        )
        assert (
            state_between_clicks == "null"
        ), f"optionsBackPressed after the first click: {state_between_clicks}"

        # The first click still navigates back to the main menu.
        page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)
        _assert_callbacks(page, OPTIONS_MENU_CALLBACKS, "null", "After Options -> Back")
        page.wait_for_timeout(500)  # let any error from the second click surface
        assert not page_errors, f"Second Options Back click threw: {page_errors}"

        # A normal activation after reopening still navigates.
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        # Dispatch the click on the element itself: overlay buttons use
        # pointer-events: none, so a (forced) pointer click lands on the canvas below
        # and would go through Godot's own button, not the DOM handler.
        page.locator("#options-back-button").dispatch_event("click")
        page.wait_for_selector("#start-button", state="visible", timeout=TEST_TIMEOUT)
        assert not page_errors, f"Options Back click threw: {page_errors}"
    except Exception as e:
        print(f"Test PW-CB-04 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_04")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_04")


def test_pw_cb_05_advanced_callbacks_after_back(page: Page) -> None:
    """
    PW-CB-05: Closing Advanced clears its four callbacks, and a reopened Advanced
    registers working ones (#1182 confirm-first: callback cleanup on the old and
    the new code).
    """
    logs: list[dict[str, str]] = []
    cdp_session = None
    try:
        cdp_session = _setup_mock_page(page, logs)
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )

        _open_advanced(page)
        _assert_callbacks(page, ADVANCED_CALLBACKS, "function", "Advanced open")
        page.evaluate("window.advancedBackPressed([])")
        page.wait_for_selector(
            "#log-level-select", state="hidden", timeout=TEST_TIMEOUT
        )
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        _assert_callbacks(page, ADVANCED_CALLBACKS, "null", "After Advanced -> Back")

        # The reopened Advanced's callbacks work.
        _open_advanced(page)
        _assert_callbacks(page, ADVANCED_CALLBACKS, "function", "Advanced reopened")
        idx = len(logs)
        page.evaluate("window.changeLogLevel([0])")
        wait_for_console_log(
            logs,
            lambda text: "log level changed to:" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
        page.evaluate("window.advancedBackPressed([])")
        page.wait_for_selector(
            "#log-level-select", state="hidden", timeout=TEST_TIMEOUT
        )
        _assert_callbacks(page, ADVANCED_CALLBACKS, "null", "After second Back")
    except Exception as e:
        print(f"Test PW-CB-05 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_05")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_05")


def test_pw_cb_06_advanced_reopen_in_same_call_keeps_callbacks_and_overlay(
    page: Page,
) -> None:
    """
    PW-CB-06: Advanced Back and reopen in one JS call, so the new instance
    registers its callbacks and shows its overlay before the old one is freed.
    The old instance's teardown must clear neither (#1282 review).
    """
    logs: list[dict[str, str]] = []
    cdp_session = None
    try:
        cdp_session = _setup_mock_page(page, logs)
        open_options_menu(page)
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        _open_advanced(page)

        page.evaluate("window.advancedBackPressed([]); window.advancedPressed([]);")
        _wait_godot_frames(page)  # The old instance has left the tree.

        _assert_callbacks(
            page, ADVANCED_CALLBACKS, "function", "Advanced reopened in same call"
        )
        displays = _overlay_displays(page, ADVANCED_OVERLAY_IDS)
        hidden = {el_id: d for el_id, d in displays.items() if d != "block"}
        assert not hidden, f"Old Advanced teardown hid the new overlay: {hidden}"

        # The reopened Advanced still works and closes normally.
        idx = len(logs)
        page.evaluate("window.changeLogLevel([0])")
        wait_for_console_log(
            logs,
            lambda text: "log level changed to:" in text,
            idx,
            page,
            timeout_ms=TEST_TIMEOUT,
        )
        page.evaluate("window.advancedBackPressed([])")
        page.wait_for_selector(
            "#options-back-button", state="visible", timeout=TEST_TIMEOUT
        )
        _assert_callbacks(page, ADVANCED_CALLBACKS, "null", "After final Back")
    except Exception as e:
        print(f"Test PW-CB-06 failed: {e}")
        _dump_failure_artifacts(page, logs, "pw_cb_06")
        raise
    finally:
        _save_coverage(cdp_session, "pw_cb_06")
    