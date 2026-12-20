# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/style.py

"""Flat style, clock and layout shared by every part of the machine."""

# ---------------------------------------------------------------- style and clock

BLACK, BG, PUFF = "#000", "#3d3d3d", "#5a5a5a"
"""Flat style of the gears: black shapes, details in the background grey."""

PERIOD = 6.0
"""Seconds per gear turn (#1381). Everything the gears drive runs on this clock."""

# ---------------------------------------------------------------- layout

VIEW = (-650.0, 0.0, 2860.0, 960.0)
"""
The gears ``<svg>``'s ``viewBox``. The traced gears stay at their own
coordinates (0-1280 x 0-853); the box grows left for the pump and right and
down for the parts that come next in #1382, so adding them later doesn't move
anything that is already drawn.
"""

SCALE = 1.45
"""Size of the gears compared with before #1383, so the parts show at real size."""

WIDTH = round(256 * VIEW[2] / 1280 * SCALE)
"""The gears ``<svg>``'s width in CSS pixels (829). Fixed, not tied to the window."""

G1 = (280.4, 265.0, 149.3)
"""
Gear 1's centre and tip radius in ``viewBox`` units. It turns counter-clockwise on
screen.
"""

G5 = (1100.5, 653.0, 92.2)
"""
Gear 5's centre and tip radius in ``viewBox`` units. It turns counter-clockwise on
screen.
"""

GROUND = 932.0
"""
Ground line the conveyor's legs and base, the carts' rails and the tunnels stand on.
"""
