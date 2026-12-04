"""The pulse pack's rule, checked on every pulse_* scene:

  break  minimal and calm      build  rising      drop  the most
  every kick is a hit that has fallen back before the next one
  and the whole screen never flashes more than 3 times a second.

Features come from a synthetic arrangement at 30 fps with the dynamics
values a real analysis would give (kick envelope, drive, drop_glow, ...).

Run with pytest, or directly:  python tests/test_pulse.py
"""

from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj.analysis import Features, N_BANDS
from auxvj.dynamics import decay_tau, glow
from auxvj.scenes import SCENE_CLASSES

ROWS, COLS, FPS, BPM = 40, 120, 30.0, 128.0
P = 60.0 / BPM
PULSE = [c for c in SCENE_CLASSES if c.name.startswith("pulse_")]
#: (section, beats, level, tension at start/end, kicks, ceiling)
ARRANGEMENT = (
    ("groove", 16, 1.0, 0.45, 0.45, True, 0.8),
    ("break", 32, 0.18, 0.15, 0.15, False, 0.2),
    ("build", 32, 0.5, 0.35, 1.0, False, 0.6),
    ("drop", 32, 1.0, 1.0, 0.7, True, 1.0),
)

_SPEC = np.linspace(1.0, 0.25, N_BANDS)            # a falling spectrum shape
_LOW = np.exp(-np.arange(N_BANDS) / 4.0)          # where the kick lives


def timeline():
    """[(section, beat_phase, Features)] for the whole arrangement."""
    out = []
    t = 0.0
    tau = decay_tau(P, 0.8)
    kick_count = 0
    drop_t = None
    rng = np.random.default_rng(0)
    for section, beats, level, t0, t1, kicks, ceiling in ARRANGEMENT:
        n = int(beats * P * FPS)
        if section == "drop":
            drop_t = t
        for i in range(n):
            local = i / FPS
            beat = int(t / P)
            phase = (t / P) % 1.0
            if kicks and int((t - 1 / FPS) / P) != beat:
                kick_count += 1
            since = phase * P
            kick = math.exp(-since / tau) if kicks else 0.0
            hold = 1.0 if (kicks and phase < 0.25) else (max(kick, 1.0 - (phase - 0.25) * 0.5)
                                                          if kicks else 0.0)
            g = glow((t - drop_t) / (4 * P)) if drop_t is not None else 0.0
            tension = t0 + (t1 - t0) * local / (beats * P)
            drive = min(1.0, ceiling * kick * (1 + 0.3 * g))
            amp = 0.5 * level * _SPEC + 2.0 * kick * _LOW + (0.4 * level if section == "build"
                                                             else 0) * rng.random(N_BANDS)
            wav = (np.sin(np.linspace(0, 40 * np.pi, 512)) * (0.08 * level + 0.5 * kick)
                   ).astype(np.float32)
            f = Features(bpm=BPM, bpm_confidence=0.9, beat_count=beat, beat_phase=phase,
                         section=section, tension=tension, level=level, kick=kick,
                         kick_hold=hold, drive=drive, drive_hold=min(1.0, ceiling * hold),
                         kick_count=kick_count, drop_glow=g,
                         raw_bands=np.log1p(32 * amp).astype(np.float32), waveform=wav,
                         bass=0.5, energy=level, drop_event=section == "drop" and i == 0)
            out.append((section, phase, f))
            t += 1 / FPS
    return out


class _Canvas:
    def draw_field(self, inten, color=None, blend="max"):
        self.inten = np.array(inten, np.float32)

    def text(self, *a, **k):
        pass


def _ctx():
    return SimpleNamespace(cell_aspect=0.5, rng=np.random.default_rng(1), videos=[],
                           palette_name="amber")


_RUNS = {}


def run(cls):
    if cls.name not in _RUNS:
        s, c = cls(_ctx(), ROWS, COLS), _Canvas()
        frames = []
        for section, phase, f in timeline():
            s.update(1 / FPS, f, c)
            frames.append((section, phase, c.inten))
        _RUNS[cls.name] = frames
    return _RUNS[cls.name]


def _mean(frames, section, part=(0.0, 1.0)):
    xs = [fr for s, _, fr in frames if s == section]
    a, b = int(len(xs) * part[0]), int(len(xs) * part[1])
    return float(np.mean([x.mean() for x in xs[a:b]]))


def test_the_pack_is_there():
    names = {c.name for c in PULSE}
    assert {"pulse_meter", "pulse_rings", "pulse_tunnel", "pulse_build", "pulse_scope"} <= names
    assert len(PULSE) >= 7, "and at least two recycled scenes"


def test_break_is_the_least_and_the_drop_the_most():
    for cls in PULSE:
        fr = run(cls)
        brk = _mean(fr, "break", (0.3, 1.0))
        build_late = _mean(fr, "build", (0.75, 1.0))
        drop = _mean(fr, "drop", (0.0, 0.5))
        assert brk < build_late < drop, (cls.name, brk, build_late, drop)
        assert brk < 0.5 * drop, (cls.name, brk, drop)


def test_the_build_rises():
    for cls in PULSE:
        fr = run(cls)
        early, late = _mean(fr, "build", (0.0, 0.25)), _mean(fr, "build", (0.75, 1.0))
        assert late > early, (cls.name, early, late)


def test_each_kick_falls_back_before_the_next():
    for cls in PULSE:
        fr = [(s, ph, x) for s, ph, x in run(cls) if s == "drop"][30:]
        hit = np.mean([x.mean() for s, ph, x in fr if 0.04 < ph < 0.2])
        late = np.mean([x.mean() for s, ph, x in fr if ph > 0.85])
        assert hit > 1.25 * late, (cls.name, hit, late)


def test_the_break_is_calm():
    for cls in PULSE:
        xs = [x for s, _, x in run(cls) if s == "break"][60:]
        change = np.mean([np.abs(a - b).mean() for a, b in zip(xs, xs[1:])])
        assert change < 0.01, (cls.name, change)


def test_never_more_than_3_full_screen_flashes_a_second():
    from test_safety import flashes
    for cls in PULSE:
        fr = run(cls)
        lum = [float((x ** 2.2).mean()) for _, _, x in fr]
        times = [i / FPS for i in range(len(lum))]
        ts = flashes(lum, times)
        worst = max((sum(1 for u in ts if t <= u < t + 1.0) for t in ts), default=0)
        assert worst <= 3, (cls.name, worst)



def test_the_app_holds_the_motion_fx_for_pulse_scenes():
    from auxvj.app import App, build_parser
    app = App(build_parser().parse_args([]))
    app.scenes = [SimpleNamespace(name="tunnel"), SimpleNamespace(name="pulse_rings",
                                                                motion_fx=False)]
    app.scene_i, app.prev_scene = 0, None
    assert not app.motion_held() and not app.still()
    app.scene_i = 1
    assert app.motion_held() and not app.still(), "motion off; transitions stay as they are"
    assert all(not c.motion_fx for c in PULSE)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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
