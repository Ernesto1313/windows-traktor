"""A tunnel that moves one ring forward on each kick.

Between kicks it stands still; in a break it creeps. The step itself is
quick but eased, and the ring it brings closest lights up for a moment --
the hit lives in that ring, the rest of the tunnel only follows the floor.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene, coords
from .pulse_common import KickWatch, calm, floor, period

#: Rings per unit of depth; one kick moves one ring.
RINGS = 1.5
#: The step eases in with this share of a beat as time constant.
STEP_BEATS = 0.08
#: In a break the tunnel creeps forward this many rings per second.
CREEP = 0.15
#: The flash on the stepping ring falls to 1/e in this share of a beat.
FLASH_BEATS = 0.25


class PulseTunnel(Scene):
    name = "pulse_tunnel"
    motion_fx = False
    blurb = "tunnel, one step per kick"

    def setup(self) -> None:
        self.xx, self.yy = coords(self.rows, self.cols, self.ctx.cell_aspect)
        r = np.maximum(np.sqrt(self.xx ** 2 + self.yy ** 2), 0.04)
        self.depth = (1.0 / r).astype(np.float32)
        self.ang = ((np.arctan2(self.yy, self.xx) / (2 * np.pi)) + 0.5).astype(np.float32)
        self.vignette = np.clip(r * 2.2, 0.0, 1.0).astype(np.float32)
        self.outer = np.clip((r - 0.6) / 0.5, 0.0, 1.0).astype(np.float32)
        self.z = 0.0
        self.z_to = 0.0
        self.flash = 0.0
        self.kicks = KickWatch()

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        p = period(f)
        n = self.kicks.new_kicks(f)
        if n:
            self.z_to = math.floor(self.z_to + 1e-6) + min(n, 2)
            self.flash = max(self.flash, f.drive_hold)
        if calm(f):
            self.z_to += CREEP * dt
        self.z += (self.z_to - self.z) * (1.0 - math.exp(-dt / (STEP_BEATS * p)))
        self.flash *= math.exp(-dt / (FLASH_BEATS * p))

        zz = self.depth * RINGS - self.z
        ring = 0.5 + 0.5 * np.cos(zz * 2 * np.pi)
        stripe = 0.5 + 0.5 * np.cos(self.ang * 2 * np.pi * 8 + 0.05 * self.t)
        body = (0.6 * ring + 0.4 * stripe) * self.vignette * floor(f) * 1.3
        if not calm(f):
            body *= 0.55 + 0.45 * f.kick           # the tunnel breathes with the kick
        # The ring nearest the viewer carries the kick.
        near = np.exp(-((zz - np.round(zz)) / 0.12) ** 2) * self.outer
        inten = np.maximum(body, near * self.flash)
        tone = np.mod(zz * 0.25, 1.0).astype(np.float32)
        canvas.draw_field(np.clip(inten, 0, 1).astype(np.float32), tone, blend="set")
