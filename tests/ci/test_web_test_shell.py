# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_web_test_shell.py

"""Exercise the web shells with a real DOM and a stubbed Godot engine."""

import json
import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, ConsoleMessage, Page, expect

SHELL_PATH = Path(__file__).resolve().parents[2] / "test_shell.html"
PLAYER_SHELL_PATH = SHELL_PATH.with_name("custom_shell.html")
BOTH_SHELLS = pytest.mark.parametrize(
    "exported_shell",
    [SHELL_PATH, PLAYER_SHELL_PATH],
    ids=["test_shell", "custom_shell"],
    indirect=True,
)
"""Runs a test on the test page and on the player page (#1193)."""
SHELL_URL = "https://shell.test/index.html"
ENGINE_STUB = """
window.boot = { starts: 0, alerts: [] };
window.alert = message => boot.alerts.push(message);
window.Engine = class {
    constructor(config) {
        boot.config = config;
    }
    startGame() {
        boot.starts++;
        return new Promise((resolve, reject) => {
            boot.finish = resolve;
            boot.fail = () => reject(new Error("engine startup failed"));
        });
    }
};
"""


@pytest.fixture(scope="module")
def exported_shell(request: pytest.FixtureRequest) -> str:
    """Supply the two template substitutions needed by the inline script."""
    shell_path = getattr(request, "param", SHELL_PATH)
    return (
        shell_path.read_text(encoding="utf-8")
        .replace("$GODOT_URL", "index.js")
        .replace("$GODOT_CONFIG", '{"executable": "index", "args": ["--example"]}')
    )


@pytest.fixture
def shell_page(browser_instance: Browser, exported_shell: str) -> Iterator[Page]:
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


def _open_shell(page: Page, gpu: str = "hardware") -> None:
    """Replace WebGL probing so startup is independent of the runner's GPU."""
    page.add_init_script(f"""
        const gpu = {json.dumps(gpu)};
        HTMLCanvasElement.prototype.getContext = function (kind) {{
            if (gpu === "no-context") return null;
            if (gpu === "probe-error") throw new Error("WebGL unavailable");
            if (gpu === "software-fallback" && kind !== "webgl") return null;
            return {{
                RENDERER: 1,
                getExtension: () => gpu === "software-fallback"
                    ? null : {{ UNMASKED_RENDERER_WEBGL: 2 }},
                getParameter: key => {{
                    if (gpu === "software-fallback" && key === 1) return "llvmpipe";
                    if (gpu === "software" && key === 2) return "ANGLE (SwiftShader)";
                    return "ANGLE (NVIDIA)";
                }},
            }};
        }};
    """)
    page.goto(SHELL_URL, timeout=5_000)


@pytest.mark.parametrize(
    ("exported_shell", "ready_flag"),
    [(SHELL_PATH, True), (PLAYER_SHELL_PATH, None)],
    ids=["test_shell", "custom_shell"],
    indirect=["exported_shell"],
)
def test_success_publishes_readiness_after_start_resolves(
    shell_page: Page, ready_flag: bool | None
) -> None:
    """Consumers cannot see the ready flag while the loading screen is busy.

    Only the test page sets ``window.godotInitialized``, the signal Playwright
    waits for. The player page hides the loading screen the same way but never
    sets the flag.
    """
    _open_shell(shell_page)
    loading = shell_page.locator("#loading")

    assert shell_page.evaluate("boot.starts") == 1
    assert shell_page.evaluate("boot.config.executable") == "index"
    assert shell_page.evaluate("boot.config.args") == ["--example"]
    assert shell_page.evaluate("window.godotInitialized") is None
    expect(loading).to_be_visible()
    expect(loading).to_have_attribute("aria-busy", "true")

    shell_page.evaluate("boot.finish()")

    expect(loading).to_be_hidden()
    expect(loading).to_have_attribute("aria-busy", "false")
    expect(loading).to_have_attribute("aria-hidden", "true")
    assert loading.get_attribute("role") is None
    assert loading.get_attribute("aria-live") is None
    expect(shell_page.locator("#canvas")).to_be_focused()
    assert shell_page.evaluate("window.godotInitialized") is ready_flag
    assert shell_page.evaluate("boot.alerts") == []


@BOTH_SHELLS
def test_rejected_start_does_not_signal_readiness(shell_page: Page) -> None:
    """A rejected start leaves the loading screen visible and prompts a refresh."""
    _open_shell(shell_page)
    shell_page.evaluate("boot.fail()")

    loading = shell_page.locator("#loading")
    expect(loading).to_have_attribute("aria-busy", "false")
    expect(loading).to_be_visible()
    assert shell_page.evaluate("window.godotInitialized") is None
    assert shell_page.evaluate("boot.alerts") == [
        "Error loading SkyLockAssault. Please refresh."
    ]


