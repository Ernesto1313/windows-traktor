"""Dynamics the music actually has: how hard the kick hits, how loud it is now.

The analyser's 0..1 bands are normalised against a ceiling that decays in
~15 s. That is right for the original scenes -- they look alive at any gain --
but it erases the shape of a track: after a long break the pads have climbed
to the ceiling and look as strong as the drop did. The values here are
measured against references that last minutes, so a break stays small.

Per analysis hop (~94 per second) this produces:

  kick       the kick's envelope (sub + bass): instant attack, exponential
             fall that reaches ~10 % after `kick_decay` beats. Its height is
             the kick's strength relative to the last 64 kicks (90th
             percentile), not to the last second. Counted in kicks, not in
             time: a break has none, so it cannot lower the reference, and
             a new, quieter track is at full height again after ~64 kicks.
  kick_hold  a peak line over it: held ~1/4 beat, then falling slowly.
  level      overall power relative to how loud it was while a kick was
             playing, over the last ~32 s of kicked music, through a gentle
             curve: break ~0.2, build rising, drop and groove ~1.
  drop_glow  1 on a drop, easing to 0 over ~16 bars. A drop also restarts
             the kick reference, so its own kicks are the new full height.
  drive      what the pulse scenes run on: a ceiling per section times the
             kick, so it peaks on each kick and sinks between them. Break
             low, build rising with tension, drop 1 and boosted by
             drop_glow; a long groove's ceiling tires from 1 to 0.75 over 32
             bars, so the next drop stands out against it.
  drive_hold the same over kick_hold: how hard the last kick hit, held for
             ~1/4 beat -- what a scene reads when it sees a new kick_count.
  kick_count increments on every detected kick; a scene compares it with the
             last value it saw, so a kick is never missed between frames.

Pure computation, no threads, no I/O: the analyser feeds it, tests drive it.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

#: Default kick fall, in beats, to ~10 % of its height.
KICK_DECAY_BEATS = 0.8
#: Beat period assumed until a tempo is known (s).
DEFAULT_PERIOD = 60.0 / 128.0
#: Onset function: log-ratio of the low band now against `ONSET_LAG` hops ago.
ONSET_LAG = 3
#: A kick must rise at least this much (natural log, ~4 dB) ...
ONSET_MIN = 0.45
#: ...and stand this many MADs above the recent onset function.
ONSET_K = 3.0
#: After an onset, the attack keeps climbing to the true peak for this long (s).
ATTACK_WINDOW = 0.05
#: No second kick within this share of a beat (no flams, no double counts).
REFRACTORY_BEATS = 0.6
#: The kick's own grid. An offbeat bassline rises in the same band as the
#: kick, and the analyser's beat clock is pulled between both (it locks to
#: every strong onset, hats included), so it cannot tell them apart. Instead
#: every candidate's place within the beat goes into a circular histogram,
#: weighted by how hard it hit; the kick is the phase that dominates it, and
#: only candidates within GRID_REACH bins of that peak count. In a build the
#: roll fills every position; the kick's phase still holds the most.
GRID_BINS = 16
GRID_TAU = 16.0         # s: how long the histogram remembers
GRID_MIN = 6.0          # candidates (decayed) before the grid is trusted
GRID_REACH = 1.5        # bins either side of the peak (1 bin = 1/16 beat)
#: Candidates closer than this share of a beat are one onset.
CANDIDATE_GAP_BEATS = 0.2
#: Kicks remembered for the reference, and its percentile.
KICK_REF_N = 64
KICK_REF_PCT = 90.0
#: Below this many remembered kicks the reference is simply the strongest.
KICK_REF_MIN_N = 8
#: A drop restarts the reference: its own kicks define full height, so the
#: drop of a quieter track is still a 1. It may not fall below this share of
#: the old reference (a drop flagged on a weak moment cannot inflate
#: everything after it).
DROP_REF_FLOOR = 0.25
#: Peak line: held for this share of a beat, then falls this much per beat.
HOLD_BEATS = 0.25
HOLD_FALL_PER_BEAT = 0.5
#: Level: power smoothing (s); the reference is sampled LEVEL_RATE times a
#: second, only while a kick has played in the last LEVEL_KICKED_BEATS
#: beats, and keeps LEVEL_REF_N samples (~32 s of kicked music).
LEVEL_TAU = 1.2
LEVEL_RATE = 4.0
LEVEL_KICKED_BEATS = 2.0
LEVEL_REF_N = 128
LEVEL_REF_PCT = 50.0      # the median: a new track's groove is ~1 within seconds
#: level = (power / reference) ** LEVEL_CURVE. A techno break often keeps its
#: pads and bass: ~0.4-0.6 of the groove's power on real sets. The curve puts
#: it near 0.2 (tuned on a recorded 7.5 min set with --dyn-replay).
LEVEL_CURVE = 2.2
#: drop_glow: falls from 1 to 0 over this many bars, smoothly (cosine).
DROP_GLOW_BARS = 16.0
#: ...and lifts drive by up to this share while it lasts.
DROP_BOOST = 0.3
#: A groove's ceiling tires from 1 to FATIGUE_FLOOR over FATIGUE_BARS; a drop
#: rests it. A groove that comes back after a break without a detected drop
#: starts at most FATIGUE_REENTRY_BARS tired: high, but under a real drop.
FATIGUE_BARS = 32.0
FATIGUE_FLOOR = 0.75
FATIGUE_REENTRY_BARS = 12.0
#: Below this RMS (full scale 1.0) it is silence: level and kicks are 0.
SILENCE_RMS = 1e-4
#: drive's ceiling per section; build goes from BUILD_LO to BUILD_HI with
#: tension. The structure tracker calls a drop a drop for 5 s and the rest of
#: the track "groove"; a groove's ceiling tires with time (see FATIGUE_*). A
#: thin groove needs no ceiling of its own: its kicks are already smaller.
SECTION_GAIN = {"intro": 0.15, "break": 0.2, "drop": 1.0}
BUILD_LO, BUILD_HI = 0.3, 0.9
#: The ceiling eases down and between quiet sections (s); up into a drop or
#: a groove -- the kick coming back -- it snaps.
GAIN_TAU, GAIN_TAU_SNAP = 0.6, 0.03


@dataclass
class DynState:
    kick: float = 0.0
    kick_hold: float = 0.0
    level: float = 0.0
    drive: float = 0.0
    kick_count: int = 0
    kick_event: bool = False
    drop_glow: float = 0.0
    ceiling: float = 0.0
    drive_hold: float = 0.0


def fatigue(bars: float) -> float:
    """A groove's ceiling after `bars` bars without a drop."""
    return 1.0 - (1.0 - FATIGUE_FLOOR) * min(1.0, max(0.0, bars) / FATIGUE_BARS)


