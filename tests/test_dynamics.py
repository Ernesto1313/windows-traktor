"""dynamics.py: kick envelope, peak line, long-memory level, drive.

A synthetic techno track (drop, long break with loud pads, build, drop) goes
through the real Analyzer hop by hop, with a clock that follows the audio.

Run with pytest, or directly:  python tests/test_dynamics.py
"""

from __future__ import annotations

import math
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj import analysis, dynamics
from auxvj.audio import SAMPLE_RATE, AudioSource
from auxvj.dynamics import DynLog, Dynamics, LOG_COLUMNS, section_gain

BPM = 128.0
BEAT = 60.0 / BPM
SR = SAMPLE_RATE
#: (name, beats): the arrangement of the synthetic track.
PARTS = (("drop", 64), ("break", 64), ("build", 32), ("drop", 32))


def _part_starts():
    t, out = 0.0, []
    for name, beats in PARTS:
        out.append((name, t, t + beats * BEAT))
        t += beats * BEAT
    return out


def synth_track(seed: int = 0) -> np.ndarray:
    """Mono techno sketch: kick, offbeat bass, hats, pads, a riser and a roll."""
    rng = np.random.default_rng(seed)
    total = sum(b for _, b in PARTS) * BEAT
    n = int(total * SR)
    out = np.zeros(n, np.float32)
    tt = np.arange(n, dtype=np.float32) / SR

    kl = int(0.25 * SR)
    t = np.arange(kl) / SR
    freq = 50 + 90 * np.exp(-t * 40)                     # pitch-dropping thump
    kick = (np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 14)).astype(np.float32)
    bl = int(0.18 * SR)
    t = np.arange(bl) / SR
    bass = (np.sign(np.sin(2 * np.pi * 70 * t)) * np.exp(-t * 12) * 0.25).astype(np.float32)
    hl = int(0.04 * SR)
    hat = (rng.standard_normal(hl) * np.exp(-np.arange(hl) / SR * 120) * 0.08).astype(np.float32)
    hat = np.diff(hat, prepend=0).astype(np.float32)     # crude high-pass
    sl = int(0.1 * SR)
    snare = (rng.standard_normal(sl) * np.exp(-np.arange(sl) / SR * 30) * 0.15).astype(np.float32)

    def put(sample, at):
        i = int(at * SR)
        j = min(n, i + len(sample))
        if i < n:
            out[i:j] += sample[: j - i]

    pad = (np.sin(2 * np.pi * 220 * tt) + np.sin(2 * np.pi * 277 * tt)
           + np.sin(2 * np.pi * 330 * tt)).astype(np.float32) / 3.0
    for name, t0, t1 in _part_starts():
        a, b = int(t0 * SR), int(t1 * SR)
        beats = int(round((t1 - t0) / BEAT))
        if name == "drop":
            out[a:b] += 0.05 * pad[a:b]
            for k in range(beats):
                put(0.9 * kick, t0 + k * BEAT)
                put(bass, t0 + (k + 0.5) * BEAT)
                put(hat, t0 + (k + 0.5) * BEAT)
        elif name == "break":
            out[a:b] += 0.12 * pad[a:b]                # pads carry it, louder
            for k in range(beats):
                put(0.5 * hat, t0 + (k + 0.5) * BEAT)
        else:                                          # build
            ramp = np.linspace(0.0, 1.0, b - a, dtype=np.float32)
            out[a:b] += 0.08 * pad[a:b]
            out[a:b] += 0.12 * ramp * rng.standard_normal(b - a).astype(np.float32) * 0.5
            for k in range(beats):
                div = 1 if k < beats // 2 else (2 if k < 3 * beats // 4 else 4)
                for d in range(div):
                    put(snare * (0.5 + 0.5 * k / beats), t0 + (k + d / div) * BEAT)
    return out


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


def run_track(audio: np.ndarray, dyn_log: str | None = None):
    """Every hop's Features, from the real Analyzer."""
    source = AudioSource(seconds=len(audio) / SR + 2)
    stereo = np.stack((audio, audio), axis=1)
    source.ring.write(stereo)
    clock = _Clock()
    real_time = analysis.time
    analysis.time = clock
    frames = []
    try:
        an = analysis.Analyzer(source, dyn_log=dyn_log)
        end = analysis.WINDOW
        while end <= source.ring.total:
            block = source.ring.read_ending_at(end, analysis.WINDOW)
            clock.now += analysis.HOP / SR
            an._process(block)
            frames.append(an.get())
            end += analysis.HOP
        an.stop()
    finally:
        analysis.time = real_time
    hop_t = (np.arange(len(frames)) * analysis.HOP + analysis.WINDOW) / SR
    return frames, hop_t