@BOTH_SHELLS
@pytest.mark.parametrize(
    ("gpu", "dismiss_with"),
    [("software", "click"), ("software", "Enter"), ("software-fallback", "Space")],
)
def test_software_renderer_waits_for_dismissal_and_starts_once(
    shell_page: Page, gpu: str, dismiss_with: str
) -> None:
    """The warning gates startup, and repeated dismissal cannot start it twice."""
    _open_shell(shell_page, gpu)
    modal = shell_page.get_by_role("dialog", name="Performance Warning", exact=False)
    dismiss = modal.get_by_role("button", name="I Understand / Continue")
    expect(modal).to_be_visible()
    expect(dismiss).to_be_focused()
    assert shell_page.evaluate("boot.starts") == 0

    dismiss.press("Escape", timeout=3_000)
    expect(modal).to_be_visible()
    assert shell_page.evaluate("boot.starts") == 0

    if dismiss_with == "click":
        dismiss.click(timeout=3_000)
    else:
        dismiss.press(dismiss_with, timeout=3_000)
    expect(modal).to_be_hidden()
    expect(shell_page.locator("#canvas")).to_be_focused()
    # Dispatch directly to model a second activation before startup resolves.
    shell_page.locator("#gpu-warning-dismiss-btn").dispatch_event("click")
    assert shell_page.evaluate("boot.starts") == 1


@BOTH_SHELLS
@pytest.mark.parametrize("gpu", ["hardware", "no-context", "probe-error"])
def test_gpu_probe_can_bypass_warning(shell_page: Page, gpu: str) -> None:
    """A missing or inaccessible GPU context must not block startup."""
    _open_shell(shell_page, gpu)

    expect(shell_page.locator("#gpu-warning-modal")).to_be_hidden()
    assert shell_page.evaluate("boot.starts") == 1


@BOTH_SHELLS
def test_progress_reports_valid_percentages_only(shell_page: Page) -> None:
    """Indeterminate transfers emit nothing and overshoots report at most 100%."""
    transfers: list[str] = []
    prefix = "Telemetry - Assembly Transfer: "

    def record_transfer(message: ConsoleMessage) -> None:
        """Keep the percentage from each assembly transfer console line."""
        if message.text.startswith(prefix):
            transfers.append(message.text.removeprefix(prefix))

    shell_page.on("console", record_transfer)
    _open_shell(shell_page)
    shell_page.evaluate("""() => {
        for (const [loaded, total] of [[0, 10], [2, 3], [11, 10], [5, 0], [-1, 10]]) {
            boot.config.onProgress(loaded, total);
        }
    }""")

    assert transfers == ["0%", "66%", "100%"]


def test_overlay_forwards_typed_arguments_to_godot(shell_page: Page) -> None:
    """Representative controls send arrays containing numbers, indexes and booleans."""
    _open_shell(shell_page)
    calls = shell_page.evaluate("""() => {
        const calls = [];
        for (const hook of [
            "startPressed", "changeDifficulty", "changeLogLevel", "changeMusicVolume",
            "toggleMuteMusic", "toggleFps", "resumePressed",
        ]) {
            window[hook] = (...args) => calls.push([hook, args]);
        }

        function change(id, property, value) {
            const control = document.getElementById(id);
            control[property] = value;
            control.dispatchEvent(new Event("change"));
        }

        document.getElementById("start-button").click();
        change("difficulty-slider", "value", "0.5");
        change("log-level-select", "selectedIndex", 4);
        change("music-slider", "value", "0.25");
        change("mute-music", "checked", false);
        change("fps-toggle", "checked", true);
        document.getElementById("pause-resume-button").click();
        return JSON.stringify(calls);
    }""")

    # Compare JSON so that true/false cannot pass as Python integers 1/0.
    expected_calls = [
        ["startPressed", [[]]],
        ["changeDifficulty", [[0.5]]],
        ["changeLogLevel", [[4]]],
        ["changeMusicVolume", [[0.25]]],
        ["toggleMuteMusic", [[False]]],
        ["toggleFps", [[True]]],
        ["resumePressed", [[]]],
    ]
    assert calls == json.dumps(expected_calls, separators=(",", ":"))


