"""Arena definitions, collision helpers and raycasting."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .config import LEVELS
from .math3d import normalize, ray_aabb

HALF = 29.0
ARENA_LIMIT = 28.0


@dataclass
class Box:
    min: tuple[float, float, float]
    max: tuple[float, float, float]
    color: tuple[float, float, float, float]
    emissive: float = 0.0
    solid: bool = True
    grid: bool = False
    kind: str = "wall"


def _hash01(*args) -> float:
    h = 2166136261
    for a in args:
        h ^= int(a * 1000) & 0xFFFFFFFF
        h = (h * 16777619) & 0xFFFFFFFF
    return (h % 10000) / 10000.0


THEMES = {
    "neon": {
        "sky": {
            "zenith": (0.010, 0.018, 0.065),
            "horizon": (0.28, 0.075, 0.22),
            "ground": (0.025, 0.02, 0.04),
            "sun_dir": (-0.42, 0.26, 0.87),
            "sun_color": (1.0, 0.48, 0.26),
            "fog": (0.11, 0.055, 0.13),
        },
        "ambient": (0.42, 0.46, 0.60),
        "sun_light": (1.15, 0.72, 0.55),
        "sun_dir": (-0.42, 0.50, 0.76),
        "accent": (0.15, 0.88, 1.0),
        "accent2": (1.0, 0.24, 0.55),
        "wall": (0.17, 0.21, 0.30),
        "wall2": (0.105, 0.13, 0.19),
        "crate": (0.40, 0.29, 0.18),
        "platform": (0.23, 0.27, 0.35),
        "floor": (0.045, 0.055, 0.085),
        "floor_grid": (0.10, 0.36, 0.46),
        "trim": (0.18, 0.86, 1.0),
    },
    "canyon": {
        "sky": {
            "zenith": (0.045, 0.075, 0.21),
            "horizon": (0.96, 0.46, 0.24),
            "ground": (0.16, 0.075, 0.045),
            "sun_dir": (0.55, 0.16, 0.82),
            "sun_color": (1.0, 0.72, 0.42),
            "fog": (0.52, 0.27, 0.17),
        },
        "ambient": (0.52, 0.42, 0.40),
        "sun_light": (1.35, 0.92, 0.62),
        "sun_dir": (0.55, 0.42, 0.72),
        "accent": (1.0, 0.55, 0.18),
        "accent2": (0.30, 0.95, 0.74),
        "wall": (0.45, 0.23, 0.14),
        "wall2": (0.30, 0.15, 0.105),
        "crate": (0.55, 0.40, 0.24),
        "platform": (0.36, 0.22, 0.15),
        "floor": (0.22, 0.125, 0.075),
        "floor_grid": (0.42, 0.24, 0.12),
        "trim": (1.0, 0.55, 0.18),
    },
    "orbital": {
        "sky": {
            "zenith": (0.004, 0.008, 0.032),
            "horizon": (0.045, 0.14, 0.36),
            "ground": (0.01, 0.015, 0.04),
            "sun_dir": (-0.58, 0.34, -0.74),
            "sun_color": (0.55, 0.78, 1.0),
            "fog": (0.035, 0.075, 0.17),
        },
        "ambient": (0.48, 0.56, 0.72),
        "sun_light": (0.95, 1.05, 1.25),
        "sun_dir": (-0.58, 0.48, -0.66),
        "accent": (0.28, 0.94, 0.86),
        "accent2": (0.48, 0.60, 1.0),
        "wall": (0.40, 0.46, 0.57),
        "wall2": (0.20, 0.25, 0.35),
        "crate": (0.25, 0.33, 0.46),
        "platform": (0.33, 0.40, 0.53),
        "floor": (0.065, 0.085, 0.14),
        "floor_grid": (0.16, 0.34, 0.48),
        "trim": (0.28, 0.94, 0.86),
    },
    "grid": {
        "sky": {
            "zenith": (0.004, 0.004, 0.016),
            "horizon": (0.035, 0.03, 0.11),
            "ground": (0.008, 0.008, 0.024),
            "sun_dir": (0.18, 0.55, -0.82),
            "sun_color": (0.66, 0.55, 1.0),
            "fog": (0.018, 0.02, 0.06),
        },
        "ambient": (0.42, 0.44, 0.64),
        "sun_light": (0.82, 0.74, 1.2),
        "sun_dir": (0.18, 0.6, 0.78),
        "accent": (1.0, 0.24, 0.72),
        "accent2": (0.2, 1.0, 0.86),
        "wall": (0.13, 0.14, 0.21),
        "wall2": (0.07, 0.08, 0.13),
        "crate": (0.22, 0.22, 0.33),
        "platform": (0.17, 0.18, 0.27),
        "floor": (0.022, 0.026, 0.05),
        "floor_grid": (0.32, 0.17, 0.52),
        "trim": (1.0, 0.24, 0.72),
    },
}

TEAM_COLORS = {
    "blue": (0.20, 0.62, 1.0, 1.0),
    "red": (1.0, 0.26, 0.34, 1.0),
    "neutral": (0.68, 0.72, 0.80, 1.0),
}


def _norm_color(rgb, alpha=1.0):
    return (float(rgb[0]), float(rgb[1]), float(rgb[2]), float(alpha))


class World:
    def __init__(self, level_id: str):
        self.level_id = level_id
        meta = next((lv for lv in LEVELS if lv["id"] == level_id), LEVELS[0])
        self.meta = meta
        self.name = meta["name"]
        self.theme = THEMES.get(level_id, THEMES["neon"])
        self.boxes: list[Box] = []
        self.solids: list[Box] = []
        self.decor: list[Box] = []
        self.spawns = {"blue": [], "red": [], "ffa": []}
        self.flag_bases = {}
        self.control_points = []
        self.pickup_spots = []
        self.waypoints = []
        self.half = HALF
        builder = {
            "neon": self._build_neon,
            "canyon": self._build_canyon,
            "orbital": self._build_orbital,
            "grid": self._build_grid,
        }.get(level_id, self._build_neon)
        self._build_base()
        builder()
        self._build_perimeter()
        self._solid_pairs = [(b, b.min[0], b.min[1], b.min[2], b.max[0], b.max[1], b.max[2])
                             for b in self.solids]
        self._finalize()
        self._build_points()

    # ------------------------------------------------------------------ build
    def _color(self, role, seed):
        t = self.theme
        base = t.get(role, t["wall"])
        v = 0.88 + 0.24 * _hash01(seed, len(role), 3.7)
        return (min(1.0, base[0] * v), min(1.0, base[1] * v), min(1.0, base[2] * v), 1.0)

    def add_box(self, cx, cz, w, d, h, role="wall", y0=0.0, emissive=0.0, solid=True,
                color=None, kind=None, grid=False):
        seed = cx * 1.37 + cz * 2.11 + w * 3.3 + h * 0.7
        col = color if color is not None else self._color(role, seed)
        b = Box(
            (cx - w * 0.5, y0, cz - d * 0.5),
            (cx + w * 0.5, y0 + h, cz + d * 0.5),
            tuple(col),
            emissive,
            solid,
            grid,
            kind or role,
        )
        self.boxes.append(b)
        if solid:
            self.solids.append(b)
        else:
            self.decor.append(b)
        return b

    def trim(self, cx, cz, w, d, h=0.12, y=4.1, color=None, emissive=1.0):
        col = color if color is not None else _norm_color(self.theme["trim"])
        return self.add_box(cx, cz, w, d, h, y0=y, emissive=emissive, solid=False, color=col, kind="trim")

    def add_stack(self, cx, cz, w, d, h, role="crate", y0=0.0):
        b = self.add_box(cx, cz, w, d, h, role, y0=y0)
        # subtle top trim on crates / platforms
        if h >= 1.2:
            self.add_box(cx, cz, w * 0.72, d * 0.72, 0.05, y0=y0 + h + 0.003,
                         emissive=0.15, solid=False, color=self._color("wall2", cx + cz), kind="detail")
        return b

    def add_stairs(self, cx, cz, width, steps, step_h=0.5, step_d=0.6, direction="z"):
        """A visual + walkable staircase. Top of last step is steps*step_h."""
        for i in range(steps):
            h = (i + 1) * step_h
            if direction == "z":
                self.add_box(cx, cz + i * step_d, width, step_d, h, "platform", kind="step")
            elif direction == "z-":
                self.add_box(cx, cz - i * step_d, width, step_d, h, "platform", kind="step")
            elif direction == "x":
                self.add_box(cx + i * step_d, cz, step_d, width, h, "platform", kind="step")
            else:
                self.add_box(cx - i * step_d, cz, step_d, width, h, "platform", kind="step")

    def _build_base(self):
        self.spawns = {
            "blue": [(0.0, 0.0, 25.2, 0.0), (-4.5, 0.0, 25.4, 0.1), (4.5, 0.0, 25.4, -0.1),
                     (-8.0, 0.0, 24.0, 0.2), (8.0, 0.0, 24.0, -0.2)],
            "red": [(0.0, 0.0, -25.2, math.pi), (-4.5, 0.0, -25.4, math.pi - 0.1),
                    (4.5, 0.0, -25.4, math.pi + 0.1), (-8.0, 0.0, -24.0, math.pi - 0.2),
                    (8.0, 0.0, -24.0, math.pi + 0.2)],
            "ffa": [],
        }
        self.flag_bases = {
            "blue": (0.0, 0.0, 18.0),
            "red": (0.0, 0.0, -18.0),
        }
        self.control_points = [
            {"name": "A", "pos": (-15.0, 0.0, 4.0)},
            {"name": "B", "pos": (0.0, 0.0, 0.0)},
            {"name": "C", "pos": (15.0, 0.0, 4.0)},
        ]
        for i in range(10):
            a = i / 10.0 * math.tau
            self.spawns["ffa"].append((math.sin(a) * 24.0, 0.0, math.cos(a) * 24.0, a + math.pi))

    def _build_perimeter(self):
        t = self.theme
        wall_col = self._color("wall", 77)
        wall2 = self._color("wall2", 31)
        strip = _norm_color(t["trim"])
        h = 5.0
        # four perimeter walls
        for sign in (-1, 1):
            self.add_box(sign * HALF, 0, 2.0, HALF * 2 + 2.0, h, role="wall", color=wall_col, kind="perimeter")
            self.add_box(0, sign * HALF, HALF * 2 + 2.0, 2.0, h, role="wall", color=wall_col, kind="perimeter")
            # buttress blocks
            for off in (-20.0, -10.0, 0.0, 10.0, 20.0):
                self.add_box(sign * (HALF - 1.0), off, 1.4, 2.2, h + 0.6, color=wall2, kind="buttress")
                self.add_box(off, sign * (HALF - 1.0), 2.2, 1.4, h + 0.6, color=wall2, kind="buttress")
            # glowing trim line on the inner face, just below the top
            self.add_box(sign * (HALF - 0.95), 0, 0.10, HALF * 2 - 4.0, 0.14,
                         y0=h - 0.55, emissive=0.95, solid=False, color=strip, kind="trim")
            self.add_box(0, sign * (HALF - 0.95), HALF * 2 - 4.0, 0.10, 0.14,
                         y0=h - 0.55, emissive=0.95, solid=False, color=strip, kind="trim")
        # corner towers
        for sx in (-1, 1):
            for sz in (-1, 1):
                self.add_box(sx * (HALF - 2.0), sz * (HALF - 2.0), 4.0, 4.0, 6.4, role="wall2", kind="corner")
                self.add_box(sx * (HALF - 2.0), sz * (HALF - 2.0), 2.6, 2.6, 0.18,
                             y0=6.42, emissive=1.1, solid=False, color=strip, kind="trim")

    def _lamps(self, spots):
        accent = _norm_color(self.theme["accent"])
        for x, z in spots:
            self.add_box(x, z, 2.2, 0.3, 0.14, y0=6.6, emissive=1.25, solid=False, color=accent, kind="lamp")
            self.add_box(x, z, 0.16, 2.2, 0.14, y0=6.6, emissive=1.25, solid=False, color=accent, kind="lamp")
            self.add_box(x, z, 0.14, 0.14, 1.8, y0=4.9, emissive=0.05, solid=False,
                         color=self._color("wall2", x + z), kind="lampmount")

    # --------------------------------------------------------------- levels
    def _build_neon(self):
        t = self.theme
        # central furnace pylons around B
        for sx, sz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            x, z = sx * 5.6, sz * 5.6
            self.add_stack(x, z, 2.4, 2.4, 3.6, "wall")
            band = _norm_color(t["accent"] if sx * sz > 0 else t["accent2"])
            self.add_box(x, z, 2.55, 2.55, 0.22, y0=1.25, emissive=1.15, solid=False, color=band, kind="trim")
            self.add_box(x, z, 2.55, 2.55, 0.22, y0=2.75, emissive=1.15, solid=False, color=band, kind="trim")
            self.add_box(x, z, 1.4, 1.4, 0.35, y0=3.62, emissive=0.5, solid=False,
                         color=self._color("platform", x * z), kind="detail")
        # cargo stacks
        stacks = [
            (-11.0, -5.0, 2.4, 2.4, 2.2), (-11.0, -7.2, 1.6, 1.5, 1.4),
            (11.0, 5.0, 2.4, 2.4, 2.2), (11.0, 7.2, 1.6, 1.5, 1.4),
            (-11.0, 12.5, 2.2, 2.2, 1.6), (11.0, -12.5, 2.2, 2.2, 1.6),
            (-19.5, -8.0, 3.0, 2.0, 2.8), (19.5, 8.0, 3.0, 2.0, 2.8),
            (-20.5, 18.5, 2.2, 2.2, 1.6), (20.5, -18.5, 2.2, 2.2, 1.6),
        ]
        for x, z, w, d, h in stacks:
            self.add_stack(x, z, w, d, h, "crate" if h < 2.5 else "wall2")
        # lane dividers (low walls with gaps)
        for sx in (-1, 1):
            self.add_box(sx * 18.0, -1.5, 1.2, 9.0, 2.3, "wall")
            self.add_box(sx * 18.0, 17.0, 1.2, 7.0, 2.3, "wall")
            self.trim(sx * 18.0, -1.5, 1.3, 9.1, 0.1, y=2.32)
            self.trim(sx * 18.0, 17.0, 1.3, 7.1, 0.1, y=2.32)
        # side platforms with stairs
        for sx in (-1, 1):
            self.add_box(sx * 23.5, -19.5, 6.0, 7.0, 1.5, "platform", kind="platform")
            self.trim(sx * 23.5, -19.5, 5.2, 6.2, 0.08, y=1.52, emissive=0.7)
            self.add_stairs(sx * 23.5, -15.8, 2.6, 3, 0.5, 0.6, "z-")
        # base cover
        for sz in (-1, 1):
            self.add_box(sz * 5.5, sz * 19.2, 2.4, 1.2, 1.35, "crate")
            self.add_box(sz * 3.9, sz * 22.0, 1.3, 1.3, 1.2, "crate")
        # glowing forge channels in the floor
        accent = _norm_color(t["accent"])
        for sx in (-1, 1):
            self.add_box(sx * 9.6, 0.0, 0.18, 17.0, 0.035, y0=0.02, emissive=0.85, solid=False,
                         color=accent, kind="floorline")
        self._lamps([(-14, -9), (14, 9), (-14, 14), (14, -14), (0, 15), (0, -15)])

    def _build_canyon(self):
        t = self.theme
        # towering mesas
        mesas = [
            (-15.0, -14.0, 8.0, 8.0, 4.6),
            (15.0, 14.0, 8.0, 8.0, 4.6),
            (-15.5, 15.0, 6.5, 7.5, 3.2),
            (15.5, -15.0, 6.5, 7.5, 3.2),
        ]
        for x, z, w, d, h in mesas:
            self.add_stack(x, z, w, d, h, "wall")
            self.add_box(x, z, w * 0.72, d * 0.72, 0.9, y0=h, role="wall2", kind="mesa_top")
            self.add_box(x, z, w * 0.38, d * 0.38, 0.55, y0=h + 0.9, role="crate", kind="mesa_top")
        # central relay tower
        self.add_stack(0.0, -7.5, 3.2, 3.2, 5.2, "wall2")
        self.add_box(0.0, -7.5, 2.4, 2.4, 0.35, y0=5.22, emissive=0.35, solid=False,
                     color=_norm_color(t["accent"]), kind="trim")
        self.add_box(0.0, -7.5, 0.32, 0.32, 1.5, y0=5.5, emissive=1.2, solid=False,
                     color=_norm_color(t["accent2"]), kind="antenna")
        for sx in (-1, 1):
            self.add_box(sx * 2.4, -7.5, 1.2, 2.6, 1.25, "wall")
            self.trim(sx * 2.4, -7.5, 1.3, 2.7, 0.08, y=1.27, emissive=0.55)
        # low cover rocks
        rocks = [
            (8.5, 5.0, 4.2, 2.0, 1.25), (-8.5, 5.0, 4.2, 2.0, 1.25),
            (8.5, -3.0, 2.2, 4.2, 1.35), (-8.5, -3.0, 2.2, 4.2, 1.35),
            (-5.0, 13.0, 2.4, 2.4, 1.8), (5.0, 13.0, 2.4, 2.4, 1.8),
            (-21.5, 6.0, 2.6, 5.0, 2.2), (21.5, 6.0, 2.6, 5.0, 2.2),
            (-22.0, -22.0, 3.2, 3.2, 1.5), (22.0, 22.0, 3.2, 3.2, 1.5),
            (-7.0, 19.8, 2.6, 1.4, 1.15), (7.0, 19.8, 2.6, 1.4, 1.15),
        ]
        for x, z, w, d, h in rocks:
            self.add_box(x, z, w, d, h, "crate", kind="rock")
        # relay pylons at points
        accent = _norm_color(t["accent"])
        accent2 = _norm_color(t["accent2"])
        for i, (x, z) in enumerate(((-15.0, 4.0), (15.0, 4.0))):
            px, pz = x + (3.4 if i == 0 else -3.4), z - 1.2
            self.add_box(px, pz, 0.55, 0.55, 4.4, role="wall2", kind="pylon")
            self.add_box(px, pz, 0.75, 0.75, 0.25, y0=4.42, emissive=1.25, solid=False,
                         color=accent if i == 0 else accent2, kind="trim")
            self.add_box(px, pz, 0.68, 0.68, 0.2, y0=2.5, emissive=1.1, solid=False,
                         color=accent if i == 0 else accent2, kind="trim")
        # glowing sand lines near bases
        for sz in (-1, 1):
            self.add_box(0.0, sz * 15.5, 11.0, 0.18, 0.035, y0=0.02, emissive=0.65,
                         solid=False, color=accent2 if sz > 0 else accent, kind="floorline")
        self._lamps([(-8, -9), (8, 9), (-20, 16), (20, -16)])

    def _build_orbital(self):
        t = self.theme
        # central hub ring (four wall segments with diagonal entrances)
        for sx, sz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if sx:
                x, z = sx * 4.6, 0.0
                b = self.add_box(x, z, 2.0, 10.0, 2.7, "wall", kind="hub")
                self.add_box(x, z, 2.12, 10.12, 0.16, y0=2.72, emissive=0.95, solid=False,
                             color=_norm_color(t["accent"]), kind="trim")
                self.add_box(x, z, 1.85, 9.85, 0.16, y0=0.35, emissive=0.55, solid=False,
                             color=_norm_color(t["accent2"]), kind="trim")
            else:
                x, z = 0.0, sz * 4.6
                b = self.add_box(x, z, 10.0, 2.0, 2.7, "wall", kind="hub")
                self.add_box(x, z, 10.12, 2.12, 0.16, y0=2.72, emissive=0.95, solid=False,
                             color=_norm_color(t["accent"]), kind="trim")
                self.add_box(x, z, 9.85, 1.85, 0.16, y0=0.35, emissive=0.55, solid=False,
                             color=_norm_color(t["accent2"]), kind="trim")
        # diagonally-placed consoles around the hub
        consoles = [
            (9.0, 9.0, 3.6, 1.6, 1.35), (-9.0, 9.0, 3.6, 1.6, 1.35),
            (9.0, -9.0, 3.6, 1.6, 1.35), (-9.0, -9.0, 3.6, 1.6, 1.35),
        ]
        for x, z, w, d, h in consoles:
            self.add_stack(x, z, w, d, h, "crate")
            self.add_box(x, z, w * 0.8, 0.12, 0.3, y0=h * 0.45, emissive=1.05, solid=False,
                         color=_norm_color(t["accent"] if x * z > 0 else t["accent2"]), kind="screen")
        # long lab benches along mid-left/right
        for sx in (-1, 1):
            self.add_box(sx * 18.5, -1.0, 2.0, 7.5, 1.25, "platform", kind="bench")
            self.trim(sx * 18.5, -1.0, 2.1, 7.6, 0.08, y=1.27, emissive=0.6)
            self.add_box(sx * 20.5, 15.0, 4.0, 2.0, 2.4, "wall")
            self.trim(sx * 20.5, 15.0, 4.1, 2.1, 0.1, y=2.42, emissive=0.85)
        # energy pylons
        for sx in (-1, 1):
            for z in (-17.0, 17.0):
                self.add_box(sx * 12.5, z, 1.1, 1.1, 4.8, role="wall2", kind="pylon")
                self.add_box(sx * 12.5, z, 1.3, 1.3, 0.25, y0=1.9, emissive=1.2, solid=False,
                             color=_norm_color(t["accent"]), kind="trim")
                self.add_box(sx * 12.5, z, 1.3, 1.3, 0.25, y0=3.9, emissive=1.2, solid=False,
                             color=_norm_color(t["accent"]), kind="trim")
        # low base rails leaving spawn open
        for sz in (-1, 1):
            self.add_box(-7.5, sz * 18.0, 3.0, 0.8, 1.1, "platform", kind="rail")
            self.add_box(7.5, sz * 18.0, 3.0, 0.8, 1.1, "platform", kind="rail")
            self.add_box(sz * 7.0, sz * 22.8, 2.6, 2.0, 1.5, "crate")
        # floor light strips
        accent = _norm_color(t["accent"])
        for sx in (-1, 1):
            self.add_box(sx * 6.5, 0.0, 0.16, 18.0, 0.035, y0=0.02, emissive=0.8,
                         solid=False, color=accent, kind="floorline")
        self._lamps([(-16, -24), (16, -24), (-16, 24), (16, 24), (-24, 0), (24, 0)])

    def _build_grid(self):
        t = self.theme
        accent = _norm_color(t["accent"])
        accent2 = _norm_color(t["accent2"])
        # lane walls with gaps
        for sx in (-1, 1):
            self.add_box(sx * 8.5, -12.5, 1.2, 9.0, 2.5, "wall", kind="lane")
            self.add_box(sx * 8.5, 12.5, 1.2, 9.0, 2.5, "wall", kind="lane")
            self.trim(sx * 8.5, -12.5, 1.3, 9.1, 0.12, y=2.52, color=accent)
            self.trim(sx * 8.5, 12.5, 1.3, 9.1, 0.12, y=2.52, color=accent2)
            self.add_box(sx * 19.0, 0.0, 1.0, 12.0, 2.2, "wall", kind="lane")
            self.trim(sx * 19.0, 0.0, 1.1, 12.1, 0.12, y=2.22, color=accent2 if sx > 0 else accent)
        # cross cover
        for sz in (-1, 1):
            self.add_box(0.0, sz * 13.0, 5.5, 1.2, 2.5, "wall", kind="cross")
            self.trim(0.0, sz * 13.0, 5.6, 1.3, 0.12, y=2.52, color=accent if sz > 0 else accent2)
            self.add_box(-4.2, sz * 21.5, 2.6, 1.4, 1.4, "crate")
            self.add_box(4.2, sz * 21.5, 2.6, 1.4, 1.4, "crate")
        # neon columns
        for sx in (-1, 1):
            for sz in (-1, 1):
                x, z = sx * 14.5, sz * 8.5
                self.add_box(x, z, 1.3, 1.3, 4.6, "wall2", kind="column")
                self.add_box(x, z, 1.5, 1.5, 0.22, y0=1.5, emissive=1.2, solid=False,
                             color=accent if sx * sz > 0 else accent2, kind="trim")
                self.add_box(x, z, 1.5, 1.5, 0.22, y0=3.4, emissive=1.2, solid=False,
                             color=accent if sx * sz > 0 else accent2, kind="trim")
        # boundary markers at A and C
        for sx, col in ((-1, accent), (1, accent2)):
            self.add_box(sx * 15.0, 9.0, 0.6, 0.6, 3.0, "wall2", kind="pylon")
            self.add_box(sx * 15.0, 9.0, 0.8, 0.8, 0.2, y0=3.02, emissive=1.25, solid=False,
                         color=col, kind="trim")
        # low blocks near center corners
        for sx in (-1, 1):
            for sz in (-1, 1):
                self.add_box(sx * 13.0, sz * 16.0, 2.2, 2.2, 1.2, "crate")
        # floor accent lines
        for sx in (-1, 1):
            self.add_box(sx * 3.2, 0.0, 0.12, 24.0, 0.035, y0=0.02, emissive=0.75,
                         solid=False, color=accent if sx < 0 else accent2, kind="floorline")
        self._lamps([(-13, -17), (13, 17), (-13, 17), (13, -17)])

    # -------------------------------------------------------------- finalize
    def _finalize(self):
        # remove anything that blocks the flag bases / spawn points / control points
        keepout = []
        for p in self.flag_bases.values():
            keepout.append((p[0], p[2], 2.4))
        for c in self.control_points:
            keepout.append((c["pos"][0], c["pos"][2], 2.9))
        for p in self.spawns["blue"] + self.spawns["red"]:
            keepout.append((p[0], p[2], 1.4))
        # we do not delete level geometry; layouts were authored with these clear.
        # filter FFA spawns and build waypoints in free space
        ffa = []
        for x, y, z, yaw in self.spawns["ffa"]:
            if self.is_free(x, z, 0.7, 1.9) and self._inside_arena(x, z, 2.0):
                ffa.append((x, y, z, yaw))
        # extra ring spawns to guarantee enough options
        for i in range(12):
            a = (i + 0.5) / 12.0 * math.tau
            x, z = math.sin(a) * 21.0, math.cos(a) * 21.0
            if self.is_free(x, z, 0.7, 1.9) and all(
                (x - p[0]) ** 2 + (z - p[2]) ** 2 > 9.0 for p in ffa
            ):
                ffa.append((x, 0.0, z, a + math.pi))
        self.spawns["ffa"] = ffa or [(0.0, 0.0, 24.0, 0.0)]
        # filter team spawns to be free; if not free keep first as fallback
        for team in ("blue", "red"):
            valid = [s for s in self.spawns[team] if self.is_free(s[0], s[2], 0.55, 1.9)]
            self.spawns[team] = valid or self.spawns[team][:1]

        waypoints = []
        for gx in range(-20, 21, 10):
            for gz in range(-20, 21, 10):
                if self.is_free(gx, gz, 0.7, 1.9) and self._inside_arena(gx, gz, 1.0):
                    waypoints.append((float(gx), float(gz)))
        for c in self.control_points:
            x, z = c["pos"][0], c["pos"][2]
            if self.is_free(x, z, 0.6, 1.9):
                waypoints.append((x, z))
        # de-duplicate
        uniq = []
        for p in waypoints:
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 1.0 for q in uniq):
                uniq.append(p)
        self.waypoints = uniq or [(0.0, 0.0)]

    def _build_points(self):
        candidates = [
            (-20.0, 8.0, "health"), (20.0, 8.0, "ammo"),
            (-20.0, -8.0, "ammo"), (20.0, -8.0, "health"),
            (-8.0, 20.0, "ammo"), (8.0, 20.0, "health"),
            (-8.0, -20.0, "health"), (8.0, -20.0, "ammo"),
            (0.0, 10.0, "health"), (0.0, -10.0, "ammo"),
        ]
        spots = []
        for x, z, kind in candidates:
            if self.is_free(x, z, 0.55, 1.2) and self._inside_arena(x, z, 2.0):
                spots.append((float(x), 0.0, float(z), kind))
        self.pickup_spots = spots

    # ------------------------------------------------------------- queries
    def _inside_arena(self, x, z, margin=0.0):
        return abs(x) < ARENA_LIMIT - margin and abs(z) < ARENA_LIMIT - margin

    def is_free(self, x, z, radius=0.4, height=1.8, at_y=0.0):
        """True if a vertical cylinder at (x,z) does not overlap any solid box."""
        x0, x1 = x + radius, x - radius
        z0, z1 = z + radius, z - radius
        low = at_y + 0.55
        high = at_y + height
        for b, mnx, mny, mnz, mxx, mxy, mxz in self._solid_pairs:
            if mxy <= low or mny >= high:
                continue
            if x0 > mnx and x1 < mxx and z0 > mnz and z1 < mxz:
                return False
        return True

    def raycast(self, origin, direction, max_dist=200.0):
        """Return (t, normal, box) for the nearest solid box hit.

        Performance-critical (used by every hitscan pellet and AI line of
        sight), so the slab test is inlined with plain floats and early-outs.
        """
        ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
        dx, dy, dz = float(direction[0]), float(direction[1]), float(direction[2])
        best_t = float(max_dist)
        best_n = None
        best_box = None
        ix = 1.0 / dx if abs(dx) > 1e-9 else 0.0
        iy = 1.0 / dy if abs(dy) > 1e-9 else 0.0
        iz = 1.0 / dz if abs(dz) > 1e-9 else 0.0
        for pair in self._solid_pairs:
            b, mnx, mny, mnz, mxx, mxy, mxz = pair
            tmin = 0.0
            tmax = best_t
            axis = -1
            sgn = 1.0
            if ix == 0.0:
                if ox < mnx or ox > mxx:
                    continue
            else:
                t1 = (mnx - ox) * ix
                t2 = (mxx - ox) * ix
                s = -1.0
                if t1 > t2:
                    t1, t2 = t2, t1
                    s = 1.0
                if t1 > tmin:
                    tmin = t1
                    axis = 0
                    sgn = s
                if t2 < tmax:
                    tmax = t2
                if tmin > tmax:
                    continue
            if iy == 0.0:
                if oy < mny or oy > mxy:
                    continue
            else:
                t1 = (mny - oy) * iy
                t2 = (mxy - oy) * iy
                s = -1.0
                if t1 > t2:
                    t1, t2 = t2, t1
                    s = 1.0
                if t1 > tmin:
                    tmin = t1
                    axis = 1
                    sgn = s
                if t2 < tmax:
                    tmax = t2
                if tmin > tmax:
                    continue
            if iz == 0.0:
                if oz < mnz or oz > mxz:
                    continue
            else:
                t1 = (mnz - oz) * iz
                t2 = (mxz - oz) * iz
                s = -1.0
                if t1 > t2:
                    t1, t2 = t2, t1
                    s = 1.0
                if t1 > tmin:
                    tmin = t1
                    axis = 2
                    sgn = s
                if t2 < tmax:
                    tmax = t2
                if tmin > tmax:
                    continue
            if axis < 0 or tmin < 0.0 or tmin >= best_t:
                continue
            best_t = tmin
            if axis == 0:
                best_n = (sgn, 0.0, 0.0)
            elif axis == 1:
                best_n = (0.0, sgn, 0.0)
            else:
                best_n = (0.0, 0.0, sgn)
            best_box = b
        if best_box is None:
            return float(max_dist), None, None
        return best_t, best_n, best_box

    def line_of_sight(self, a, b, margin=0.1):
        dx = float(b[0]) - float(a[0])
        dy = float(b[1]) - float(a[1])
        dz = float(b[2]) - float(a[2])
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist < 1e-4:
            return True
        inv = 1.0 / dist
        _, _, box = self.raycast(a, (dx * inv, dy * inv, dz * inv), dist - margin)
        return box is None

    def clamp_to_arena(self, pos):
        lim = ARENA_LIMIT - 0.4
        pos[0] = max(-lim, min(lim, pos[0]))
        pos[2] = max(-lim, min(lim, pos[2]))

    def box_bounds_for_render(self):
        return self.boxes


def build_world(level_id: str) -> World:
    return World(level_id)


def build_all_backdrops() -> dict:
    return {lv["id"]: World(lv["id"]) for lv in LEVELS}
