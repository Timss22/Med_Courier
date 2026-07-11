"""Draw the virtual track and the robot as a top-down ASCII map.

Pure presentation: it reads a ``SimWorld`` and prints a picture. North is up,
East is right. The robot is an arrow pointing where it faces; stations are
coloured letters (D dock, P pharmacy, B room B, A room A); the hub is ``+`` and an
obstacle is a red ``X``.
"""
from __future__ import annotations

import math

from .world import ARM, HUB, STATIONS

# terminal colour codes (Windows Terminal / PowerShell support these)
_COLORS = {
    "reset": "\033[0m", "cyan": "\033[96m", "blue": "\033[94m",
    "green": "\033[92m", "yellow": "\033[93m", "red": "\033[91m",
    "grey": "\033[90m", "white": "\033[97m",
}

_CELL = 3.0                       # cm represented by one character cell
_MARGIN = 8.0
_XMIN, _XMAX = -(ARM + _MARGIN), ARM + _MARGIN
_YMIN, _YMAX = -(ARM + _MARGIN), ARM + _MARGIN
_COLS = int((_XMAX - _XMIN) / _CELL) + 1
_ROWS = int((_YMAX - _YMIN) / _CELL) + 1


def _c(text: str, color: str) -> str:
    return _COLORS.get(color, "") + text + _COLORS["reset"]


def _cell(x: float, y: float):
    """World point -> (row, col) in the character grid (row 0 = North/top)."""
    col = int(round((x - _XMIN) / _CELL))
    row = int(round((_YMAX - y) / _CELL))
    return row, col


def _arrow(theta: float) -> str:
    """Pick an arrow glyph for the robot's heading."""
    deg = (math.degrees(theta) + 360) % 360
    if deg < 45 or deg >= 315:
        return ">"
    if deg < 135:
        return "^"
    if deg < 225:
        return "<"
    return "v"


def render(world) -> str:
    """Return a printable frame for the world's current state."""
    grid = [[" " for _ in range(_COLS)] for _ in range(_ROWS)]

    # 1) draw the four tape arms as thin lines
    for st in STATIONS.values():
        sx, sy = st["pos"]
        steps = int(ARM) + 1
        for i in range(steps + 1):
            t = i / steps
            r, c = _cell(HUB[0] + (sx - HUB[0]) * t, HUB[1] + (sy - HUB[1]) * t)
            if 0 <= r < _ROWS and 0 <= c < _COLS:
                grid[r][c] = _c("·", "grey")

    # 2) hub
    r, c = _cell(*HUB)
    grid[r][c] = _c("+", "white")

    # 3) stations (coloured letters)
    for st in STATIONS.values():
        r, c = _cell(*st["pos"])
        grid[r][c] = _c(st["label"], st["color"])

    # 4) obstacle
    if world.obstacle is not None:
        blocked = world.obst_blocked_at is not None
        cleared = blocked and (world.t - world.obst_blocked_at > 2.5)
        if not cleared:
            r, c = _cell(*world.obstacle)
            if 0 <= r < _ROWS and 0 <= c < _COLS:
                grid[r][c] = _c("X", "red")

    # 5) robot
    r, c = _cell(world.x, world.y)
    if 0 <= r < _ROWS and 0 <= c < _COLS:
        grid[r][c] = _c(_arrow(world.th), "red")

    lines = ["".join(row) for row in grid]
    header = "   N\n W-+-E   (t=%5.1fs)  robot=(%+.0f,%+.0f)\n   S" % (
        world.t, world.x, world.y)
    return header + "\n" + "\n".join(lines)