def test_guarded_overlay_controls_tolerate_missing_hooks(shell_page: Page) -> None:
    """Optional handlers can receive DOM events while the engine is still starting."""
    errors: list[str] = []
    shell_page.on("pageerror", lambda error: errors.append(str(error)))
    _open_shell(shell_page)

    for control in (
        "options-back-button",
        "pause-resume-button",
        "pause-options-button",
        "pause-main-menu-button",
    ):
        shell_page.locator(f"#{control}").dispatch_event("click")
    shell_page.locator("#fps-toggle").dispatch_event("change")

    assert errors == []


@pytest.mark.parametrize("hook_state", ["absent", "registered", "cleared"])
def test_test_shell_keyboard_activation_of_main_menu_overlays(
    shell_page: Page, hook_state: str
) -> None:
    """Enter is safe without hooks and forwards one empty array to each live hook.

    The invisible START, OPTIONS and QUIT buttons can be focused with Tab. This
    ran on the player page until #1193 removed the overlay from it; the guards
    moved to the test page with it.
    """
    buttons = {
        "start-button": "startPressed",
        "options-button": "optionsPressed",
        "quit-button": "quitPressed",
    }
    errors: list[str] = []
    shell_page.on("pageerror", lambda error: errors.append(str(error)))
    _open_shell(shell_page)

    shell_page.evaluate("boot.finish()")
    expect(shell_page.locator("#canvas")).to_be_focused()
    shell_page.evaluate(
        """({ hooks, state }) => {
            boot.calls = [];
            for (const hook of hooks) {
                if (state === "registered") {
                    window[hook] = (...args) => boot.calls.push([hook, args]);
                } else if (state === "cleared") {
                    window[hook] = null;
                }
            }
        }""",
        {"hooks": list(buttons.values()), "state": hook_state},
    )

    for button_id in buttons:
        shell_page.keyboard.press("Tab")
        expect(shell_page.locator(f"#{button_id}")).to_be_focused()
        shell_page.keyboard.press("Enter")

    assert errors == []
    expected = (
        [[hook, [[]]] for hook in buttons.values()]
        if hook_state == "registered"
        else []
    )
    assert shell_page.evaluate("boot.calls") == expected


@pytest.mark.parametrize(
    "exported_shell", [PLAYER_SHELL_PATH], ids=["custom_shell"], indirect=True
)
@pytest.mark.parametrize("hook_state", ["absent", "registered"])
def test_player_shell_keyboard_reaches_no_overlay(
    shell_page: Page, hook_state: str
) -> None:
    """Tab and Enter on the player page can't reach a test button or a hook.

    The same key presses that activate START, OPTIONS and QUIT on the test page
    (see the test above) leave the page's controls and call nothing here.
    """
    hooks = ["startPressed", "optionsPressed", "quitPressed"]
    errors: list[str] = []
    shell_page.on("pageerror", lambda error: errors.append(str(error)))
    _open_shell(shell_page)

    shell_page.evaluate("boot.finish()")
    expect(shell_page.locator("#canvas")).to_be_focused()
    shell_page.evaluate(
        """({ hooks, state }) => {
            boot.calls = [];
            if (state === "registered") {
                for (const hook of hooks) {
                    window[hook] = (...args) => boot.calls.push([hook, args]);
                }
            }
        }""",
        {"hooks": hooks, "state": hook_state},
    )

    focused: list[str] = []
    for _ in hooks:
        shell_page.keyboard.press("Tab")
        focused.append(
            shell_page.evaluate(
                "document.activeElement ? document.activeElement.tagName : ''"
            )
        )
        shell_page.keyboard.press("Enter")

    assert errors == []
    assert not {"BUTTON", "INPUT", "SELECT"} & set(focused), focused
    assert shell_page.evaluate("boot.calls") == []


GPU_BUTTON_LOOK = {
    "border-top-style": "none",
    "border-top-width": "0px",
    "background-color": "rgb(231, 76, 60)",
    "color": "rgb(255, 255, 255)",
    "font-size": "14px",
    "padding-top": "10px",
    "padding-left": "24px",
    "border-top-left-radius": "4px",
    "opacity": "1",
    "display": "block",
    "position": "static",
    "transform": "none",
    "cursor": "pointer",
    "pointer-events": "auto",
    "text-align": "center",
}
"""Computed style of the GPU warning button before #1193, measured on both pages."""


@BOTH_SHELLS
def test_gpu_warning_button_looks_the_same(shell_page: Page) -> None:
    """The dismiss button keeps its look without the overlay's button rule.

    The overlay rule for every ``button`` in test_shell.html also hit this
    button. Its own rule overrides most of it, and ``border: none !important``
    covers the rest, so both pages must give the same computed style.
    """
    _open_shell(shell_page, "software")
    dismiss = shell_page.locator("#gpu-warning-dismiss-btn")
    expect(dismiss).to_be_visible()

    style = dismiss.evaluate(
        """(button, keys) => {
            const style = getComputedStyle(button);
            return Object.fromEntries(keys.map(key => [key, style.getPropertyValue(key)]));
        }""",
        list(GPU_BUTTON_LOOK),
    )

    assert style == GPU_BUTTON_LOOK


