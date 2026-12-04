"""The build as a gauge: it fills with tension, the roll speeds up, the drop
blows it apart.

A bar across the middle fills from the left as `tension` climbs. Around it a
ring of 16 segments ticks the roll: quarters at first, then eighths, then
sixteenths as the tension rises, each tick lighting the next segment (small
regions, so even sixteenths never flash the screen). On the drop the bar
bursts into particles that fly out and fade. Outside a build the bar beats
with the kick (drive) and the ring advances one segment per kick; in a
break only their dim outlines remain.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene, coords, scatter
from .pulse_common import KickWatch, calm, floor, period, roll_division, roll_tick

SEGMENTS = 16
#: A lit segment fades with this time constant (share of its tick).
TICK_FADE = 0.6
#: Particles on the drop, their speed (screen heights per second) and life (s).
N_PARTICLES, SPEED, LIFE = 900, 1.4, 1.6


class PulseBuild(Scene):
    name = "pulse_build"
    motion_fx = False
    blurb = "build gauge: fills, rolls faster, bursts"

    def setup(self) -> None:
        self.xx, self.yy = coords(self.rows, self.cols, self.ctx.cell_aspect)
        r = np.sqrt(self.xx ** 2 + self.yy ** 2)
        ang = np.mod(np.arctan2(self.yy, self.xx) / (2 * np.pi) + 0.25, 1.0)
        self.seg = np.minimum((ang * SEGMENTS).astype(np.int32), SEGMENTS - 1)
        on_ring = (np.abs(r - 0.72) < 0.07) & (np.mod(ang * SEGMENTS, 1.0) < 0.8)
        self.ring = on_ring
        self.ring_edge = np.abs(r - 0.72) < 0.075
        xmax = float(np.abs(self.xx).max())
        self.bar_x = np.clip((self.xx / max(xmax, 1e-6) + 0.55) / 1.1, -1, 2)
        self.bar = (np.abs(self.yy) < 0.1) & (self.bar_x >= 0) & (self.bar_x <= 1)
        self.bar_edge = ((np.abs(np.abs(self.yy) - 0.12) < 0.03) & (self.bar_x >= -0.01)
                         & (self.bar_x <= 1.01))
        self.lit = np.zeros(SEGMENTS, np.float32)
        self.tick = -1
        self.fill = 0.0
        self.kicks = KickWatch()
        self.px = self.py = self.pvx = self.pvy = np.zeros(0, np.float32)
        self.page = np.zeros(0, np.float32)

    def _burst(self) -> None:
        rng = self.ctx.rng
        n = N_PARTICLES
        cx, cy = self.cols / 2.0, self.rows / 2.0
        self.px = (cx + (rng.random(n) - 0.5) * self.cols * 0.6).astype(np.float32)
        self.py = (cy + (rng.random(n) - 0.5) * self.rows * 0.15).astype(np.float32)
        a = rng.random(n) * 2 * np.pi
        v = SPEED * self.rows * (0.3 + 0.7 * rng.random(n))
        aspect = 1.0 / max(self.ctx.cell_aspect, 1e-3)
        self.pvx = (np.cos(a) * v * aspect).astype(np.float32)
        self.pvy = (np.sin(a) * v).astype(np.float32)
        self.page = np.zeros(n, np.float32)

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        p = period(f)
        kicks = self.kicks.new_kicks(f)
        building = f.section == "build"
        if self.kicks.dropped(f):
            self._burst()
            self.fill = 0.0

        # The roll: one segment per tick.
        div = roll_division(f.tension) if building else 1
        if building:
            tick = roll_tick(f)
            if tick != self.tick:
                self.tick = tick
                self.lit[tick % SEGMENTS] = 0.4 + 0.6 * f.tension
            target = f.tension
        else:
            if kicks and f.drop_glow > 0.25:
                self.lit[:] = np.maximum(self.lit, f.drive_hold)    # the drop: the whole ring
            elif kicks:
                self.tick += 1
                self.lit[self.tick % SEGMENTS] = max(f.drive_hold, 0.1)
            target = 0.0 if calm(f) else f.drive
        self.lit *= math.exp(-dt / (TICK_FADE * p / div))
        k = 1.0 - math.exp(-dt / (0.04 if target > self.fill else 0.12))
        self.fill += (target - self.fill) * k

        base = floor(f)
        outline = 0.12 + 0.5 * base
        field = np.zeros((self.rows, self.cols), np.float32)
        field[self.bar_edge] = outline
        field[self.ring_edge & ~self.ring] = outline * 0.5
        segs = self.lit[self.seg]
        field = np.where(self.ring, np.maximum(outline * 0.6, segs), field)
        full = self.bar & (self.bar_x <= self.fill)
        bright = (0.35 + 0.65 * f.tension if building
                  else min(1.0, 0.35 + 0.65 * self.fill + 0.3 * f.drop_glow))
        field = np.where(full, bright, field)

        if self.page.size:
            self.page += dt
            self.px += self.pvx * dt
            self.py += self.pvy * dt
            alive = self.page < LIFE
            self.px, self.py = self.px[alive], self.py[alive]
            self.pvx, self.pvy, self.page = self.pvx[alive], self.pvy[alive], self.page[alive]
            w = (1.0 - self.page / LIFE) ** 1.5
            field = np.maximum(field, np.clip(scatter(self.rows, self.cols, self.py, self.px, w),
                                              0, 1))
        tone = np.clip(0.2 + 0.8 * field, 0, 1).astype(np.float32)
        canvas.draw_field(np.clip(field, 0, 1).astype(np.float32), tone, blend="set")
