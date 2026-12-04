"""What every pulse_* scene reads from the music, in one place.

The pulse pack runs on the long-memory dynamics (dynamics.py), not on the
15 s-normalised bands the original scenes use, and keeps one rule:

  break   minimal and calm: a dim floor, slow motion, no hits
  build   rising: brighter and busier with `tension`
  drop    the most: `drive` and `drop_glow` at their highest
  always  every kick is a hit that has died away before the next one

and one safety rule: a strong hit lights a *region* (a ring, a bar, a band),
never the whole screen; what lights the whole screen (the floor) moves slowly.
"""

from __future__ import annotations

from ..analysis import Features

#: Beat period assumed without a tempo (s).
DEFAULT_PERIOD = 60.0 / 128.0
CALM = ("break", "intro")


def period(f: Features) -> float:
    return 60.0 / f.bpm if f.bpm > 0 else DEFAULT_PERIOD


def floor(f: Features) -> float:
    """The scene's resting brightness, 0..1: low in a break, up with the level
    and in a build, a little more right after a drop. Changes slowly -- the
    level and tension it follows are smoothed over seconds."""
    if f.section in CALM:
        return 0.05 + 0.12 * f.level
    base = 0.12 + 0.28 * f.level
    if f.section == "build":
        base += 0.08 * f.tension
    return min(1.0, base + 0.25 * f.drop_glow)


def calm(f: Features) -> bool:
    return f.section in CALM


#: A build's roll by tension: (tension from, ticks per beat) -- quarters,
#: then eighths, then sixteenths.
ROLL = ((0.0, 1), (0.45, 2), (0.75, 4))


def roll_division(tension: float) -> int:
    div = 1
    for start, d in ROLL:
        if tension >= start:
            div = d
    return div


def roll_tick(f: Features) -> int:
    """Index of the current roll tick in a build (grows by one per tick)."""
    div = roll_division(f.tension)
    return f.beat_count * div + int(f.beat_phase * div)


def gain(f: Features) -> float:
    """How big the music is right now, 0..1: the level, and in a build
    whichever is higher of the level and the tension, so a build climbs."""
    if f.section == "build":
        return max(f.level, 0.85 * f.tension)
    return f.level


class KickWatch:
    """Turns kick_count into events, so no kick is lost between two frames."""

    def __init__(self):
        self._last: int | None = None
        self._glow = 0.0

    def new_kicks(self, f: Features) -> int:
        """Kicks detected since the previous frame (0 on the first frame)."""
        n = 0 if self._last is None else max(0, f.kick_count - self._last)
        self._last = f.kick_count
        return n

    def dropped(self, f: Features) -> bool:
        """True on the first frame after a drop (drop_glow jumped up), which
        a 30 fps scene can see even though drop_event lasts one hop."""
        hit = f.drop_glow > self._glow + 0.3
        self._glow = f.drop_glow
        return hit
