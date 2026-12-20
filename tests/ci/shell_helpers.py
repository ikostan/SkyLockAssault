# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/shell_helpers.py

"""
Shared pieces of the web-shell browser tests: the pages, the stubbed engine and paused
animations.

The ``exported_shell`` and ``shell_page`` fixtures that serve them are in
``conftest.py``.
"""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page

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


def open_shell(page: Page, gpu: str = "hardware") -> None:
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


def seek(page: Page, seconds: float) -> None:
    """Pause every animation on the page at the same moment."""
    page.evaluate(
        "t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; })",
        seconds * 1000,
    )


def centre(page: Page, selector: str) -> tuple[float, float]:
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
            if (style.display === "none") return false;
            if (parseFloat(style.opacity) === 0) return false;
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