_CACHE = {}


def _track():
    if "r" not in _CACHE:
        _CACHE["r"] = run_track(synth_track())
    return _CACHE["r"]


def _between(t0, t1):
    frames, ht = _track()
    return [f for f, t in zip(frames, ht) if t0 <= t < t1]


def test_level_stays_low_in_a_long_break():
    parts = _part_starts()
    _, d0, d1 = parts[0]
    _, b0, b1 = parts[1]
    _, e0, e1 = parts[3]
    drop = np.mean([f.level for f in _between(d1 - 10, d1)])
    late_break = np.mean([f.level for f in _between(b1 - 10, b1)])
    drop2 = np.mean([f.level for f in _between(e0 + 3, e1)])
    assert drop > 0.75, drop
    assert drop2 > 0.75, drop2
    assert late_break < 0.35, late_break
    # ...where the 15 s normaliser has long since forgotten the drop:
    bass_break = np.mean([f.rms for f in _between(b1 - 10, b1)])
    assert bass_break > late_break, (bass_break, late_break)


def test_one_kick_per_beat_in_the_drop_and_none_in_the_break():
    parts = _part_starts()
    _, d0, d1 = parts[0]
    _, b0, b1 = parts[1]
    fr = _between(d0 + 2, d1)
    kicks = fr[-1].kick_count - fr[0].kick_count
    beats = (d1 - d0 - 2) / BEAT
    assert abs(kicks - beats) <= 2, (kicks, beats)
    br = _between(b0 + 1, b1)
    assert br[-1].kick_count - br[0].kick_count <= 1
    assert max(f.kick for f in br[int(len(br) * 0.1):]) < 0.05


def test_each_kick_peaks_and_falls_to_10_percent_before_the_next():
    frames, ht = _track()
    _, d0, d1 = _part_starts()[0]
    peaks, before = [], []
    for k in range(8, 60):
        bt = d0 + k * BEAT
        win = [f.kick for f, t in zip(frames, ht) if bt <= t < bt + 0.12]
        late = [f.kick for f, t in zip(frames, ht) if bt + 0.92 * BEAT <= t < bt + 0.98 * BEAT]
        peaks.append(max(win))
        before.append(max(late))
    assert np.median(peaks) > 0.7, np.median(peaks)
    assert max(before) < 0.2, max(before)
    assert np.median(before) < 0.15


def test_kick_hold_holds_then_falls_and_never_below_kick():
    frames, ht = _track()
    _, d0, d1 = _part_starts()[0]
    fr = [f for f, t in zip(frames, ht) if d0 + 4 < t < d1]
    assert all(f.kick_hold >= f.kick - 1e-6 for f in fr)
    mean_gap = np.mean([f.kick_hold - f.kick for f in fr])
    assert mean_gap > 0.15, "the peak line sits visibly above the falling kick"


def test_dynamics_unit_envelope_and_decay_setting():
    rate = 100.0
    for beats in (0.5, 0.8):
        d = Dynamics(rate, kick_decay=beats)
        period = 0.5
        vals = []
        for i in range(400):
            low = 1.0 if i % 50 < 3 else 0.05          # a kick every 0.5 s
            d.update(low, 0.3, period, "drop", 1.0)
            vals.append(d.state.kick)
        k0 = 300                                       # a kick at i=300
        peak = max(vals[k0:k0 + 4])
        at = k0 + 2 + int(round(beats * period * rate))
        assert peak > 0.95
        assert 0.05 < vals[at] / peak < 0.16, (beats, vals[at] / peak)


def test_kick_height_is_relative_to_the_strong_kicks_not_the_last_second():
    rate, period = 100.0, 0.5
    d = Dynamics(rate)
    for i in range(3000):                              # 30 s of strong kicks
        d.update(1.0 if i % 50 < 3 else 0.05, 0.3, period, "drop", 1.0)
    peaks = []
    for i in range(1500):                              # 15 s of quarter-strength kicks
        d.update(0.25 if i % 50 < 3 else 0.0125, 0.1, period, "break", 0.1)
        if i % 50 == 2:
            peaks.append(d.state.kick)
    assert max(peaks[-5:]) < 0.35, peaks[-5:]


