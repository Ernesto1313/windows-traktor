"""safety.py: the whole screen never flashes more than three times a second.

Run with pytest, or directly:  python tests/test_safety.py
"""

from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj.safety import FLASH_DELTA, FlashGuard, mean_luminance

H, W, FPS = 180, 320, 30


def _frame(v: int, area: float = 1.0) -> np.ndarray:
    """Black, with the left `area` share of the screen at grey level v."""
    f = np.zeros((H, W, 3), np.uint8)
    f[:, : int(round(W * area))] = v
    return f


def flashes(lums, times, delta=FLASH_DELTA):
    """Times of rises of >= delta after a fall of >= delta (or from the start)."""
    out, lo, hi, high = [], lums[0], lums[0], False
    for lum, t in zip(lums, times):
        if high:
            hi = max(hi, lum)
            if lum <= hi - delta:
                high, lo = False, lum
        else:
            lo = min(lo, lum)
            if lum >= lo + delta:
                out.append(t)
                high, hi = True, lum
    return out


def _run(frames):
    g = FlashGuard()
    times = [i / FPS for i in range(len(frames))]
    out = [g.apply(f, t) for f, t in zip(frames, times)]
    return out, times, g


def _max_per_second(ts):
    return max((sum(1 for u in ts if t <= u < t + 1.0) for t in ts), default=0)


def test_fast_full_screen_strobe_is_held_to_3_per_second():
    frames = [_frame(255 if (i // 2) % 2 == 0 else 0) for i in range(4 * FPS)]   # 7.5 Hz
    raw = [mean_luminance(f) for f in frames]
    times = [i / FPS for i in range(len(frames))]
    assert _max_per_second(flashes(raw, times)) > 6, "the input really is a fast strobe"
    out, times, g = _run(frames)
    got = flashes([mean_luminance(f) for f in out], times)
    assert _max_per_second(got) <= 3, got
    assert g.limited > 0


def test_kick_rate_full_screen_pulse_passes_untouched():
    period = int(FPS * 60 / 130)                                  # 130 BPM ~ 2.2 Hz
    frames = [_frame(int(255 * max(0.0, 1 - (i % period) / 6))) for i in range(4 * FPS)]
    out, _, g = _run(frames)
    assert g.limited == 0
    assert all(np.array_equal(a, b) for a, b in zip(frames, out))


def test_fast_flash_in_a_small_region_passes_untouched():
    frames = [_frame(255 if i % 2 else 0, area=0.06) for i in range(3 * FPS)]   # 15 Hz
    out, _, g = _run(frames)
    assert g.limited == 0
    assert all(np.array_equal(a, b) for a, b in zip(frames, out))


def test_capped_frame_keeps_its_picture_only_dimmer():
    frames = [_frame(0), _frame(255), _frame(0), _frame(255)]
    out, _, _ = _run(frames)
    assert out[3].max() < 255 and out[3].max() > 0
    assert mean_luminance(out[3]) < 0 + FLASH_DELTA


def test_slow_fades_are_never_touched():
    frames = [_frame(int(255 * (0.5 + 0.5 * np.sin(i / FPS * 2 * np.pi * 0.5))))
              for i in range(6 * FPS)]                            # 0.5 Hz breathing
    _, _, g = _run(frames)
    assert g.limited == 0


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except AssertionError as exc:
                failed += 1
                print(f"FAIL  {name}: {exc}")
    sys.exit(1 if failed else 0)
