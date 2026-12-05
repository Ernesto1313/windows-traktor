"""Your own video clips, rendered as ASCII and driven by the music.

Playback speed follows the energy, clips advance every few phrases
(content.video_fragment_phrases), and a drop cuts straight to the next clip.
With content.video_shuffle each of those cuts lands on a random fragment of a
random clip instead.

content.video_clear picks a still look for projectors, where the default one
(rows wobbling on the bass, contrast pumping on the kick) turns to mush. It is
a number, 0..9; `l` / `L` step through them live, and the table below holds
every parameter, to tune them in one place.

Mode 9 is the original picture -- brightness straight onto one palette's ramp,
the way mode 0 draws it -- held still: no wobble, no pump, 1x. Its palettes
are single-hue ramps only, and each drop moves on to the next one.

Every mode but 0 is still: no row wobble, no gamma pump, no motion post-FX,
nothing outside the scene pulsing (the app sees to that), and the clip plays
at exactly 1x. The glyphs come from the video's brightness alone, and the
music may only touch the colour. Modes 1-5 and 7 also keep the colour's
luminance equal to the cell's brightness -- dark areas dark, light areas
light -- so only hue and saturation differ between them (6 lifts its
outlines on purpose, and 8 is the earlier banded look, kept to compare).
"""

from __future__ import annotations

import math

import numpy as np

from .. import palette
from ..analysis import Features
from ..camera import frame_to_edges, frame_to_grid
from ..canvas import Canvas
from ..video import VideoPlayer, expand_paths
from .base import Scene

MODES = ("luma", "edges", "thresh")

# -- content.video_clear: the modes ---------------------------------------------
#: Local contrast (CLAHE clip limit) presets.
SOFT, MEDIUM, STRONG = 1.5, 2.5, 4.0

#: Every clear mode's parameters. Common keys:
#:   name      what the on-screen notice calls it
#:   clahe     local contrast: SOFT, MEDIUM or STRONG (0 = none)
#:   stretch   brightness percentiles (lo, hi) mapped to black and to full
#:   floor/ceil  colour luminance of the darkest / brightest cell, 0..1 (the
#:             glyph already carries the darkness; a floor keeps thin glyphs
#:             legible, a ceiling below 1 leaves room for colour at the top)
#: Colours are RGB 0..255; `_tau` keys are decay/fade time constants (s).
CLEAR_MODES: dict[int, dict] = {
    0: dict(name="off"),
    1: dict(name="mono acento", clahe=MEDIUM, stretch=(3, 97), floor=0.3, ceil=0.9,
            accent=(255, 150, 0),       # kick tint, on the brightest cells only
            accent_top=0.15,            # ...this share of them
            accent_mix=0.9, kick_tau=0.12),
    2: dict(name="duotono", clahe=SOFT, stretch=(2, 98), floor=0.25, ceil=0.95,
            dark=(10, 20, 70), light=(255, 235, 200),     # navy -> cream
            drop_lift=0.3, drop_tau=0.5),                 # soft flash on a drop
    3: dict(name="paleta lenta", clahe=MEDIUM, stretch=(3, 97), floor=0.25, ceil=0.9,
            palettes=("ice", "fire", "phosphor", "ultraviolet", "amber", "acid",
                      "infrared", "cyber", "synthwave"),
            fade=2.0,                   # palette change, each phrase (s)
            no_tempo_every=30.0),       # without a tempo, change this often (s)
    4: dict(name="color real", clahe=MEDIUM, stretch=(2, 98), floor=0.25, ceil=0.9,
            sat=1.35),
    5: dict(name="color real + beat", clahe=MEDIUM, stretch=(2, 98), floor=0.25, ceil=0.9,
            sat=1.1, kick_sat=1.2, kick_tau=0.18),
    6: dict(name="neon contornos", clahe=STRONG, stretch=(3, 97), floor=0.12,
            base=(60, 70, 255), base_ceil=0.45,           # dim, one tone
            edge=(255, 170, 30), edge_cut=0.3,            # complementary outlines
            edge_lift=0.35, kick_lift=0.35, kick_tau=0.15),
    7: dict(name="energia", clahe=MEDIUM, stretch=(3, 97), floor=0.25, ceil=0.9,
            tones={                     # section -> (dark, light)
                "intro": ((10, 40, 50), (190, 245, 235)),
                "break": ((5, 15, 80), (170, 210, 255)),      # cold blue
                "groove": ((50, 10, 80), (255, 205, 160)),
                "drop": ((110, 0, 80), (255, 165, 40)),       # magenta -> orange
            },                          # build: break -> drop as tension rises
            tau=1.5),
    8: dict(name="thermal", clahe=MEDIUM),          # the earlier banded look
    9: dict(name="mono estable", stretch=(2, 98),  # mode 0's picture, held still
            palettes=("phosphor", "amber", "ice", "blood", "void", "ultraviolet",
                      "rust", "concrete"),          # single-hue ramps only
            fade=0.8),                  # palette change, on each drop (s)
}
N_CLEAR = len(CLEAR_MODES)