def _seek(page: Page, seconds: float) -> None:
    """Pause every animation on the page at the same moment."""
    page.evaluate(
        "t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; })",
        seconds * 1000,
    )


def _centre(page: Page, selector: str) -> tuple[float, float]:
    """Centre of an element's box on the page, in CSS pixels."""
    box = page.locator(selector).first.bounding_box()
    assert box, f"{selector} has no box"
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


PAINTED = """element => {
    // Seen if at least one shape in it (or the part itself, if it is a shape)
    // is displayed, visible and not fully transparent, counting the shape and
    // every ancestor, and paints a fill or a stroke.
    const shown = shape => {
        if (getComputedStyle(shape).visibility !== "visible") return false;
        for (let node = shape; node; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (style.display === "none" || parseFloat(style.opacity) === 0) return false;
        }
        return true;
    };
    const shapes = [element, ...element.querySelectorAll("path, rect, circle")];
    return shapes.some(shape => {
        if (!["path", "rect", "circle"].includes(shape.localName)) return false;
        if (!shown(shape)) return false;
        const style = getComputedStyle(shape);
        const fill = style.fill !== "none" && parseFloat(style.fillOpacity) > 0;
        const stroke = style.stroke !== "none" && parseFloat(style.strokeOpacity) > 0
            && parseFloat(style.strokeWidth) > 0;
        return fill || stroke;
    });
}"""
"""
Whether a machine part is seen, not only laid out.

A part with ``opacity: 0``, ``visibility: hidden`` or no fill and no stroke
still has a bounding box, so ``test_loading_machine_renders`` checks this too.
Each shape is checked with its own ancestors, so a hidden shape inside a part
(e.g. the piston's ``rect``) doesn't count as painting it.
"""


@BOTH_SHELLS
def test_loading_machine_renders(shell_page: Page) -> None:
    """The gears, pump, conveyor and drive belt are drawn, painted and fit in a 1280 x 720 window (#1383, #1384)."""
    _open_shell(shell_page)
    gears = shell_page.locator("#loading svg").nth(1)

    assert gears.get_attribute("width") == "829"
    for part in (
        ".pump",
        ".pump-pin",
        ".pump-rod",
        ".pump-head",
        ".pump-spring",
        ".pump-needle",
        ".conveyor",
        ".conveyor-roller.left",
        ".conveyor-roller.right",
        ".belt-marks",
        ".drive",
        ".drive-pulley",
        ".drive-marks",
    ):
        box = shell_page.locator(part).first.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0, part
        # A box alone passes for a part that is there but not seen (Sourcery, #1393).
        assert shell_page.locator(part).first.evaluate(
            PAINTED
        ), f"{part} is not painted"
    box = gears.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= 1280
    assert box["y"] + box["height"] <= 720


@BOTH_SHELLS
def test_pump_moves_with_gear_1(shell_page: Page) -> None:
    """The crank pin turns counter-clockwise with gear 1, 6 s per turn, and drives the piston."""
    _open_shell(shell_page)
    _seek(shell_page, 0)
    gear = _centre(shell_page, ".g1")
    pin_0, head_0 = _centre(shell_page, ".pump-pin"), _centre(shell_page, ".pump-head")
    _seek(shell_page, 0.25)
    pin_1 = _centre(shell_page, ".pump-pin")
    _seek(shell_page, 1.5)
    head_2 = _centre(shell_page, ".pump-head")

    def angle(point: tuple[float, float]) -> float:
        """
        Angle of a point around gear 1's centre, in screen coordinates.

        Args:
            point: A point on the page, in CSS pixels.

        Returns:
            float: The angle in radians; y points down, so it falls when the point
            turns counter-clockwise on screen.
        """
        return math.atan2(point[1] - gear[1], point[0] - gear[0])

    turned = (angle(pin_1) - angle(pin_0) + math.pi) % (2 * math.pi) - math.pi
    # y points down, so counter-clockwise on screen is a falling angle: 0.25 s of 6 s is -15 degrees
    assert math.degrees(turned) == pytest.approx(-15, abs=3)
    assert abs(head_2[0] - head_0[0]) > 5, "the piston did not move"


