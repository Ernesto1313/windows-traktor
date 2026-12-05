"""Animated transitions between two clips, both on screen while it runs.

Each one is render(a, b, t): `a` the clip going out, `b` the one coming in,
both uint8 BGR frames of the same size, t from 0 to 1. Random choices (a
direction, the order squares turn) are made once in begin(), so a transition
does not flicker between choices from frame to frame.
"""

from __future__ import annotations

import math

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def _mix(a: np.ndarray, b: np.ndarray, m: np.ndarray) -> np.ndarray:
    """a where m is 0, b where m is 1; m a float32 (h, w) mask."""
    if cv2 is not None:
        m = np.ascontiguousarray(m, np.float32)
        return cv2.blendLinear(b, a, m, 1.0 - m)
    return (a * (1.0 - m[..., None]) + b * m[..., None]).astype(np.uint8)


def _fade(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    if cv2 is not None:
        return cv2.addWeighted(a, 1.0 - k, b, k, 0.0)
    return (a * (1.0 - k) + b * k).astype(np.uint8)


def _scale(img: np.ndarray, k: float) -> np.ndarray:
    if cv2 is not None:
        return cv2.convertScaleAbs(img, alpha=k)
    return (img * k).astype(np.uint8)


def _warp(img: np.ndarray, scale: float, angle: float = 0.0,
          dx: float = 0.0, dy: float = 0.0) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, max(scale, 1e-3))
    m[0, 2] += dx
    m[1, 2] += dy
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT)


def _edge(v: np.ndarray, at: float, soft: float) -> np.ndarray:
    """1 where v < at, 0 beyond at + soft, a ramp between."""
    return np.clip((at - v) / soft + 1.0, 0.0, 1.0).astype(np.float32)


