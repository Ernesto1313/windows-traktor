"""Your own video clips, rendered as ASCII and driven by the music.

Playback speed follows the energy, clips advance every few phrases
(content.video_fragment_phrases), and a drop cuts straight to the next clip.
With content.video_shuffle each of those cuts lands on a random fragment of a
random clip instead.

content.video_clear trades the motion for legibility, for projectors where the
default look turns to mush: the picture holds still (no row wobble on the bass,
no gamma pump on the beat), gets local contrast and a harder level stretch,
is posterized into a few bands that each take a different hue
(content.video_palette), and carries its outlines on top. The beat shows only
in the colour -- a short hue flash, longer on a drop -- never in the shape.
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

#: Posterization bands in clear mode (thresh mode uses three).
CLEAR_LEVELS = 5
#: Hue flash on each beat and on a drop: size (turns of the colour wheel) and
#: decay time constant (s). Short enough to read as a flash, not a drift.
BEAT_HUE, BEAT_TAU = 0.07, 0.09
DROP_HUE, DROP_TAU = 0.30, 0.45
#: An edge stronger than this (0..1 of the frame's strongest) is drawn on top.
EDGE_CUT = 0.45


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
        # clear mode
        self._clahe = None
        self._src = None                  # the decoded frame _proc was made from
        self._proc: np.ndarray | None = None
        self._field: tuple[np.ndarray, np.ndarray] | None = None
        self._field_key = None
        self._last_beat = -1
        self._beat_flash = 0.0
        self._drop_flash = 0.0

    def cycle_mode(self, delta: int = 1) -> None:
        self.mode_i = (self.mode_i + delta) % len(MODES)

    @property
    def mode(self) -> str:
        return MODES[self.mode_i]

    @property
    def clear(self) -> bool:
        return bool(getattr(self.ctx, "video_clear", False))

    @property
    def quiet_fx(self) -> bool:
        """Asks the app to hold trails, feedback zoom, chroma and kick punch
        at zero while this scene is on screen."""
        return self.clear

    def own_lut(self, hue: float = 0.0, brightness: float = 1.0) -> np.ndarray | None:
        """Clear mode colours with its own palette, the beat flash rotating
        its hue. None: use the app's palette as every other scene does."""
        if not self.clear:
            return None
        lut = palette.get(getattr(self.ctx, "video_palette", "thermal"))
        shift = hue + BEAT_HUE * self._beat_flash + DROP_HUE * self._drop_flash
        if shift:
            lut = palette.hue_shift(lut, shift)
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
        self._advance_flash(dt, f)
        p = self.player
        if p is None or not p.available:
            self._placeholder(f, canvas)
            return

        p.speed = 0.55 + 1.1 * max(f.energy, 0.2) + 0.6 * f.tension

        every = max(1, int(self.ctx.video_fragment_phrases))
        phrase = f.beat_count // 16
        if phrase != self._last_phrase and f.bpm > 0:
            if self._last_phrase >= 0 and phrase % every == 0:
                p.next_clip(tail=self._fragment_seconds(f, every))
            self._last_phrase = phrase
        if f.drop_event:
            p.next_clip(tail=self._fragment_seconds(f, every))

        if self.clear:
            self._draw_clear(p, canvas)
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

    # -- clear mode -----------------------------------------------------------
    def _advance_flash(self, dt: float, f: Features) -> None:
        if f.beat_count != self._last_beat:
            if self._last_beat >= 0:
                self._beat_flash = 1.0
            self._last_beat = f.beat_count
        if f.drop_event:
            self._drop_flash = 1.0
        self._beat_flash *= math.exp(-dt / BEAT_TAU)
        self._drop_flash *= math.exp(-dt / DROP_TAU)

    def _processed(self, raw: np.ndarray) -> np.ndarray:
        """Local contrast (CLAHE) on the decoded frame, once per new frame."""
        if raw is self._src and self._proc is not None:
            return self._proc
        import cv2
        if self._clahe is None:
            self._clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        u8 = np.clip(raw * 255.0, 0, 255).astype(np.uint8)
        self._proc = self._clahe.apply(u8).astype(np.float32) * (1.0 / 255.0)
        self._src = raw
        return self._proc

    def _draw_clear(self, p: VideoPlayer, canvas: Canvas) -> None:
        raw = p.raw()
        if raw is None:
            return
        # The picture depends on the frame and the grid only, so a render
        # between two decoded frames reuses it.
        key = (self.rows, self.cols, self.mode)
        if raw is self._src and self._field is not None and self._field_key == key:
            canvas.draw_field(*self._field, blend="set")
            return
        frame = self._processed(raw)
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

    def _fragment_seconds(self, f: Features, phrases: int) -> float:
        """Clip time a fragment of `phrases` phrases will use at the current
        tempo and playback speed -- what a random start must leave free."""
        if f.bpm <= 0 or self.player is None:
            return 0.0
        return phrases * 16 * 60.0 / f.bpm * max(0.15, self.player.speed)

    def _placeholder(self, f: Features, canvas: Canvas) -> None:
        rng = self.ctx.rng
        noise = rng.random((self.rows, self.cols)).astype(np.float32)
        canvas.draw_field(np.clip(noise * (0.15 + 0.5 * f.energy), 0, 1), blend="set")
        canvas.text(self.rows // 2, 0, "NO VIDEO CLIPS CONFIGURED", (200, 140, 60), center=True)
        canvas.text(self.rows // 2 + 2, 0, "set videos = [...] in your config",
                    (140, 140, 140), center=True)