@BOTH_SHELLS
def test_pump_spring_and_gauge_follow_piston(shell_page: Page) -> None:
    """At opposite ends of the stroke the spring and pressure move together."""
    _open_shell(shell_page)

    def read_stroke(seconds: float) -> tuple[float, float, float]:
        """
        Piston, spring and gauge at one moment of the gear turn.

        Args:
            seconds: Time into the gear's turn to pause every animation at.

        Returns:
            tuple[float, float, float]: Piston head x (CSS px), spring x scale,
            and gauge needle angle in degrees.
        """
        _seek(shell_page, seconds)
        return tuple(shell_page.evaluate("""() => {
                    const transform = selector => new DOMMatrixReadOnly(
                        getComputedStyle(document.querySelector(selector)).transform
                    );
                    const gauge = transform(".pump-needle");
                    return [
                        transform(".pump-head").e,
                        transform(".pump-spring").a,
                        Math.atan2(gauge.b, gauge.a) * 180 / Math.PI
                    ];
                }"""))

    # Use the generated frames closest to the left and right dead centers.
    compressed_x, compressed_scale, high_pressure = read_stroke(0.375)
    extended_x, extended_scale, low_pressure = read_stroke(3.375)

    assert compressed_x < extended_x
    assert 0 < compressed_scale < extended_scale
    assert extended_scale == pytest.approx(1, abs=0.01)
    assert high_pressure == pytest.approx(60, abs=1)
    assert low_pressure == pytest.approx(-60, abs=1)


@BOTH_SHELLS
def test_pump_steam_appears_late_and_clears_for_next_turn(shell_page: Page) -> None:
    """The two puffs peak at staggered times and the first clears for the next turn."""
    _open_shell(shell_page)
    first = shell_page.locator(".pump-puff:not(.late)")
    second = shell_page.locator(".pump-puff.late")

    _seek(shell_page, 3.37)
    assert float(first.evaluate("(puff) => getComputedStyle(puff).opacity")) < 0.2
    expect(second).to_have_css("opacity", "0.9")

    _seek(shell_page, 3.72)
    expect(first).to_have_css("opacity", "0.9")

    # Just before the turn ends: at exactly 6 s the next turn's 0% stop already shows 0.
    _seek(shell_page, 5.99)
    assert float(first.evaluate("(puff) => getComputedStyle(puff).opacity")) < 0.01


@BOTH_SHELLS
def test_pump_steam_cloud_follows_the_stroke(shell_page: Page) -> None:
    """Each stroke puts out a cloud of six puffs, and it clears before the next one (#1385)."""
    _open_shell(shell_page)
    puffs = shell_page.locator(".pump-puff, .pump-steam")
    expect(puffs).to_have_count(6)

    def opacities(seconds: float) -> list[float]:
        """Read each puff's opacity at a moment of the turn."""
        _seek(shell_page, seconds)
        return puffs.evaluate_all(
            "puffs => puffs.map(puff => Number(getComputedStyle(puff).opacity))"
        )

    assert max(opacities(1.0)) == 0
    cloud = opacities(3.0)
    assert sum(opacity > 0.3 for opacity in cloud) >= 4
    assert max(opacities(5.99)) < 0.01
    assert opacities(9.0) == pytest.approx(cloud, abs=0.001)


def _turn_and_offsets(page: Page, seconds: float) -> dict[str, float]:
    """
    Angles of the turning parts and offsets of the belt marks at one moment.

    Args:
        page: The open shell page.
        seconds: Time into the gear's turn to pause every animation at.

    Returns:
        dict[str, float]: Screen angles in degrees (y points down, so a rising
        angle is clockwise on screen) and ``stroke-dashoffset`` in px.
    """
    _seek(page, seconds)
    return page.evaluate("""() => {
            const angle = selector => {
                const m = new DOMMatrixReadOnly(
                    getComputedStyle(document.querySelector(selector)).transform
                );
                return Math.atan2(m.b, m.a) * 180 / Math.PI;
            };
            // Gear 5 is drawn in a y-flipped group: follow its x axis on screen.
            const gear = document.querySelector(".g5").getScreenCTM();
            const offset = selector => parseFloat(
                getComputedStyle(document.querySelector(selector)).strokeDashoffset
            );
            return {
                gear5: Math.atan2(gear.b, gear.a) * 180 / Math.PI,
                left: angle(".conveyor-roller.left"),
                right: angle(".conveyor-roller.right"),
                pulley: angle(".drive-pulley"),
                belt: offset(".belt-marks"),
                drive: offset(".drive-marks"),
            };
        }""")


def _turned(before: float, after: float) -> float:
    """Signed turn between two angles in degrees, in -180..180."""
    return (after - before + 180) % 360 - 180


