"""Photosensitivity guard: no full-screen flashing faster than 3 Hz.

The rule (after WCAG 2.3.1 / the broadcast "general flash" test): a flash is
the screen's mean luminance rising by FLASH_DELTA or more (of full white, in
linear light) after it had settled; such rises are at least MIN_GAP apart,
so there are never more than three a second.

The screen's *mean* is what is measured, so a strong hit in one region -- a
ring, a bar, a corner -- moves it little and passes untouched; only changes
of the whole picture are held. A rise that comes too soon is not refused,
just capped: the frame is dimmed so its mean stays just under the threshold
until the gap has passed.

Runs on every frame, whatever the scene, after the post-FX: the strobe, a
transition flash and the pulse scenes all go through it.
"""

from __future__ import annotations

import math

import numpy as np

#: Mean luminance rise (0..1, linear light) that counts as a flash.
FLASH_DELTA = 0.10
#: Minimum time between two flashes (s): 3 per second at most.
MIN_GAP = 1.0 / 3.0
#: The mean is measured on every STRIDE-th pixel in each direction.
STRIDE = 8

#: sRGB byte -> linear light.
_LIN = ((np.arange(256, dtype=np.float32) / 255.0) ** 2.2).astype(np.float32)
_W = np.array([0.2126, 0.7152, 0.0722], np.float32)


def mean_luminance(frame: np.ndarray) -> float:
    sub = frame[::STRIDE, ::STRIDE]
    return float((_LIN[sub] @ _W).mean())


class FlashGuard:
    def __init__(self, delta: float = FLASH_DELTA, gap: float = MIN_GAP):
        self.delta = delta
        self.gap = gap
        self._lo: float | None = None
        self._hi = 0.0
        self._high = False
        self._last_flash = -math.inf
        #: Frames dimmed so far (for the HUD and tests).
        self.limited = 0

    def apply(self, frame: np.ndarray, now: float) -> np.ndarray:
        lum = mean_luminance(frame)
        if self._lo is None:
            self._lo = self._hi = lum
            return frame
        if self._high:
            self._hi = max(self._hi, lum)
            if lum <= self._hi - self.delta:
                self._high, self._lo = False, lum
            return frame
        self._lo = min(self._lo, lum)
        if lum < self._lo + self.delta:
            return frame
        if now - self._last_flash >= self.gap:
            self._last_flash = now
            self._high, self._hi = True, lum
            return frame
        # Too soon after the last flash: hold the mean just under the line.
        target = self._lo + 0.9 * self.delta
        scale = (target / max(lum, 1e-6)) ** (1.0 / 2.2)   # bytes are ~gamma 2.2
        self.limited += 1
        return (frame.astype(np.float32) * scale).astype(np.uint8)