def clear_mode_of(value) -> int:
    """content.video_clear as a mode number: true is 8 (the look it used to
    mean), false 0, anything else clamped to 0..9."""
    if value is True:
        return 8
    if value is False or value is None:
        return 0
    try:
        return int(np.clip(int(value), 0, N_CLEAR - 1))
    except (TypeError, ValueError):
        return 0


def mode_label(mode: int) -> str:
    return f"VIDEO {mode} \u00b7 {CLEAR_MODES[mode]['name']}"


#: Posterization bands in mode 8 (thresh mode uses three).
CLEAR_LEVELS = 5
#: Mode 8's colour bursts. A ring leaves the centre and grows outward:
#: speed (radius per second, 1 = the corners), ring width, how strongly it
#: recolours at its peak, and its decay time constant (s).
KICK_SPEED, KICK_WIDTH, KICK_MIX, KICK_TAU = 2.6, 0.22, 0.85, 0.16
DROP_SPEED, DROP_WIDTH, DROP_MIX, DROP_TAU = 1.3, 0.45, 1.0, 0.6
#: A drop is several rings, one after another, each its own colour.
DROP_RINGS, DROP_STAGGER = 3, 0.12
#: Bursts older than this are dropped.
BURST_LIFE = 1.6
#: An edge stronger than this (0..1 of the frame's strongest) is drawn on top.
EDGE_CUT = 0.45

LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def luma(rgb: np.ndarray) -> np.ndarray:
    return rgb @ LUMA


