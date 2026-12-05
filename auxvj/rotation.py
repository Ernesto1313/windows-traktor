"""A fixed scene rotation, palettes by kind of scene, and the bass shake.

Three optional preset features, all off unless the preset asks:

scenes.pattern   The order auto-switching walks, one slot per switch, looping:
                 "camera", "video", "scene" (any scene that is neither, never
                 the same one twice running) or a scene's own name.
                     pattern = ["camera", "scene", "video", "camera", "scene"]
                 Switches still land on the phrase clock. A switch by hand
                 (n / p, the number keys) is followed: the pattern carries on
                 from the slot that matches what is on screen.

[palettes]       camera / video / scene: a list each. Every time a scene of
                 that kind comes on it takes the next palette of its list,
                 never the one the previous scene ended on. With these, the
                 section palettes are ignored.

dynamics.shake   The bass shake, 0 (off) .. ~3: on the scenes and the camera,
                 each kick shakes, zooms and lights the picture in proportion
                 to the kick, more after a drop; with no bass under them they
                 slow down and dim. The still video is never touched.
"""

from __future__ import annotations

import math

import numpy as np

from . import fastops

KINDS = ("camera", "video", "scene")


def scene_kind(scene) -> str:
    if getattr(scene, "wants_camera", False) or getattr(scene, "name", "") == "camera":
        return "camera"
    if getattr(scene, "name", "") == "video":
        return "video"
    return "scene"


class Pattern:
    """Which slot of the pattern is on screen, and which come next."""

    def __init__(self, slots):
        self.slots = [str(s).strip().lower() for s in (slots or []) if str(s).strip()]
        self.pos = -1                      # slot on screen; -1 = not started

    def __bool__(self) -> bool:
        return bool(self.slots)

    @staticmethod
    def matches(slot: str, scene) -> bool:
        return slot == scene_kind(scene) if slot in KINDS else slot == scene.name

    def upcoming(self):
        """(position, slot) from the one after the current, once round."""
        n = len(self.slots)
        for k in range(1, n + 1):
            p = (self.pos + k) % n
            yield p, self.slots[p]

    def sync(self, scene) -> None:
        """Follow what is on screen: keep the slot if it still fits, else move
        to the next slot that does. A scene no slot names leaves it alone."""
        if not self.slots:
            return
        if 0 <= self.pos < len(self.slots) and self.matches(self.slots[self.pos], scene):
            return
        for p, slot in self.upcoming():
            if self.matches(slot, scene):
                self.pos = p
                return


class KindPalettes:
    """One palette list per kind of scene, each with its own cursor."""

    def __init__(self, lists: dict, known):
        self.lists = {}
        for kind in KINDS:
            names = [str(n) for n in (lists or {}).get(kind) or [] if str(n) in known]
            if names:
                self.lists[kind] = names
        self.cursor = {k: 0 for k in self.lists}

    def __bool__(self) -> bool:
        return bool(self.lists)

    def next(self, kind: str, avoid: str | None = None) -> str | None:
        """The next palette for this kind, skipping `avoid` (the one on
        screen now) unless it is all the list holds. None: no list."""
        names = self.lists.get(kind)
        if not names:
            return None
        for _ in range(len(names)):
            name = names[self.cursor[kind] % len(names)]
            self.cursor[kind] += 1
            if name != avoid:
                return name
        return names[(self.cursor[kind] - 1) % len(names)]


#: At shake 1, a full kick (1.0) moves the picture this share of its height...
SHAKE_MOVE = 0.025
#: ...zooms it in by this much...
SHAKE_ZOOM = 0.05
#: ...and brightens it by this much.
SHAKE_LIGHT = 0.35
#: Right after a drop (drop_glow 1) all three are this many times stronger.
DROP_BOOST = 1.0
#: With no bass, the scenes run at this share of their speed...
CALM_SPEED = 0.55
#: ...and this share of their brightness.
CALM_LIGHT = 0.7
#: Seconds for the bass presence to follow the music (both ways).
PRESENCE_TAU = 1.2
CALM_SECTIONS = ("break", "intro")


class BassShake:
    """Kick-driven shake, zoom-punch and light on the composed frame, plus a
    calm (slower, dimmer) state while there is no bass."""

    def __init__(self, amount: float = 0.0, rng: np.random.Generator | None = None):
        self.amount = max(0.0, float(amount))
        self.rng = rng or np.random.default_rng()
        self.presence = 1.0
        self._kicks: int | None = None
        self._dir = np.array([1.0, 0.0])

    def __bool__(self) -> bool:
        return self.amount > 0.0

    def update(self, dt: float, f) -> None:
        """Track the bass under the music and turn each new kick's direction."""
        target = min(1.0, 1.5 * float(f.kick_hold))
        if f.section in CALM_SECTIONS:
            target *= 0.3
        if f.silent:
            target = 0.0
        k = 1.0 - math.exp(-max(dt, 0.0) / PRESENCE_TAU)
        self.presence += (target - self.presence) * k
        if self._kicks is None or f.kick_count != self._kicks:
            a = self.rng.uniform(0.0, 2.0 * math.pi)
            self._dir = np.array([math.cos(a), math.sin(a)])
        self._kicks = f.kick_count

    def speed(self) -> float:
        """Multiplier for a scene's dt: slower with no bass."""
        return CALM_SPEED + (1.0 - CALM_SPEED) * self.presence

    def hit(self, f) -> float:
        """The kick's strength as the shake sees it, drop boost included."""
        return min(1.2, float(f.kick)) * self.amount * (1.0 + DROP_BOOST * float(f.drop_glow))

    def apply(self, frame: np.ndarray, f, weight: float = 1.0) -> np.ndarray:
        """`weight` 0..1 fades the whole effect (0 leaves the frame as is)."""
        if weight <= 0.0:
            return frame
        h = frame.shape[0]
        hit = self.hit(f) * weight
        light = (CALM_LIGHT + (1.0 - CALM_LIGHT) * self.presence) * (1.0 + SHAKE_LIGHT * hit)
        light = 1.0 + (light - 1.0) * weight
        if hit > 0.01:
            move = SHAKE_MOVE * h * hit
            jitter = self.rng.uniform(-0.35, 0.35, 2) * float(f.drop_glow)
            dx, dy = (self._dir + jitter) * move
            frame = fastops.shift_zoom(frame, 1.0 + SHAKE_ZOOM * hit, dx, dy)
        if abs(light - 1.0) > 0.01:
            frame = fastops.scale_u8(frame, light)
        return frame