@BOTH_SHELLS
def test_conveyor_is_driven_by_gear_5(shell_page: Page) -> None:
    """Gear 5's pulley turns with gear 5; the crossed belt turns the rollers the other way (#1384)."""
    _open_shell(shell_page)
    start = _turn_and_offsets(shell_page, 0)
    later = _turn_and_offsets(shell_page, 0.25)

    # 0.25 s of a 6 s turn: gear 5 and its pulley -15 degrees (counter-clockwise),
    # the rollers 3 times as far the other way, +45 degrees (clockwise).
    assert _turned(start["gear5"], later["gear5"]) == pytest.approx(-15, abs=1)
    assert _turned(start["pulley"], later["pulley"]) == pytest.approx(-15, abs=1)
    assert _turned(start["left"], later["left"]) == pytest.approx(45, abs=1)
    assert _turned(start["right"], later["right"]) == pytest.approx(45, abs=1)


@BOTH_SHELLS
def test_belt_marks_move_with_the_belts(shell_page: Page) -> None:
    """The conveyor's top marks move right at gear 5's tip speed; the drive marks at the pulleys' (#1384)."""
    _open_shell(shell_page)
    start = _turn_and_offsets(shell_page, 0)
    later = _turn_and_offsets(shell_page, 0.5)
    top = shell_page.evaluate("""() => {
            const path = document.querySelector(".belt-marks");
            const a = path.getPointAtLength(0), b = path.getPointAtLength(10);
            return [b.x - a.x, b.y - a.y];
        }""")

    # A falling dash offset moves the marks forward along the path, which runs
    # right along the conveyor's top.
    assert top[0] == pytest.approx(10, abs=0.01) and top[1] == pytest.approx(
        0, abs=0.01
    )
    belt_speed = (start["belt"] - later["belt"]) / 0.5
    drive_speed = (start["drive"] - later["drive"]) / 0.5
    assert belt_speed == pytest.approx(2 * math.pi * 92.2 / 6, abs=0.5)
    assert drive_speed == pytest.approx(2 * math.pi * 45 / 6, abs=0.5)


@BOTH_SHELLS
def test_conveyor_motion_is_continuous_across_a_gear_turn(shell_page: Page) -> None:
    """Neither the wheels nor the visible dash phases jump when the clock wraps."""
    _open_shell(shell_page)
    before = _turn_and_offsets(shell_page, 5.999)
    after = _turn_and_offsets(shell_page, 6.001)

    # The fastest wheel moves 180°/s, so it turns only 0.36° across this window.
    for wheel in ("pulley", "left", "right"):
        assert abs(_turned(before[wheel], after[wheel])) < 0.5, wheel

    for belt in ("belt", "drive"):
        dash_pair = shell_page.locator(f".{belt}-marks").evaluate("""path =>
            getComputedStyle(path).strokeDasharray.split(",").map(parseFloat)
                .reduce((total, length) => total + length, 0)
        """)
        # The offset resets by whole dash pairs. Compare the visible phase
        # allowing for less than 0.2 SVG units of travel in 2 ms.
        phase_change = math.remainder(after[belt] - before[belt], dash_pair)
        assert abs(phase_change) < 0.25, belt


ON_LOGO = """([x, y]) => {
    // Whether the logo paints this page point: each path's fill, tested in the
    // path's own units, so the face's holes (the eyes' grey rings) don't count.
    const logo = document.querySelector("#loading svg");
    return [...logo.querySelectorAll("path")].some(path => {
        const point = new DOMPoint(x, y).matrixTransform(path.getScreenCTM().inverse());
        return path.isPointInFill(point);
    });
}"""
"""Whether a page point is on the Godot logo's black shapes."""


def _drop_tip(page: Page) -> tuple[float, float]:
    """
    Where the oil drop's tip is on the page, in CSS pixels.

    Args:
        page: The open shell page, its animations paused.

    Returns:
        tuple[float, float]: The point on the page where the drop's path starts
        (``M0 -48``), wherever the drop is and however it is scaled.
    """
    return tuple(page.locator(".tear-drop").evaluate("""drop => {
                const tip = new DOMPoint(0, -48).matrixTransform(drop.getScreenCTM());
                return [tip.x, tip.y];
            }"""))


def _drop_point(page: Page) -> tuple[float, float]:
    """
    Where the oil drop is on the page: its own origin, in CSS pixels.

    The drop is drawn round its origin and placed with ``translate()``, so this
    is the point the generator moves (TEAR_EYE, TEAR_DRIP, TEAR_LAND), whatever
    its stretch.

    Args:
        page: The open shell page, its animations paused.

    Returns:
        tuple[float, float]: The point on the page.
    """
    return tuple(
        page.locator(".tear-drop").evaluate(
            "drop => { const m = drop.getScreenCTM(); return [m.e, m.f]; }"
        )
    )


