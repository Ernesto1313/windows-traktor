"""An oscilloscope: a hairline when it is calm, a thick trace on each kick.

The trace's height is the waveform against the loudest it has been while a
kick played, so a break draws a small, quiet line; its thickness and
brightness are the kick's drive, swelling on the hit and thinning before
the next one.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene
from .pulse_common import floor, gain

#: The amplitude reference lets go with this time constant (s), only with a kick.
REF_TAU = 30.0
#: Half-thickness in rows: calm, and added at full drive.
THIN, THICK = 0.35, 3.5


class PulseScope(Scene):
    name = "pulse_scope"
    motion_fx = False
    blurb = "scope: hairline in calm, thick on the kick"

    def setup(self) -> None:
        self.yv = np.arange(self.rows, dtype=np.float32)[:, None]
        self.ref = 0.0
        self.persist = np.zeros((self.rows, self.cols), np.float32)

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        w = np.asarray(f.waveform, np.float32)
        if w.size < 2:
            canvas.draw_field(np.zeros((self.rows, self.cols), np.float32), blend="set")
            return
        peak = float(np.abs(w).max())
        if f.kick_hold > 0.02 or self.ref <= 0.0:
            self.ref = max(peak, self.ref * math.exp(-dt / REF_TAU), 1e-4)
        y = np.interp(np.linspace(0, w.size - 1, self.cols + 1), np.arange(w.size), w)
        y = np.clip(y / self.ref, -1.0, 1.0)
        centre = (self.rows - 1) / 2.0
        py = centre - y * (self.rows * 0.42)
        lo = np.minimum(py[:-1], py[1:])[None, :]
        hi = np.maximum(py[:-1], py[1:])[None, :]
        dist = np.maximum(np.maximum(lo - self.yv, self.yv - hi), 0.0)
        push = max(f.drive, 0.4 * f.tension if f.section == "build" else 0.0)
        half = THIN + THICK * push
        line = np.clip(1.0 + half - dist, 0.0, 1.0)
        line *= 0.25 + 0.35 * gain(f) + 0.4 * push
        self.persist = np.maximum(self.persist * 0.55, line)
        out = np.clip(self.persist, 0, 1).astype(np.float32)
        tone = np.clip(0.3 + 0.7 * out * (0.5 + 0.5 * f.drive), 0, 1).astype(np.float32)
        canvas.draw_field(out, tone, blend="set")