def glow(bars: float) -> float:
    """drop_glow `bars` bars after a drop: 1 -> 0, cosine-shaped."""
    x = min(1.0, max(0.0, bars) / DROP_GLOW_BARS)
    return 0.5 * (1.0 + math.cos(math.pi * x))


def section_gain(section: str, tension: float, tired: float = 1.0) -> float:
    if section == "build":
        t = float(np.clip(tension, 0.0, 1.0))
        return BUILD_LO + (BUILD_HI - BUILD_LO) * t
    if section in SECTION_GAIN:
        return SECTION_GAIN[section]
    return tired                                  # groove


def decay_tau(period: float, decay_beats: float) -> float:
    """Time constant that brings the envelope to 10 % after decay_beats."""
    return max(1e-3, decay_beats * period / math.log(10.0))


class Dynamics:
    def __init__(self, hop_rate: float, kick_decay: float = KICK_DECAY_BEATS):
        self.hop_rate = float(hop_rate)
        self.dt = 1.0 / self.hop_rate
        self.kick_decay = float(kick_decay)
        self.t = 0.0
        self.state = DynState()
        # kick detection
        self._ldb: deque[float] = deque(maxlen=ONSET_LAG + 1)
        self._odf: deque[float] = deque(maxlen=int(2.0 * self.hop_rate))
        self._last_kick = -math.inf
        self._last_cand = -math.inf
        self._kphase = 0.0                # 0..1 within the beat, on the tempo alone
        self._grid = np.zeros(GRID_BINS, np.float64)
        self._grid_n = 0.0
        self._grid_t = 0.0
        self._attack_until = -math.inf
        self._peak = 0.0                  # height of the current kick, 0..1
        self._peak_raw = 0.0              # ...and in raw low-band amplitude
        self._since_peak = math.inf
        self._kicks: deque[float] = deque(maxlen=KICK_REF_N)   # raw strengths
        self._kick_ref = 0.0
        self._ref_floor = 0.0
        # peak line
        self._hold = 0.0
        self._hold_age = math.inf
        # level
        self._pow = 0.0
        self._pow_hist: deque[float] = deque(maxlen=LEVEL_REF_N)
        self._pow_ref = 0.0
        self._pow_max = 0.0               # reference until a kick has played
        self._since_level = 0.0
        # drive
        self._gain = SECTION_GAIN["intro"]
        self._glow_bars = math.inf        # bars since the last drop
        self._groove_bars = 0.0           # bars of groove since the last drop
        self._section = "intro"
        self.state.drive = 0.0

    # -- the kick ---------------------------------------------------------
    def _update_ref(self) -> None:
        if not self._kicks:
            self._kick_ref = 0.0
            return
        vals = np.fromiter(self._kicks, np.float64, len(self._kicks))
        if len(vals) < KICK_REF_MIN_N:
            ref = float(vals.max())
        else:
            ref = float(np.percentile(vals, KICK_REF_PCT))
        self._kick_ref = max(ref, self._ref_floor)

    def _on_grid(self, weight: float) -> bool:
        """Is a candidate at the current phase on the kick's grid? Then
        file it, either way."""
        decay = math.exp(-(self.t - self._grid_t) / GRID_TAU)
        self._grid *= decay
        self._grid_n *= decay
        self._grid_t = self.t
        b = int(self._kphase * GRID_BINS) % GRID_BINS
        g = self._grid
        smooth = g + 0.5 * (np.roll(g, 1) + np.roll(g, -1))
        peak = int(np.argmax(smooth))
        d = abs(b - peak) % GRID_BINS
        ok = self._grid_n < GRID_MIN or min(d, GRID_BINS - d) <= GRID_REACH
        g[b] += weight
        self._grid_n += 1.0
        return ok

    def _detect(self, low: float, period: float, silent: bool) -> bool:
        ldb = math.log(max(low, 1e-7))
        self._ldb.append(ldb)
        if len(self._ldb) <= ONSET_LAG:
            return False
        odf = max(0.0, ldb - self._ldb[0])
        hist = self._odf
        if len(hist) >= 16:
            arr = np.fromiter(hist, np.float64, len(hist))
            med = float(np.median(arr))
            mad = float(np.median(np.abs(arr - med)))
            thresh = max(ONSET_MIN, med + ONSET_K * mad)
        else:
            thresh = ONSET_MIN
        hist.append(odf)
        if silent or odf < thresh:
            return False
        if self.t - self._last_cand < CANDIDATE_GAP_BEATS * period:
            return False
        self._last_cand = self.t
        if not self._on_grid(odf * low):
            return False
        return self.t - self._last_kick >= REFRACTORY_BEATS * period

    def _kick(self, low: float, period: float, silent: bool) -> None:
        st = self.state
        st.kick_event = False
        self._kphase = (self._kphase + self.dt / period) % 1.0
        if self._detect(low, period, silent):
            self._last_kick = self.t
            self._attack_until = self.t + ATTACK_WINDOW
            self._peak_raw = low
            self._kicks.append(low)
            st.kick_count += 1
            st.kick_event = True
            self._since_peak = 0.0
        elif self.t <= self._attack_until and low > self._peak_raw:
            # The analysis window smears the attack over a few hops: keep
            # climbing to the real peak, and remember the real strength.
            self._peak_raw = low
            if self._kicks:
                self._kicks[-1] = low
            self._since_peak = 0.0
        else:
            self._since_peak += self.dt
        if st.kick_event or self.t <= self._attack_until:
            self._update_ref()
        ref = self._kick_ref
        self._peak = float(np.clip(self._peak_raw / ref, 0.0, 1.0)) if ref > 0 else 0.0
        if silent:
            self._peak = 0.0
        tau = decay_tau(period, self.kick_decay)
        st.kick = self._peak * math.exp(-self._since_peak / tau) if math.isfinite(
            self._since_peak) else 0.0

        # Peak line: never below the kick; held a moment, then sinks slowly.
        if st.kick >= self._hold:
            self._hold, self._hold_age = st.kick, 0.0
        else:
            self._hold_age += self.dt
            if self._hold_age > HOLD_BEATS * period:
                self._hold -= HOLD_FALL_PER_BEAT * self.dt / period
            self._hold = max(self._hold, st.kick, 0.0)
        st.kick_hold = self._hold

    # -- the level --------------------------------------------------------
    def _level(self, rms: float, silent: bool, period: float) -> None:
        p = 0.0 if silent else rms * rms
        # Silence (between tracks, a stop) lets go quickly.
        a = 1.0 - math.exp(-self.dt / (0.3 if silent else LEVEL_TAU))
        self._pow += (p - self._pow) * a
        self._since_level += self.dt
        if self._since_level >= 1.0 / LEVEL_RATE:
            self._since_level = 0.0
            kicked = self.t - self._last_kick <= LEVEL_KICKED_BEATS * period
            # Only music with a kick is a reference: a break, a silence
            # between tracks or an ambient intro never lowers it.
            if kicked and not silent:
                self._pow_hist.append(self._pow)
                self._pow_ref = float(np.percentile(
                    np.fromiter(self._pow_hist, np.float64, len(self._pow_hist)),
                    LEVEL_REF_PCT))
        self._pow_max = max(self._pow_max, self._pow)
        ref = max(self._pow_ref if self._pow_hist else self._pow_max, self._pow)
        self.state.level = (float(np.clip(self._pow / ref, 0.0, 1.0)) ** LEVEL_CURVE
                            if ref > 1e-12 else 0.0)

    # -- per hop ----------------------------------------------------------
    def _shape(self, section: str, drop_event: bool, period: float) -> float:
        """drop_glow and the groove's tiredness; returns the tiredness."""
        bars = self.dt / (4.0 * period)
        if drop_event:
            self._glow_bars = 0.0
            self._groove_bars = 0.0
            self._ref_floor = DROP_REF_FLOOR * self._kick_ref
            self._kicks.clear()
        else:
            self._glow_bars += bars
        if section == "groove" and self._section in ("break", "build", "intro"):
            self._groove_bars = min(self._groove_bars, FATIGUE_REENTRY_BARS)
        if section in ("groove", "drop"):
            self._groove_bars += bars
        self._section = section
        self.state.drop_glow = glow(self._glow_bars) if math.isfinite(self._glow_bars) else 0.0
        return fatigue(self._groove_bars)

    def update(self, low: float, rms: float, period: float, section: str,
               tension: float, drop_event: bool = False) -> DynState:
        """One analysis hop. `low`: linear sub+bass amplitude; `rms`: block
        RMS; `period`: beat period in s (0 if unknown); `drop_event`: the
        structure tracker's one-hop drop flag."""
        self.t += self.dt
        period = period if period and period > 0 else DEFAULT_PERIOD
        silent = rms < SILENCE_RMS
        self._kick(low, period, silent)
        self._level(rms, silent, period)
        tired = self._shape(section, drop_event, period)
        st = self.state
        target = section_gain(section, tension, tired)
        snap = drop_event or (section in ("drop", "groove") and target > self._gain)
        tau = GAIN_TAU_SNAP if snap else GAIN_TAU
        self._gain += (target - self._gain) * (1.0 - math.exp(-self.dt / tau))
        st.ceiling = self._gain
        boost = 1.0 + DROP_BOOST * st.drop_glow
        st.drive = float(np.clip(self._gain * st.kick * boost, 0.0, 1.0))
        st.drive_hold = float(np.clip(self._gain * st.kick_hold * boost, 0.0, 1.0))
        return st

    @property
    def kick_ref(self) -> float:
        return self._kick_ref


#: Columns of the --dyn-log CSV, in order.
LOG_COLUMNS = ("t", "section", "tension", "beat_pulse", "bass", "beat_count",
               "kick", "kick_hold", "level", "drive", "kick_count", "drop_glow")


class DynLog:
    """--dyn-log: one CSV row per analysis hop. Buffered; flushed ~once a second."""

    def __init__(self, path: str):
        self.path = path
        self._fh = open(path, "w", encoding="utf-8", newline="")
        self._fh.write(",".join(LOG_COLUMNS) + "\n")
        self._n = 0

    def write(self, t: float, f) -> None:
        self._fh.write(
            f"{t:.4f},{f.section},{f.tension:.4f},{f.beat_pulse:.4f},{f.bass:.4f},"
            f"{f.beat_count},{f.kick:.4f},{f.kick_hold:.4f},{f.level:.4f},"
            f"{f.drive:.4f},{f.kick_count},{f.drop_glow:.4f}\n")
        self._n += 1
        if self._n % 100 == 0:
            self._fh.flush()

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass
