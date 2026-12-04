"""One shockwave per kick, gone before the next; dark in between.

A ring's strength is the kick's drive, so a break (no kick) is an empty
screen with a faint breathing core, a groove fires steady rings, and a drop
-- while drop_glow lasts -- fires a burst of several on every kick.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene, coords
from .pulse_common import KickWatch, floor, period, roll_tick

MAX_RINGS = 24
#: A ring reaches this radius (1 = half the screen's height) in one beat.
REACH = 1.9
#: ...and its strength falls to 1/e in this share of a beat.
FADE_BEATS = 0.42
#: In a drop, each kick fires this many rings, this share of a beat apart.
DROP_RINGS, DROP_STAGGER = 3, 0.125


class PulseRings(Scene):
    name = "pulse_rings"
    motion_fx = False
    blurb = "a ring per kick, bursts on the drop"

    def setup(self) -> None:
        self.xx, self.yy = coords(self.rows, self.cols, self.ctx.cell_aspect)
        self.r = np.sqrt(self.xx ** 2 + self.yy ** 2).astype(np.float32)
        self.age = np.full(MAX_RINGS, np.inf, np.float32)     # s; < 0 = not yet
        self.amp = np.zeros(MAX_RINGS, np.float32)
        self.kicks = KickWatch()
        self.tick = -1

    def _spawn(self, amp: float, delay: float) -> None:
        i = int(np.argmax(self.age))                           # the oldest slot
        self.age[i] = -delay
        self.amp[i] = amp

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        p = period(f)
        self.age += dt
        for _ in range(min(self.kicks.new_kicks(f), 2)):
            amp = max(f.drive_hold, 0.05)
            n = DROP_RINGS if f.drop_glow > 0.25 else 1
            for k in range(n):
                self._spawn(amp * (1.0 - 0.25 * k), k * DROP_STAGGER * p)

        if f.section == "build":
            # No kick in a build: the roll fires small, quick rings instead.
            tick = roll_tick(f)
            if tick != self.tick:
                self.tick = tick
                self._spawn(0.12 + 0.38 * f.tension, 0.0)
        live = (self.age >= 0) & np.isfinite(self.age)
        field = np.zeros((self.rows, self.cols), np.float32)
        idx = np.flatnonzero(live)
        if idx.size:
            beats = self.age[idx] / p
            rad = REACH * beats
            strength = self.amp[idx] * np.exp(-beats / FADE_BEATS)
            width = 0.04 + 0.08 * self.amp[idx] + 0.05 * f.drop_glow
            d = self.r[None] - rad[:, None, None]
            ring = np.exp(-(d * d) / (2.0 * (width ** 2)[:, None, None]))
            field = np.minimum(1.0, 1.4 * (ring * strength[:, None, None]).max(axis=0))
        self.age[self.amp * np.exp(-self.age / p / FADE_BEATS) < 0.005] = np.inf

        # The core: a small disc that breathes slowly at the floor's level.
        core = np.exp(-(self.r / 0.18) ** 2) * floor(f) * (0.7 + 0.3 * math.sin(self.t * 0.8))
        field = np.maximum(field, core.astype(np.float32))
        tone = np.clip(0.25 + 0.75 * field, 0, 1).astype(np.float32)
        canvas.draw_field(np.clip(field, 0, 1), tone, blend="set")
