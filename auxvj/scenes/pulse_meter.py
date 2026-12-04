"""Graphic-equaliser bars with falling peak lines, on long-memory levels.

Each bar is a band of the raw spectrum against its own reference, which only
moves while a kick is playing and lets go over about a minute -- so a break
shows short bars instead of climbing back to full height the way the 15 s
normalised spectrum does. The bass bars ride the kick envelope: up on each
kick, down before the next.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import Features
from ..canvas import Canvas
from .base import Scene
from .pulse_common import KickWatch, calm, gain, period

#: A band's reference falls with this time constant (s), and only with a kick.
REF_TAU = 45.0
#: Bars let go with this time constant (s); they rise at once.
RELEASE_TAU = 0.08
#: Peak line: held this share of a beat, then falls this much per beat.
HOLD_BEATS, FALL_PER_BEAT = 0.25, 0.4
#: Share of the bars (from the left) that follow the kick envelope.
BASS_SHARE = 0.2


class PulseMeter(Scene):
    name = "pulse_meter"
    motion_fx = False
    blurb = "eq bars + peak hold, long-memory levels"

    def setup(self) -> None:
        self.nb = int(np.clip(self.cols // 6, 16, 48))
        self.ref: np.ndarray | None = None
        self.val = np.zeros(self.nb, np.float32)
        self.peak = np.zeros(self.nb, np.float32)
        self.peak_age = np.zeros(self.nb, np.float32)
        self.kicks = KickWatch()
        # Which bar each column belongs to, and whether it is a gap.
        w = self.cols / self.nb
        c = np.arange(self.cols)
        self.bar_of = np.minimum((c / w).astype(np.int32), self.nb - 1)
        self.gap = (c - self.bar_of * w) >= w - 1.0
        self.row_up = (self.rows - 1 - np.arange(self.rows, dtype=np.float32))[:, None]
        self.segment_gap = (np.arange(self.rows)[::-1] % 3 == 2)[:, None]
        self.bass_w = np.clip(1.0 - np.arange(self.nb) / max(1.0, BASS_SHARE * self.nb), 0, 1)

    def levels(self, f: Features, dt: float) -> np.ndarray:
        """0..1 per bar from the raw spectrum, against the kicked reference."""
        raw = np.asarray(f.raw_bands, np.float32)
        lin = np.expm1(np.interp(np.linspace(0, len(raw) - 1, self.nb),
                                 np.arange(len(raw)), raw)).astype(np.float32)
        kicked = f.kick_hold > 0.02 or f.section in ("groove", "drop")
        if self.ref is None:
            self.ref = np.maximum(lin, 1e-4)
        elif kicked:
            self.ref = np.maximum(lin, self.ref * math.exp(-dt / REF_TAU))
        v = np.clip(lin / np.maximum(self.ref, 1e-4), 0.0, 1.0) ** 0.8
        v *= 0.3 + 0.7 * gain(f)
        if not calm(f):
            v *= 0.6 + 0.4 * f.kick          # the whole mix ducks between kicks
        return np.maximum(v * (1.0 - 0.6 * self.bass_w), self.bass_w * f.drive)

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        self.kicks.new_kicks(f)
        target = self.levels(f, dt)
        rel = 1.0 - math.exp(-dt / RELEASE_TAU)
        self.val = np.where(target > self.val, target, self.val + (target - self.val) * rel)

        p = period(f)
        up = self.val >= self.peak
        self.peak_age = np.where(up, 0.0, self.peak_age + dt)
        falling = self.peak_age > HOLD_BEATS * p
        self.peak = np.where(up, self.val,
                             np.where(falling, self.peak - FALL_PER_BEAT * dt / p, self.peak))
        self.peak = np.maximum(self.peak, self.val)

        h = self.rows - 1
        height = self.val[self.bar_of][None, :] * h
        lit = (self.row_up < height) & ~self.segment_gap & ~self.gap[None, :]
        frac = self.row_up / max(h, 1)
        inten = np.where(lit, 0.45 + 0.55 * frac, 0.0)
        cap = np.abs(self.row_up - self.peak[self.bar_of][None, :] * h) < 0.6
        inten = np.where(cap & ~self.gap[None, :], 1.0, inten)
        inten *= 0.8 + 0.2 * f.drop_glow
        tone = np.broadcast_to(frac, inten.shape).astype(np.float32)
        canvas.draw_field(np.clip(inten, 0, 1).astype(np.float32), tone.copy(), blend="set")