def _assert_tear_starts_on_the_right_eye(page: Page) -> None:
    """
    The drop's tip is on the right eye's grey ring at 7 o'clock, and stays still while the drop grows.

    Args:
        page: The open shell page.
    """
    logo = page.locator("#loading svg").first
    drop = page.locator(".tear-drop")
    # Right eye: the logo's right pupil, the last path in its last group.
    pupil_box = logo.locator(":scope > g > path").last.bounding_box()
    assert pupil_box and pupil_box["width"] == pytest.approx(43.7, abs=1)
    eye_x = pupil_box["x"] + pupil_box["width"] / 2
    eye_y = pupil_box["y"] + pupil_box["height"] / 2
    pupil_r = pupil_box["width"] / 2

    _seek(page, 0.5)
    x, y = _drop_tip(page)
    assert drop.evaluate(PAINTED)
    # The drop hangs below its tip, on the face.
    assert _drop_point(page)[1] > y
    # On the eye's grey ring: off the pupil and the face, close round the pupil.
    assert pupil_r < math.dist((x, y), (eye_x, eye_y)) < 1.5 * pupil_r
    assert not page.evaluate(ON_LOGO, [x, y]), "on the grey ring"
    # At 7 o'clock round the eye, read like a watch: 12 up, clockwise.
    hours = math.degrees(math.atan2(x - eye_x, eye_y - y)) % 360 / 30
    assert hours == pytest.approx(7, abs=0.5), f"at {hours:.1f} o'clock"

    # The tip doesn't move while the drop grows and waits, before it runs.
    for seconds in (0.1, 0.3, 0.8, 1.15):
        _seek(page, seconds)
        assert _drop_tip(page) == pytest.approx(
            (x, y), abs=0.3
        ), f"tip moved at {seconds} s"


@BOTH_SHELLS
def test_oil_tear_follows_the_face_onto_gear_1(shell_page: Page) -> None:
    """The drop forms at 7 o'clock on the right eye's ring, drips from the face's edge, lands on gear 1, then hides (#1385)."""
    _open_shell(shell_page)
    logo = shell_page.locator("#loading svg").first
    gears = shell_page.locator("#loading svg").nth(1)
    drop = shell_page.locator(".tear-drop")

    # The tear's points were measured for these sizes: a change must fail here,
    # not make the drop miss the face or the gear.
    assert (logo.get_attribute("width"), logo.get_attribute("height")) == (
        "1024",
        "414",
    )
    assert gears.get_attribute("width") == "829"
    logo_box, gears_box = logo.bounding_box(), gears.bounding_box()
    assert logo_box and gears_box
    assert (logo_box["width"], logo_box["height"]) == pytest.approx(
        (1024, 414), abs=0.5
    )
    assert gears_box["width"] == pytest.approx(829, abs=0.5)

    _assert_tear_starts_on_the_right_eye(shell_page)

    _seek(shell_page, 2.7)
    box = drop.bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2
    assert shell_page.evaluate(ON_LOGO, [middle, box["y"] + 3]), "hanging from the face"
    assert not shell_page.evaluate(
        ON_LOGO, [middle, box["y"] + box["height"] + 4]
    ), "at the face's lower edge"

    gear_x, gear_y = _centre(shell_page, ".g1")
    # Gear 1's tip radius, 149.3 units, in CSS pixels.
    gear_r = 149.3 * gears_box["width"] / 2860
    _seek(shell_page, 3.3)
    x, y = _drop_point(shell_page)
    assert abs(x - gear_x) < gear_r and y < gear_y - gear_r, "falling over gear 1"
    # It speeds up to the end of its fall, so take the moment it lands.
    _seek(shell_page, 3.35)
    x, y = _drop_point(shell_page)
    assert math.dist((x, y), (gear_x, gear_y)) < gear_r, "landing on gear 1"

    _seek(shell_page, 3.5)
    expect(shell_page.locator(".tear-splash")).to_have_count(5)
    assert all(
        splash.evaluate(PAINTED) for splash in shell_page.locator(".tear-splash").all()
    ), "the splash shows"

    for seconds in (4, 6, 9, 11.99):
        _seek(shell_page, seconds)
        for part in (".tear-drop", ".tear-splash"):
            for element in shell_page.locator(part).all():
                assert not element.evaluate(PAINTED), f"{part} seen at {seconds} s"