def at_luma(rgb: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Colours (..., 3, 0..1) with their hue kept and their luminance set to
    exactly `y`. A colour too bright for its hue at that luminance is mixed
    toward white, which keeps the luminance and gives up saturation."""
    y = np.clip(np.asarray(y, np.float32), 0.0, 1.0)
    rgb = np.clip(np.asarray(rgb, np.float32), 0.0, None)
    lum = luma(rgb)
    rgb = np.where((lum < 1e-4)[..., None], 1.0, rgb)          # black: grey
    lum = np.maximum(luma(rgb), 1e-4)
    c = rgb * (y / lum)[..., None]
    m = np.maximum(c.max(axis=-1), 1.0)
    c = c / m[..., None]
    yl = y / m
    t = np.where(m > 1.0, (y - yl) / np.maximum(1.0 - yl, 1e-6), 0.0)
    return c * (1.0 - t)[..., None] + t[..., None]


def saturate(rgb: np.ndarray, amount) -> np.ndarray:
    """Push colours away from (amount > 1) or toward (< 1) their own grey."""
    y = luma(rgb)[..., None]
    return np.clip(y + (rgb - y) * amount, 0.0, None)


def _rgb(c) -> np.ndarray:
    return np.asarray(c, np.float32) / 255.0


def clear_field(g: np.ndarray, edges: np.ndarray | None,
                levels: int = CLEAR_LEVELS) -> tuple[np.ndarray, np.ndarray]:
    """Clear mode's picture from a luminance grid: (intensity, palette tone).

    The intensity keeps the detail (it picks the glyph), stretched hard: the
    5th percentile goes to black, the 95th to full. The tone is the same
    picture in `levels` bands, one palette stop each, so neighbouring bands
    differ in hue and not only in brightness. The bands are cut at quantiles,
    so each holds about the same share of the picture whatever the exposure:
    a dark clip still shows all its colours. Outlines go on top: bright, and
    one band up. Depends on the picture only, never on the music, so the
    shape stays put.
    """
    g = np.asarray(g, np.float32)
    lo, hi = np.percentile(g, 5.0), np.percentile(g, 95.0)
    if hi - lo <= 0.02:                          # a flat frame: nothing to separate
        flat = np.zeros_like(g)
        return flat, flat
    inten = np.clip((g - lo) / (hi - lo), 0.0, 1.0)
    cuts = np.quantile(g, np.arange(1, levels) / levels)
    band = np.searchsorted(cuts, g, side="right").astype(np.int32)
    if edges is not None:
        on = edges > EDGE_CUT
        inten = np.where(on, np.maximum(inten, 0.85), inten)
        band = np.where(on, np.minimum(band + 1, levels - 1), band)
    tone = band.astype(np.float32) / float(levels - 1)
    # Each band above the darkest gets a floor of glyph density, so its colour
    # is carried by a glyph that actually shows rather than a dot.
    floor = np.where(band > 0, 0.2 + 0.6 * tone, 0.0).astype(np.float32)
    inten = np.maximum(inten, floor)
    return inten.astype(np.float32), tone


def _hsv_rgb(h: np.ndarray, s: float, v: float) -> np.ndarray:
    """Hue array (turns) -> (..., 3) float RGB 0..255 at one saturation/value."""
    h = np.mod(h, 1.0) * 6.0
    i = np.floor(h).astype(np.int32) % 6
    fr = h - np.floor(h)
    p, q, t = v * (1 - s), v * (1 - s * fr), v * (1 - s * (1 - fr))
    vv = np.full_like(fr, v)
    pp = np.broadcast_to(p, fr.shape)
    r = np.choose(i, [vv, q, pp, pp, t, vv])
    g = np.choose(i, [t, vv, vv, q, pp, pp])
    b = np.choose(i, [pp, pp, t, vv, vv, q])
    return np.stack([r, g, b], axis=-1) * 255.0


def burst_mix(radius: np.ndarray, age: float, speed: float, width: float,
              tau: float) -> np.ndarray:
    """How strongly a ring born `age` seconds ago recolours each cell, 0..1.

    The ring's front is at speed * age; cells inside it keep a little of the
    colour, so it reads as a wave washing out rather than a thin line."""
    front = speed * age
    d = radius - front
    ring = np.exp(-(d / width) ** 2)
    wake = np.where(d < 0, 0.35 * np.exp(d / (2.0 * width)), 0.0)
    return (np.maximum(ring, wake) * math.exp(-age / tau)).astype(np.float32)


class VideoAscii(Scene):
    name = "video"
    blurb = "your clips as ascii"

    @classmethod
    def available(cls, ctx) -> bool:
        """Only offered when clips are actually configured and present."""
        return bool(expand_paths(ctx.videos))

    def setup(self) -> None:
        self.player: VideoPlayer | None = None
        self.mode_i = 0
        self._last_phrase = -1
        self._started = False
        self._clahe: dict[float, object] = {}
        # per decoded frame, so a render between two frames reuses it
        self._src = None
        self._proc: np.ndarray | None = None
        self._proc_key = None
        self._field: tuple[np.ndarray, np.ndarray] | None = None
        self._field_key = None
        self._base: dict | None = None
        self._base_key = None
        # the music, as colour only
        self._last_beat = -1
        self._kick_age = math.inf
        self._drop_age = math.inf
        self.bursts: list[list] = []      # mode 8: [age, kind, hue] per live burst
        self._radius: np.ndarray | None = None
        self._angle: np.ndarray | None = None
        self._pal: list[str] = []         # mode 3: [from, to] palette names
        self._pal_t = math.inf
        self._pal_phrase = -1
        self._pal_clock = 0.0
        self._tone7: np.ndarray | None = None   # mode 7: (dark, light) now
        self._mono: list[str] = []        # mode 9: [from, to] palette names
        self._mono_t = math.inf
        self._mono_src = None

    def cycle_mode(self, delta: int = 1) -> None:
        self.mode_i = (self.mode_i + delta) % len(MODES)

    @property
    def mode(self) -> str:
        return MODES[self.mode_i]

    @property
    def clear_mode(self) -> int:
        return clear_mode_of(getattr(self.ctx, "video_clear", 0))

    @property
    def clear(self) -> bool:
        return self.clear_mode != 0

    @property
    def quiet_fx(self) -> bool:
        """Asks the app to hold the motion effects and every beat-driven pulse
        outside the scene while it is on screen."""
        return self.clear

    def own_lut(self, hue: float = 0.0, brightness: float = 1.0) -> np.ndarray | None:
        """Modes 8 and 9 colour with their own palette. None: the app's
        palette, which modes 1-7 then repaint in tint()."""
        mode = self.clear_mode
        if mode == 9:
            lut = self._mono_lut()
        elif mode == 8:
            lut = palette.get(getattr(self.ctx, "video_palette", "thermal"))
        else:
            return None
        if hue:
            lut = palette.hue_shift(lut, hue)
        if brightness != 1.0:
            lut = np.clip(lut.astype(np.float32) * brightness, 0, 255).astype(np.uint8)
        return lut

    def _ensure(self) -> None:
        if self._started:
            return
        self._started = True
        paths = expand_paths(self.ctx.videos)
        if paths:
            p = VideoPlayer(paths, shuffle=self.ctx.video_shuffle, rng=self.ctx.rng)
            if p.start():
                self.player = p

    def update(self, dt: float, f: Features, canvas: Canvas) -> None:
        self.t += dt
        self._ensure()
        mode = self.clear_mode
        self._advance_music(dt, f, mode)
        p = self.player
        if p is None or not p.available:
            self._placeholder(f, canvas)
            return

        p.speed = 1.0 if mode else 0.55 + 1.1 * max(f.energy, 0.2) + 0.6 * f.tension

        every = max(1, int(self.ctx.video_fragment_phrases))
        phrase = f.beat_count // 16
        if phrase != self._last_phrase and f.bpm > 0:
            if self._last_phrase >= 0 and phrase % every == 0:
                p.next_clip(tail=self._fragment_seconds(f, every))
            self._last_phrase = phrase
        if f.drop_event:
            p.next_clip(tail=self._fragment_seconds(f, every))

        if mode == 8:
            self._draw_thermal(p, canvas)
            return
        if mode == 9:
            self._draw_mono(p, canvas)
            return
        if mode:
            self._draw_still(p, canvas, mode)
            return

        aspect = self.ctx.cell_aspect
        g = (p.edges_grid(self.rows, self.cols, aspect) if self.mode == "edges"
             else p.grid(self.rows, self.cols, aspect))
        if g is None:
            self._placeholder(f, canvas)
            return

        lo, hi = np.percentile(g, 2.0), np.percentile(g, 98.0)
        if hi - lo > 0.03:
            g = np.clip((g - lo) / (hi - lo), 0.0, 1.0)

        if self.mode == "thresh":
            cut = 0.5 - 0.2 * f.bass
            g = np.round(np.clip((g - cut) * (3.0 + 5.0 * f.energy) + 0.5, 0, 1) * 3.0) / 3.0

        g = np.power(np.clip(g, 0, 1), max(0.25, 1.0 - 0.45 * f.beat_pulse - 0.15 * f.bass))

        amp = f.bass * (1.5 + 9.0 * f.tension)
        if amp > 0.4:
            rowsv = np.arange(self.rows, dtype=np.float32)
            shift = (np.sin(rowsv * 0.25 + self.t * 3.0) * amp).astype(np.int32)
            cidx = (np.arange(self.cols, dtype=np.int32)[None, :] - shift[:, None]) % self.cols
            g = np.take_along_axis(g, cidx, axis=1)

        tone = np.clip(g * 0.7 + 0.3 * f.tension, 0, 1).astype(np.float32)
        canvas.draw_field(g, tone, blend="set")

    # -- the music, as colour ---------------------------------------------------
    def _advance_music(self, dt: float, f: Features, mode: int) -> None:
        self._kick_age += dt
        self._drop_age += dt
        for b in self.bursts:
            b[0] += dt
        self.bursts = [b for b in self.bursts if b[0] < BURST_LIFE]
        if f.beat_count != self._last_beat:
            if self._last_beat >= 0:
                self._kick_age = 0.0
                if mode == 8 and self._gain("video_kick_burst") > 0:
                    # Each kick its own colour, stepping round the wheel.
                    self.bursts.append([0.0, "kick", (f.beat_count * 0.38) % 1.0])
            self._last_beat = f.beat_count
        if f.drop_event:
            self._drop_age = 0.0
            if mode == 8 and self._gain("video_drop_burst") > 0:
                hue0 = float(self.ctx.rng.random())
                for k in range(DROP_RINGS):
                    self.bursts.append([-k * DROP_STAGGER, "drop", hue0 + k / DROP_RINGS])
        if mode == 3:
            self._advance_palette(dt, f)
        if mode == 7:
            self._advance_tone(dt, f)
        if mode == 9:
            self._advance_mono(dt, f)

    def _mono_names(self) -> list[str]:
        """Mode 9's palettes: the preset's [palettes] video list if it has
        one, else the built-in single-hue ones."""
        own = [n for n in (getattr(self.ctx, "mono_palettes", None) or [])
               if n in palette.PALETTE_NAMES]
        return own or [n for n in CLEAR_MODES[9]["palettes"] if n in palette.PALETTE_NAMES]

    def set_mono(self, name: str) -> None:
        """Start mode 9 on this palette now (the app picks it as the scene
        comes on); drops step on from it."""
        if name in palette.PALETTE_NAMES:
            self._mono = [name, name]
            self._mono_t = math.inf

    def _advance_mono(self, dt: float, f: Features) -> None:
        """Mode 9: start on the app's palette if it is a single-hue one (else
        the first), and step to the next on every drop, with a short fade."""
        names = self._mono_names()
        if not self._mono:
            start = getattr(self.ctx, "palette_name", None)
            self._mono = [start if start in names else names[0]] * 2
        self._mono_t += dt
        if f.drop_event:
            cur = self._mono[1]
            nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else names[0]
            self._mono = [cur, nxt]
            self._mono_t = 0.0

    def _mono_lut(self) -> np.ndarray:
        names = self._mono or [self._mono_names()[0]] * 2
        lut = palette.get(names[1])
        k = self._mono_t / CLEAR_MODES[9]["fade"] if math.isfinite(self._mono_t) else 1.0
        if k < 1.0:
            k = k * k * (3.0 - 2.0 * k)
            old = palette.get(names[0]).astype(np.float32)
            lut = (old + (lut.astype(np.float32) - old) * k).astype(np.uint8)
        return lut

    @property
    def mono_palette(self) -> str:
        """Mode 9's palette now (for the notice and tests)."""
        return self._mono[1] if self._mono else self._mono_names()[0]

    def _env(self, age: float, tau: float) -> float:
        return math.exp(-age / tau) if math.isfinite(age) else 0.0

    def _advance_palette(self, dt: float, f: Features) -> None:
        cfg = CLEAR_MODES[3]
        names = [n for n in cfg["palettes"] if n in palette.PALETTE_NAMES]
        if not self._pal:
            start = getattr(self.ctx, "palette_name", None)
            self._pal = [start if start in names else names[0]] * 2
        self._pal_t += dt
        self._pal_clock += dt
        phrase = f.beat_count // 16
        if f.bpm > 0:
            due = phrase != self._pal_phrase and self._pal_phrase >= 0
            self._pal_phrase = phrase
        else:
            due = self._pal_clock >= cfg["no_tempo_every"]
        if due:
            cur = self._pal[1]
            nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else names[0]
            self._pal = [cur, nxt]
            self._pal_t = 0.0
            self._pal_clock = 0.0

    def _advance_tone(self, dt: float, f: Features) -> None:
        tones = CLEAR_MODES[7]["tones"]
        if f.section == "build":
            k = float(np.clip(f.tension, 0.0, 1.0))
            target = (1 - k) * _rgb(tones["break"]) + k * _rgb(tones["drop"])
        else:
            target = _rgb(tones.get(f.section, tones["intro"]))
        if self._tone7 is None:
            self._tone7 = target
        else:
            a = 1.0 - math.exp(-dt / CLEAR_MODES[7]["tau"])
            self._tone7 = self._tone7 + (target - self._tone7) * a

    def _gain(self, name: str) -> float:
        try:
            return max(0.0, float(getattr(self.ctx, name, 1.0)))
        except (TypeError, ValueError):
            return 1.0

    # -- still modes: the picture -------------------------------------------------
    def _processed(self, raw: np.ndarray, clip: float) -> np.ndarray:
        """Local contrast (CLAHE) on the decoded frame, once per new frame."""
        if raw is self._src and self._proc is not None and self._proc_key == clip:
            return self._proc
        if clip <= 0:
            proc = raw
        else:
            import cv2
            if clip not in self._clahe:
                self._clahe[clip] = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
            u8 = np.clip(raw * 255.0, 0, 255).astype(np.uint8)
            proc = self._clahe[clip].apply(u8).astype(np.float32) * (1.0 / 255.0)
        self._src, self._proc, self._proc_key = raw, proc, clip
        return proc

    def _draw_still(self, p: VideoPlayer, canvas: Canvas, mode: int) -> None:
        """Modes 1-7: glyphs from the brightness alone; tint() colours them."""
        raw = p.raw()
        if raw is None:
            return
        cfg = CLEAR_MODES[mode]
        key = (id(raw), self.rows, self.cols, mode)
        if self._base is None or self._base_key != key or self._base.get("raw") is not raw:
            frame = self._processed(raw, cfg["clahe"])
            aspect = self.ctx.cell_aspect
            g = frame_to_grid(frame, self.rows, self.cols, aspect)
            lo, hi = np.percentile(g, cfg["stretch"][0]), np.percentile(g, cfg["stretch"][1])
            light = (np.clip((g - lo) / (hi - lo), 0.0, 1.0) if hi - lo > 0.02
                     else np.zeros_like(g)).astype(np.float32)
            base = {"raw": raw, "light": light}
            if mode in (4, 5):
                bgr = p.raw_colour() if hasattr(p, "raw_colour") else None
                if bgr is not None:
                    rgb = frame_to_grid(bgr, self.rows, self.cols, aspect)[..., ::-1]
                    base["colour"] = np.ascontiguousarray(rgb, np.float32) / 255.0
            if mode == 6:
                e = frame_to_edges(frame, self.rows, self.cols, aspect)
                base["edges"] = (e if e is not None else np.zeros_like(light)) > cfg["edge_cut"]
            self._base, self._base_key = base, key
        light = self._base["light"]
        canvas.draw_field(light, light, blend="set")

    # -- still modes: the colour ----------------------------------------------------
    def tint(self, fg: np.ndarray, brightness: float = 1.0) -> np.ndarray:
        """Colour the resolved cells: never their glyphs, only their colour.

        Mode 8 lays its bursts over its own palette; modes 1-7 paint every
        cell from scratch; mode 0 leaves the colours alone."""
        mode = self.clear_mode
        if mode == 8:
            return self._bursts_over(fg)
        if mode in (0, 9) or self._base is None or self._base["light"].shape != fg.shape[:2]:
            return fg
        rgb = self.colours(mode, brightness)
        return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)

    def colours(self, mode: int, brightness: float = 1.0) -> np.ndarray:
        """(rows, cols, 3) colours 0..1 for a still mode, from the cached
        picture and the music's state right now."""
        cfg = CLEAR_MODES[mode]
        light = self._base["light"]
        floor, ceil = cfg.get("floor", 0.25), cfg.get("ceil", 0.9)
        y = floor + (ceil - floor) * light
        shape = light.shape + (3,)

        if mode == 1:
            tone = np.ones(shape, np.float32)
            env = self._env(self._kick_age, cfg["kick_tau"])
            if env > 0.01:
                cut = np.quantile(light, 1.0 - cfg["accent_top"])
                a = (light >= max(cut, 1e-3)) * (cfg["accent_mix"] * env)
                tone = tone + (_rgb(cfg["accent"]) - tone) * a[..., None]
        elif mode == 2:
            dark, lt = _rgb(cfg["dark"]), _rgb(cfg["light"])
            tone = dark + (lt - dark) * light[..., None]
            env = self._env(self._drop_age, cfg["drop_tau"])
            y = y + (1.0 - y) * (cfg["drop_lift"] * env)
        elif mode == 3:
            names = self._pal or [CLEAR_MODES[3]["palettes"][0]] * 2
            idx = np.clip(light * 255.0, 0, 255).astype(np.uint8)
            tone = palette.get(names[1])[idx].astype(np.float32) / 255.0
            k = min(1.0, self._pal_t / cfg["fade"]) if math.isfinite(self._pal_t) else 1.0
            if k < 1.0:
                old = palette.get(names[0])[idx].astype(np.float32) / 255.0
                k = k * k * (3.0 - 2.0 * k)
                tone = old + (tone - old) * k
        elif mode in (4, 5):
            tone = self._base.get("colour")
            if tone is None:
                tone = np.ones(shape, np.float32)
            sat = cfg["sat"]
            if mode == 5:
                sat = sat + cfg["kick_sat"] * self._env(self._kick_age, cfg["kick_tau"])
            tone = saturate(tone, sat)
        elif mode == 6:
            y = floor + (cfg["base_ceil"] - floor) * light
            tone = np.broadcast_to(_rgb(cfg["base"]), shape)
            edges = self._base.get("edges")
            if edges is not None and edges.any():
                lift = cfg["edge_lift"] + cfg["kick_lift"] * self._env(self._kick_age,
                                                                      cfg["kick_tau"])
                y = np.where(edges, np.minimum(1.0, y + lift), y)
                tone = np.where(edges[..., None], _rgb(cfg["edge"]), tone)
        else:                                            # 7
            pair = self._tone7 if self._tone7 is not None else _rgb(cfg["tones"]["intro"])
            tone = pair[0] + (pair[1] - pair[0]) * light[..., None]

        return at_luma(tone, np.clip(y * brightness, 0.0, 1.0))

    # -- mode 8: the earlier banded look ------------------------------------------
    def _geometry(self, rows: int, cols: int) -> None:
        if self._radius is not None and self._radius.shape == (rows, cols):
            return
        aspect = getattr(self.ctx, "cell_aspect", 0.5)
        y = (np.arange(rows, dtype=np.float32) - (rows - 1) / 2.0)[:, None]
        x = ((np.arange(cols, dtype=np.float32) - (cols - 1) / 2.0) * aspect)[None, :]
        r = np.sqrt(x * x + y * y)
        self._radius = (r / max(float(r.max()), 1e-6)).astype(np.float32)
        self._angle = ((np.arctan2(y, x) / (2 * np.pi)) % 1.0).astype(np.float32)

    def _bursts_over(self, fg: np.ndarray) -> np.ndarray:
        if not self.bursts:
            return fg
        rows, cols = fg.shape[:2]
        self._geometry(rows, cols)
        kick_gain = self._gain("video_kick_burst")
        drop_gain = self._gain("video_drop_burst")
        out = fg.astype(np.float32)
        lum = out.max(axis=2, keepdims=True)            # keep each cell's brightness
        for age, kind, hue in self.bursts:
            if age < 0:
                continue
            if kind == "kick":
                a = burst_mix(self._radius, age, KICK_SPEED, KICK_WIDTH, KICK_TAU)
                a *= KICK_MIX * kick_gain
                col = _hsv_rgb(np.full((1, 1), hue, np.float32), 0.85, 1.0)
            else:
                a = burst_mix(self._radius, age, DROP_SPEED, DROP_WIDTH, DROP_TAU)
                a *= DROP_MIX * drop_gain
                # Several colours round the ring, turning as it grows.
                col = _hsv_rgb(hue + 2.0 * self._angle + 0.6 * self._radius, 0.95, 1.0)
            a = np.clip(a, 0.0, 1.0)[:, :, None]
            # Lit cells take the burst colour, at least as bright as they were.
            target = col * np.maximum(lum, 150.0) / 255.0
            out = out * (1.0 - a) + target * a
        out = np.where(lum > 0, out, 0.0)
        return np.clip(out, 0, 255).astype(np.uint8)

    def _draw_thermal(self, p: VideoPlayer, canvas: Canvas) -> None:
        raw = p.raw()
        if raw is None:
            return
        # The picture depends on the frame and the grid only, so a render
        # between two decoded frames reuses it.
        key = (self.rows, self.cols, self.mode)
        if raw is self._src and self._field is not None and self._field_key == key:
            canvas.draw_field(*self._field, blend="set")
            return
        frame = self._processed(raw, CLEAR_MODES[8]["clahe"])
        aspect = self.ctx.cell_aspect
        edges = frame_to_edges(frame, self.rows, self.cols, aspect)
        if self.mode == "edges":
            g = edges
            if g is None:
                return
            edges = None
        else:
            g = frame_to_grid(frame, self.rows, self.cols, aspect)
        inten, tone = clear_field(g, edges, 3 if self.mode == "thresh" else CLEAR_LEVELS)
        self._field, self._field_key = (inten, tone), key
        canvas.draw_field(inten, tone, blend="set")

    # -- mode 9: the original picture, held still --------------------------------
    def _draw_mono(self, p: VideoPlayer, canvas: Canvas) -> None:
        """Mode 0's picture -- brightness, stretched, straight onto the ramp
        -- with everything that moved it on the music taken out."""
        raw = p.raw()
        if raw is None:
            return
        key = (9, id(raw), self.rows, self.cols, self.mode)
        if raw is self._mono_src and self._field is not None and self._field_key == key:
            canvas.draw_field(*self._field, blend="set")
            return
        self._mono_src = raw
        aspect = self.ctx.cell_aspect
        # From this very frame (p.grid() would fetch the newest one again).
        g = (frame_to_edges(raw, self.rows, self.cols, aspect, False) if self.mode == "edges"
             else frame_to_grid(raw, self.rows, self.cols, aspect, mirror=False))
        if g is None:
            return
        lo_p, hi_p = CLEAR_MODES[9]["stretch"]
        lo, hi = np.percentile(g, lo_p), np.percentile(g, hi_p)
        if hi - lo > 0.03:
            g = np.clip((g - lo) / (hi - lo), 0.0, 1.0)
        g = np.clip(g, 0.0, 1.0).astype(np.float32)
        if self.mode == "thresh":                   # a fixed cut, not the bass
            g = np.round(np.clip((g - 0.5) * 4.0 + 0.5, 0, 1) * 3.0) / 3.0
            g = g.astype(np.float32)
        self._field, self._field_key = (g, g), key
        canvas.draw_field(g, g, blend="set")

    def _fragment_seconds(self, f: Features, phrases: int) -> float:
        """Clip time a fragment of `phrases` phrases will use at the current
        tempo and playback speed -- what a random start must leave free."""
        if f.bpm <= 0 or self.player is None:
            return 0.0
        return phrases * 16 * 60.0 / f.bpm * max(0.15, self.player.speed)

    def _placeholder(self, f: Features, canvas: Canvas) -> None:
        rng = self.ctx.rng
        if self.clear:
            # Still modes stay still even without clips: no noise on the beat.
            canvas.text(self.rows // 2, 0, "NO VIDEO CLIPS CONFIGURED", (200, 140, 60),
                        center=True)
            return
        noise = rng.random((self.rows, self.cols)).astype(np.float32)
        canvas.draw_field(np.clip(noise * (0.15 + 0.5 * f.energy), 0, 1), blend="set")
        canvas.text(self.rows // 2, 0, "NO VIDEO CLIPS CONFIGURED", (200, 140, 60), center=True)
        canvas.text(self.rows // 2 + 2, 0, "set videos = [...] in your config",
                    (140, 140, 140), center=True)