def test_drive_follows_the_section():
    assert section_gain("break", 0.0) < section_gain("build", 0.2) < \
        section_gain("build", 0.9) < section_gain("drop", 1.0) == 1.0
    assert section_gain("groove", 0.5, 0.8) < section_gain("groove", 0.5) == 1.0
    rate = 100.0
    out = {}
    for sec in ("break", "build", "drop"):
        d = Dynamics(rate)
        best = 0.0
        for i in range(500):
            d.update(1.0 if i % 50 < 3 else 0.05, 0.3, 0.5, sec, 0.5)
            best = max(best, d.state.drive) if i > 300 else best
        out[sec] = best
    assert out["break"] < out["build"] < out["drop"], out


def test_silence_is_zero():
    d = Dynamics(100.0)
    for i in range(300):
        d.update(1.0 if i % 50 < 3 else 0.05, 0.3, 0.5, "drop", 1.0)
    for _ in range(300):
        d.update(0.0, 0.0, 0.5, "drop", 1.0)
    assert d.state.level < 0.03 and d.state.kick < 0.01 and d.state.drive < 0.01


def test_dyn_log_writes_one_row_per_hop():
    path = os.path.join(tempfile.mkdtemp(), "dyn.csv")
    audio = synth_track()[: int(8 * SR)]
    frames, _ = run_track(audio, dyn_log=path)
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    assert lines[0].split(",") == list(LOG_COLUMNS)
    assert len(lines) - 1 == len(frames)
    row = dict(zip(LOG_COLUMNS, lines[-1].split(",")))
    assert abs(float(row["level"]) - frames[-1].level) < 1e-3
    # and the plot script turns it into a PNG
    from tools import plot_dynamics
    png = path[:-4] + ".png"
    assert plot_dynamics.main([path, "-o", png]) == 0
    assert os.path.getsize(png) > 1000



# -- references counted in kicks; drop glow; tired grooves ---------------------

def _pulses(d, seconds, amp, rms, section="groove", rate=100.0, period=0.5,
            drop_at=None, fills=0.0):
    """Feed `seconds` of kicks (one per period, height `amp`) and return the
    kick peaks and drive peaks per beat. `fills`: low-band hits of that
    height on the three 16ths after each kick."""
    per = int(period * rate)
    kp, dp = [], []
    best_k = best_d = 0.0
    for i in range(int(seconds * rate)):
        ph = i % per
        q = per // 4
        if ph < 3:
            low = amp
        elif fills and ph % q < 3:
            low = fills
        else:
            low = 0.05 * max(amp, 0.1)
        d.update(low, rms, period, section, 0.5, drop_event=(i == drop_at))
        best_k, best_d = max(best_k, d.state.kick), max(best_d, d.state.drive)
        if ph == per - 1:
            kp.append(best_k)
            dp.append(best_d)
            best_k = best_d = 0.0
    return kp, dp


def test_a_break_does_not_lower_the_reference():
    d = Dynamics(100.0)
    _pulses(d, 40, 1.0, 0.3)                           # 80 kicks
    for _ in range(int(90 * 100)):                     # 90 s break: pads, no kick
        d.update(0.02, 0.12, 0.5, "break", 0.15)
    assert d.state.level < 0.3, d.state.level
    kp, _ = _pulses(d, 3, 1.0, 0.3)
    assert min(kp[1:]) > 0.9, kp
    assert d.state.level > 0.85, d.state.level


def test_a_quieter_track_is_back_to_full_height_within_64_kicks():
    d = Dynamics(100.0)
    _pulses(d, 60, 1.0, 0.3)
    kp, _ = _pulses(d, 40, 0.5, 0.15)                  # 80 kicks of a quieter track
    assert kp[2] < 0.6, kp[2]                          # at first: smaller
    assert min(kp[-10:]) > 0.9, kp[-10:]               # after ~64 kicks: full height
    assert d.state.level > 0.85, d.state.level