@BOTH_SHELLS
def test_oil_tear_runs_down_the_cheek_speeding_up(shell_page: Page) -> None:
    """Every 0.1 s between 1.2 s and 2.6 s the drop moves further than the 0.1 s before (Sourcery, #1397)."""
    _open_shell(shell_page)
    points = []
    for step in range(15):
        _seek(shell_page, 1.2 + 0.1 * step)
        points.append(_drop_point(shell_page))
    steps = [math.dist(a, b) for a, b in zip(points, points[1:])]

    assert all(b > a for a, b in zip(steps, steps[1:])), [round(s, 1) for s in steps]


@BOTH_SHELLS
def test_oil_tear_restarts_only_after_two_gear_turns(shell_page: Page) -> None:
    """No splash while the drop falls, no tear at 6.5 s, and the same tear again 12 s later (#1385)."""
    _open_shell(shell_page)
    splash = shell_page.locator(".tear-splash").all()
    assert len(splash) == 5

    _seek(shell_page, 3.34)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)

    _seek(shell_page, 0.5)
    first_tip = _drop_tip(shell_page)
    drop = shell_page.locator(".tear-drop")
    first_box = drop.bounding_box()
    assert first_box and first_box["height"] > 0 and drop.evaluate(PAINTED)

    _seek(shell_page, 6.5)
    assert not drop.evaluate(PAINTED)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)

    _seek(shell_page, 12.5)
    second_box = drop.bounding_box()
    assert second_box and drop.evaluate(PAINTED)
    assert second_box["height"] == pytest.approx(first_box["height"], abs=0.1)
    assert _drop_tip(shell_page) == pytest.approx(first_tip, abs=0.1)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)


@BOTH_SHELLS
@pytest.mark.parametrize("height", [650, 600, 500])
def test_oil_tear_stays_on_the_eye_in_a_short_window(
    shell_page: Page, height: int
) -> None:
    """A window shorter than the loading screen doesn't squeeze the logo or cut its top, so the tear still starts on the eye (#1385)."""
    shell_page.set_viewport_size({"width": 1280, "height": height})
    _open_shell(shell_page)
    logo_box = shell_page.locator("#loading svg").first.bounding_box()
    gears_box = shell_page.locator("#loading svg").nth(1).bounding_box()

    assert logo_box and gears_box
    assert (logo_box["width"], logo_box["height"]) == pytest.approx(
        (1024, 414), abs=0.5
    ), "the logo was squeezed"
    assert gears_box["width"] == pytest.approx(829, abs=0.5)
    # The page can't be scrolled (overflow: hidden): only the bottom may be cut
    # off, never the top (CodeRabbit, #1397).
    assert logo_box["y"] == pytest.approx(5, abs=0.5), "top at #loading's padding"
    assert gears_box["y"] + gears_box["height"] > height, "the bottom is cut off"
    _assert_tear_starts_on_the_right_eye(shell_page)


LOADING_GAPS = """() => {
    // Space above the logo and below the gears, inside #loading's padding.
    const loading = document.querySelector("#loading");
    const [logo, gears] = loading.querySelectorAll(":scope > svg");
    const box = loading.getBoundingClientRect(), padding = 5;
    return [
        logo.getBoundingClientRect().top - box.top - padding,
        box.bottom - padding - gears.getBoundingClientRect().bottom,
    ];
}"""
"""The free space above and below the loading content, in CSS pixels."""


@BOTH_SHELLS
@pytest.mark.parametrize("height", [1080, 900, 720])
def test_loading_screen_is_centred_when_it_fits(shell_page: Page, height: int) -> None:
    """In a window tall enough for it, the loading content stays centred (#1397)."""
    shell_page.set_viewport_size({"width": 1280, "height": height})
    _open_shell(shell_page)

    above, below = shell_page.evaluate(LOADING_GAPS)

    assert above > 0 and below > 0
    assert above == pytest.approx(below, abs=0.5)


@BOTH_SHELLS
def test_loading_screen_recentres_after_resizing_across_fit_boundary(
    shell_page: Page,
) -> None:
    """Resized on one page: centred above the fit height, only the bottom cut off below it, centred again (#1397)."""
    height = 900
    shell_page.set_viewport_size({"width": 1280, "height": height})
    _open_shell(shell_page)
    above, below = shell_page.evaluate(LOADING_GAPS)
    fit_height = round(height - above - below)

    for gap in (2, 0, -2, 2):
        shell_page.set_viewport_size({"width": 1280, "height": fit_height + gap})
        expected = (gap / 2, gap / 2) if gap >= 0 else (0, gap)
        assert shell_page.evaluate(LOADING_GAPS) == pytest.approx(expected, abs=0.5)
