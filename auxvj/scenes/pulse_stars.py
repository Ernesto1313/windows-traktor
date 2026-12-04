"""The starfield, pulse version: a jump forward on each kick, a drift in a break.

Speed is a slow cruise set by the level plus an impulse per kick (its
drive) that has spent itself before the next one; stars streak only during
the jump. In a break the field barely moves.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene, scatter
from .pulse_common import KickWatch, calm, floor, period

N = 2200
#: Cruise speed: calm, and with the level at 1.
CRUISE_CALM, CRUISE = 0.03, 0.12
#: A kick at full drive adds this speed, decaying in this share of a beat.
JUMP, JUMP_BEATS = 4.0, 0.18


class PulseStars(Scene):
    name = "pulse_stars"
    motion_fx = False
    blurb = "starfield: a jump per kick"

    def setup(self) -> None:
        rng = self.ctx.rng
        self.ar = (self.cols * self.ctx.cell_aspect) / max(self.rows, 1)
        self.x = (rng.uniform(-1, 1, N) * self.ar).astype(np.float32)
        self.y = rng.uniform(-1, 1, N).astype(np.float32)
        self.z = rng.uniform(0.05, 1.0, N).astype(np.float32)
        self.jump = 0.0
        self.kicks = KickWatch()

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        p = period(f)
        if self.kicks.new_kicks(f):
            self.jump = max(self.jump, JUMP * f.drive_hold)
        self.jump *= math.exp(-dt / (JUMP_BEATS * p))
        cruise = CRUISE_CALM if calm(f) else CRUISE * (0.4 + 0.6 * f.level)
        if f.section == "build":
            cruise += 0.15 * f.tension ** 2           # the build accelerates
        speed = cruise + self.jump
        prev = self.z.copy()
        self.z -= speed * dt
        gone = self.z < 0.04
        if gone.any():
            rng, n = self.ctx.rng, int(gone.sum())
            self.x[gone] = (rng.uniform(-1, 1, n) * self.ar).astype(np.float32)
            self.y[gone] = rng.uniform(-1, 1, n).astype(np.float32)
            self.z[gone] = 1.0
            prev[gone] = 1.0

        cx, cy = self.cols / 2.0, self.rows / 2.0

        def project(z):
            zz = np.maximum(z, 0.04)
            return cy + self.y / zz * cy, cx + (self.x / zz / self.ar) * cx

        bright = (0.2 + 0.8 * np.clip(1.0 - self.z, 0, 1) ** 1.5) * (0.45 + 1.6 * floor(f))
        r1, c1 = project(self.z)
        field = scatter(self.rows, self.cols, r1, c1, bright)
        if self.jump > 0.3:
            r0, c0 = project(prev)
            for a in (0.3, 0.6):
                field += scatter(self.rows, self.cols, r0 + (r1 - r0) * a, c0 + (c1 - c0) * a,
                                 bright * 0.5 * (1.0 - a) * min(1.0, self.jump / JUMP))
        canvas.draw_field(np.clip(field, 0, 1).astype(np.float32), blend="set")
