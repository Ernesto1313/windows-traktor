"""The perspective floor, pulse version: one tile closer per kick.

The grid holds still between kicks and steps forward on each, with a bright
line racing from the horizon on the floor (the lower half only, never the
whole screen). In a break it slides slowly and dims to its floor.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene
from .pulse_common import KickWatch, calm, floor, period

#: The step eases in with this share of a beat; a break creeps this fast (tiles/s).
STEP_BEATS, CREEP = 0.1, 0.25
#: The racing line falls to 1/e in this share of a beat.
LINE_BEATS = 0.35


class PulseGrid(Scene):
    name = "pulse_grid"
    motion_fx = False
    blurb = "floor grid, one tile per kick"

    def setup(self) -> None:
        horizon = self.rows * 0.42
        dy = np.arange(self.rows, dtype=np.float32) - horizon
        self.below = (dy > 0)[:, None]
        self.depth = (1.0 / np.maximum(np.abs(dy), 0.8))[:, None]
        cx = (self.cols - 1) * 0.5
        self.xs = (np.arange(self.cols, dtype=np.float32)[None, :] - cx)
        self.fade = (np.clip(np.abs(dy) / (self.rows * 0.4), 0, 1) ** 0.7)[:, None]
        self.z = 0.0
        self.z_to = 0.0
        self.line = 0.0
        self.line_age = math.inf
        self.kicks = KickWatch()

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        p = period(f)
        n = self.kicks.new_kicks(f)
        if n:
            self.z_to = math.floor(self.z_to + 1e-6) + min(n, 2)
            self.line, self.line_age = f.drive_hold, 0.0
        if calm(f):
            self.z_to += CREEP * dt
        self.z += (self.z_to - self.z) * (1.0 - math.exp(-dt / (STEP_BEATS * p)))
        self.line_age += dt

        wz = self.depth * 10.0 - self.z
        h = np.clip(1.0 - np.abs(np.sin(wz * np.pi)) * 1.8, 0, 1) ** 0.7
        wx = self.xs * self.depth * 0.5
        v = np.clip(1.0 - np.abs(np.sin(wx * np.pi)) * 1.6, 0, 1) ** 0.7
        base = np.maximum(h, v * 0.85) * self.fade * (0.12 + 1.3 * floor(f))
        if not calm(f):
            base *= 0.6 + 0.4 * f.kick
        field = np.where(self.below, base, base * 0.35)

        # The kick's line: from the horizon toward the viewer, on the floor.
        if math.isfinite(self.line_age):
            beats = self.line_age / p
            front = 1.0 - min(1.0, beats * 1.4)              # depth units, 1 = horizon
            near = np.exp(-((self.depth / self.depth.max() - front * 0.5) / 0.03) ** 2)
            amp = self.line * math.exp(-beats / LINE_BEATS)
            field = np.maximum(field, np.where(self.below, near * amp, 0.0) * self.fade)
        tone = np.clip(0.3 + 0.5 * self.fade + 0.2 * f.drop_glow, 0, 1)
        canvas.draw_field(np.clip(field, 0, 1).astype(np.float32),
                          np.broadcast_to(tone, field.shape).astype(np.float32), blend="set")