class Transitions:
    """All the transitions for one frame size."""

    NAMES = ("crossfade", "black", "wipe_left", "wipe_right", "wipe_up", "wipe_down",
             "wipe_diag", "push", "slide", "zoom_in", "zoom_out", "iris", "blinds",
             "checker", "dissolve", "glitch", "spin")

    def __init__(self, w: int, h: int, rng: np.random.Generator | None = None):
        self.w, self.h = w, h
        self.rng = rng if rng is not None else np.random.default_rng()
        x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        self.x = np.broadcast_to(x, (h, w))
        self.y = np.broadcast_to(y, (h, w))
        aspect = w / max(h, 1)
        cx, cy = (x - 0.5) * aspect, (y - 0.5)
        self.r = np.sqrt(cx * cx + cy * cy) / math.sqrt(0.25 * aspect * aspect + 0.25)
        self.name = "crossfade"
        self.p: dict = {}

    def pick(self, prev: str | None = None) -> str:
        names = [n for n in self.NAMES if n != prev]
        return names[int(self.rng.integers(len(names)))]

    def begin(self, name: str) -> None:
        """Fix the random parts of the transition about to run."""
        rng, h, w = self.rng, self.h, self.w
        self.name = name
        p = {"dir": int(rng.integers(4)), "flip": bool(rng.integers(2))}
        if name == "checker":
            cs = max(1, w // 10)                                # square cells
            order = rng.random((-(-h // cs), -(-w // cs))).astype(np.float32)
            p["order"] = np.ascontiguousarray(np.kron(order, np.ones((cs, cs), np.float32))[:h, :w])
        elif name == "dissolve":
            small = rng.random((max(1, h // 4), max(1, w // 4))).astype(np.float32)
            p["noise"] = (cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
                          if cv2 is not None else np.kron(small, np.ones((4, 4)))[:h, :w])
        elif name == "glitch":
            bands = int(rng.integers(12, 24))
            edges = np.sort(rng.choice(np.arange(1, h), bands - 1, replace=False))
            p["bands"] = np.split(np.arange(h), edges)
            p["when"] = rng.random(bands) * 0.7 + 0.15         # when each band flips
            p["shift"] = rng.uniform(-0.25, 0.25, bands) * w
        self.p = p

    def render(self, a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
        t = min(1.0, max(0.0, t))
        return getattr(self, "_" + self.name)(a, b, t)

    # -- the transitions --------------------------------------------------------
    def _crossfade(self, a, b, t):
        return _fade(a, b, ease(t))

    def _black(self, a, b, t):
        return _scale(a, 1.0 - ease(t * 2.0)) if t < 0.5 else _scale(b, ease(t * 2.0 - 1.0))

    def _wipe(self, a, b, t, v):
        soft = 0.06
        return _mix(a, b, _edge(v, ease(t) * (1.0 + soft) - soft, soft))

    def _wipe_left(self, a, b, t):           # the new clip comes in from the right
        return self._wipe(a, b, t, 1.0 - self.x)

    def _wipe_right(self, a, b, t):
        return self._wipe(a, b, t, self.x)

    def _wipe_up(self, a, b, t):
        return self._wipe(a, b, t, 1.0 - self.y)

    def _wipe_down(self, a, b, t):
        return self._wipe(a, b, t, self.y)

    def _wipe_diag(self, a, b, t):
        x = 1.0 - self.x if self.p.get("flip") else self.x
        return self._wipe(a, b, t, (x + self.y) * 0.5)

    def _offsets(self, k):
        """(dx, dy) in pixels for a move of k frames in this transition's direction."""
        ux, uy = ((-1, 0), (1, 0), (0, -1), (0, 1))[self.p.get("dir", 0)]
        return ux * k * self.w, uy * k * self.h

    def _place(self, img, dx, dy, out):
        h, w = self.h, self.w
        dx, dy = int(round(dx)), int(round(dy))
        xs, xd = (slice(max(0, -dx), min(w, w - dx)), slice(max(0, dx), min(w, w + dx)))
        ys, yd = (slice(max(0, -dy), min(h, h - dy)), slice(max(0, dy), min(h, h + dy)))
        out[yd, xd] = img[ys, xs]

    def _push(self, a, b, t):                 # the new clip pushes the old one out
        k = ease(t)
        out = np.zeros_like(a)
        self._place(a, *self._offsets(k), out)
        self._place(b, *self._offsets(k - 1.0), out)
        return out

    def _slide(self, a, b, t):                # the new clip slides over the old
        k = ease(t)
        dx, dy = self._offsets(1.0 - k)
        out = _scale(a, 1.0 - 0.5 * k).copy()
        self._place(b, -dx, -dy, out)
        return out

    def _zoom_in(self, a, b, t):              # into the old clip, out comes the new
        k = ease(t)
        return _fade(_warp(a, 1.0 + 2.0 * k), _warp(b, 0.6 + 0.4 * k), k)

    def _zoom_out(self, a, b, t):             # the old clip shrinks away
        k = ease(t)
        return _fade(_warp(a, 1.0 - 0.8 * k), _warp(b, 1.6 - 0.6 * k), k)

    def _iris(self, a, b, t):
        soft = 0.05
        return _mix(a, b, _edge(self.r, ease(t) * (1.0 + soft) - soft, soft))

    def _blinds(self, a, b, t):
        n = 10
        v = (self.x if self.p.get("flip") else self.y) * n % 1.0
        soft = 0.12
        return _mix(a, b, _edge(v, ease(t) * (1.0 + soft) - soft, soft))

    def _checker(self, a, b, t):
        soft = 0.08
        return _mix(a, b, _edge(self.p["order"], ease(t) * (1.0 + soft) - soft, soft))

    def _dissolve(self, a, b, t):
        soft = 0.15
        return _mix(a, b, _edge(self.p["noise"], ease(t) * (1.0 + soft) - soft, soft))

    def _glitch(self, a, b, t):
        out = a.copy()
        for rows, when, shift in zip(self.p["bands"], self.p["when"], self.p["shift"]):
            src = b if t >= when else a
            near = max(0.0, 1.0 - abs(t - when) / 0.15)    # jolts around its flip
            dx = int(shift * near)
            band = src[rows[0]:rows[-1] + 1]
            out[rows[0]:rows[-1] + 1] = np.roll(band, dx, axis=1) if dx else band
        if 0.1 < t < 0.9:                         # colour split while it runs
            s = int(6 * math.sin(math.pi * t))
            if s:
                out[:, :, 2] = np.roll(out[:, :, 2], s, axis=1)
                out[:, :, 0] = np.roll(out[:, :, 0], -s, axis=1)
        return out

    def _spin(self, a, b, t):                 # the old clip spins away, the new in
        sign = -1.0 if self.p.get("flip") else 1.0
        k = ease(t)
        return _fade(_warp(a, 1.0 - 0.9 * k, sign * 180.0 * k),
                     _warp(b, 0.3 + 0.7 * k, -sign * 180.0 * (1.0 - k)), k)