def test_drop_glow_shape():
    d = Dynamics(100.0)
    period = 0.5                                       # 1 bar = 2 s
    _pulses(d, 2, 1.0, 0.3, drop_at=10)
    assert d.state.drop_glow > 0.95
    _pulses(d, 14, 1.0, 0.3)                           # ~8 bars after the drop
    assert 0.35 < d.state.drop_glow < 0.65, d.state.drop_glow
    _pulses(d, 18, 1.0, 0.3)                           # 16 bars on
    assert d.state.drop_glow < 0.02


def test_the_drop_is_higher_than_a_long_groove_before_it():
    d = Dynamics(100.0)
    _, groove = _pulses(d, 80, 1.0, 0.3)               # 40 bars of groove
    _, drop = _pulses(d, 8, 1.0, 0.3, section="drop", drop_at=5)
    late = float(np.median(groove[-8:]))
    assert 0.7 < late < 0.82, late                     # tired to ~0.75
    assert float(np.median(drop[2:])) > late + 0.15
    _, after = _pulses(d, 8, 1.0, 0.3)                 # groove again, glow still on
    assert float(np.median(after)) > late + 0.1


def test_a_groove_back_from_a_break_without_a_drop_stays_under_a_drop():
    d = Dynamics(100.0)
    _pulses(d, 80, 1.0, 0.3)
    for _ in range(3000):
        d.update(0.02, 0.12, 0.5, "break", 0.15)
    _, back = _pulses(d, 4, 1.0, 0.3)
    assert 0.8 < float(np.median(back[1:])) < 0.97


def test_build_fills_do_not_count_as_kicks():
    d = Dynamics(100.0)
    _pulses(d, 20, 1.0, 0.3)
    n0 = d.state.kick_count
    vals = []
    for i in range(1000):                              # 10 s of build: 16th fills
        ph = i % 50
        low = 1.0 if ph < 3 else (0.6 if ph % 12 < 3 else 0.05)
        d.update(low, 0.3, 0.5, "build", 0.7)
        vals.append((ph, d.state.kick))
    assert abs((d.state.kick_count - n0) - 20) <= 1, d.state.kick_count - n0
    before = [k for ph, k in vals[200:] if ph == 47]
    assert max(before) < 0.15, max(before)


def test_wav_tap_and_replay_match_the_live_analysis():
    from auxvj.dynrec import WavTap, read_wav, replay
    tmp = tempfile.mkdtemp()
    audio = synth_track()[: int(40 * SR)]
    stereo = np.stack((audio, audio), axis=1).astype(np.float32) * 0.8

    class _Src:
        taps = []
        def add_tap(self, fn): self.taps.append(fn)
        def remove_tap(self, fn): self.taps.remove(fn)

    src = _Src()
    wav = os.path.join(tmp, "set.wav")
    tap = WavTap(wav, src)
    assert tap.start()
    for k in range(0, len(stereo), 1000):
        src.taps[0](stereo[k:k + 1000], SR)
    tap.stop()
    back, rate = read_wav(wav)
    assert rate == SR and back.shape == stereo.shape
    assert np.abs(back - stereo).max() < 3 / 32768

    live, _ = run_track(back[:, 0])
    f = replay(wav, os.path.join(tmp, "set.csv"), progress=False)
    assert abs(f.kick_count - live[-1].kick_count) <= 2, (f.kick_count, live[-1].kick_count)
    with open(os.path.join(tmp, "set.csv"), encoding="utf-8") as fh:
        rows = fh.read().splitlines()
    assert rows[0].endswith("drop_glow") and len(rows) > 3000



def test_a_quieter_tracks_drop_is_full_height_at_once():
    d = Dynamics(100.0)
    _pulses(d, 60, 1.0, 0.3)                           # a loud track
    kp, dp = _pulses(d, 6, 0.4, 0.12, section="drop", drop_at=0)   # the next one drops
    assert min(kp[1:]) > 0.9, kp
    assert float(np.median(dp[1:])) > 0.95
    d2 = Dynamics(100.0)
    _pulses(d2, 60, 1.0, 0.3)
    kp, _ = _pulses(d2, 6, 0.1, 0.05, section="drop", drop_at=0)   # a drop on a whisper
    assert max(kp[1:]) < 0.5, "the floor keeps a weak moment from becoming the reference"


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
