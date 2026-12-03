"""content.video_clear: a still, banded picture; the beat only in the colour.

Run with pytest, or directly:  python tests/test_video_clear.py
"""

from __future__ import annotations

import colorsys
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj import palette
from auxvj.analysis import Features
from auxvj.postfx import MOTION_FX, FXConfig, PostFX, QuietFX
from auxvj.scenes.video_ascii import CLEAR_LEVELS, VideoAscii, clear_field

ROWS, COLS = 30, 80


def _picture(seed: int = 0) -> np.ndarray:
    """A 360x640 grey frame with shapes, a gradient and a little noise."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:360, 0:640].astype(np.float32)
    img = 0.25 + 0.35 * x / 640.0
    img[(x - 200) ** 2 + (y - 180) ** 2 < 80 ** 2] = 0.9
    img[60:140, 380:560] = 0.08
    return np.clip(img + rng.normal(0, 0.02, img.shape), 0, 1).astype(np.float32)


# -- the picture --------------------------------------------------------------

def test_clear_field_bands():
    g = np.tile(np.linspace(0.3, 0.6, COLS, dtype=np.float32), (ROWS, 1))
    inten, tone = clear_field(g, None)
    values = np.unique(tone)
    assert len(values) == CLEAR_LEVELS, values
    assert np.allclose(values, np.linspace(0, 1, CLEAR_LEVELS))
    shares = np.array([(tone == v).mean() for v in values])
    assert shares.min() > 0.15 and shares.max() < 0.25, shares   # ~even bands
    assert inten.min() == 0.0 and inten.max() == 1.0, "stretched to the full range"


def test_clear_field_bands_follow_the_picture_not_its_exposure():
    g = np.tile(np.linspace(0.0, 1.0, COLS, dtype=np.float32), (ROWS, 1))
    _, bright = clear_field(g, None)
    _, dark = clear_field(g * 0.2, None)                # same picture, underexposed
    assert np.array_equal(bright, dark)


def test_clear_field_flat_frame_is_dark_not_noise():
    inten, tone = clear_field(np.full((ROWS, COLS), 0.5, np.float32), None)
    assert not inten.any() and not tone.any()


def test_clear_field_outlines_are_bright_and_one_band_up():
    g = np.tile(np.linspace(0.0, 1.0, COLS, dtype=np.float32), (ROWS, 1))
    edges = np.zeros_like(g)
    edges[:, 3] = 1.0                                   # an outline in the darkest band
    inten, tone = clear_field(g, edges)
    _, plain = clear_field(g, None)
    assert plain[0, 3] == 0.0 and tone[0, 3] == 1.0 / (CLEAR_LEVELS - 1)
    assert inten[0, 3] >= 0.85


def test_bands_above_black_always_draw_a_visible_glyph():
    g = np.tile(np.linspace(0.0, 1.0, COLS, dtype=np.float32), (ROWS, 1))
    inten, tone = clear_field(g, None)
    assert (inten[tone > 0] >= 0.2).all()
    for t in np.unique(tone)[1:]:                       # brighter band, denser floor
        assert inten[tone == t].min() >= 0.2 + 0.6 * t - 1e-6


# -- the scene ----------------------------------------------------------------

class _Player:
    available = True
    speed = 1.0

    def __init__(self, frame, fresh_each_time=False):
        self.frame, self.fresh = frame, fresh_each_time

    def raw(self):
        return self.frame.copy() if self.fresh else self.frame

    def next_clip(self, delta=1, tail=None):
        pass

    def grid(self, rows, cols, aspect):                 # the original (non-clear) path
        from auxvj.camera import frame_to_grid
        return frame_to_grid(self.frame, rows, cols, aspect)


class _Canvas:
    def draw_field(self, inten, color=None, blend="max"):
        self.inten, self.color = np.array(inten), None if color is None else np.array(color)

    def text(self, *a, **k):
        pass


def _scene(clear: bool, fresh: bool = False) -> VideoAscii:
    ctx = SimpleNamespace(video_clear=clear, video_palette="thermal", video_fragment_phrases=2,
                          video_shuffle=False, cell_aspect=0.5, videos=[],
                          rng=np.random.default_rng(0))
    s = VideoAscii(ctx, ROWS, COLS)
    s._started, s.player = True, _Player(_picture(), fresh)
    return s


def _features(i: int, beat: bool, drop: bool = False) -> Features:
    return Features(bpm=128.0, beat_count=i // 4 if beat else 0, beat_pulse=1.0 if beat else 0.0,
                    bass=0.9 if beat else 0.0, energy=0.8, tension=0.9 if beat else 0.0,
                    drop_event=drop)


def test_clear_shape_ignores_the_music():
    for fresh in (False, True):                         # cached and recomputed paths
        s, c = _scene(True, fresh), _Canvas()
        fields = []
        for i in range(24):
            s.update(1 / 30, _features(i, beat=i % 2 == 0, drop=i == 12), c)
            fields.append((c.inten, c.color))
        for inten, tone in fields[1:]:
            assert np.array_equal(inten, fields[0][0]) and np.array_equal(tone, fields[0][1])


def test_without_clear_the_bass_still_moves_the_picture():
    s, c = _scene(False), _Canvas()
    s.update(1 / 30, _features(0, beat=False), c)
    calm = c.inten
    s.update(1 / 30, _features(4, beat=True), c)
    assert not np.array_equal(calm, c.inten), "the original look is unchanged"
    assert s.own_lut() is None and not s.quiet_fx


def test_beat_flashes_the_colour_and_fades_fast():
    s, c = _scene(True), _Canvas()
    base = palette.get("thermal")
    s.update(1 / 30, _features(0, beat=True), c)        # first beat: nothing to compare
    assert np.array_equal(s.own_lut(), base)
    s.update(1 / 30, _features(4, beat=True), c)        # a new beat
    flash = s.own_lut()
    assert not np.array_equal(flash, base)
    assert np.array_equal(flash[0], base[0]), "black stays black"
    for _ in range(15):                                 # half a second later
        s.update(1 / 30, _features(4, beat=True), c)
    assert np.abs(s.own_lut().astype(int) - base).max() <= 3


def test_drop_flash_is_stronger_and_longer():
    a, b, c = _scene(True), _scene(True), _Canvas()
    for s in (a, b):
        s.update(1 / 30, _features(0, beat=True), c)
    a.update(1 / 30, _features(4, beat=True), c)
    b.update(1 / 30, _features(4, beat=True, drop=True), c)
    base = palette.get("thermal").astype(int)
    assert np.abs(b.own_lut().astype(int) - base).sum() > np.abs(a.own_lut().astype(int) - base).sum()
    for _ in range(6):                                  # 0.2 s on
        a.update(1 / 30, _features(4, beat=True), c)
        b.update(1 / 30, _features(4, beat=True), c)
    assert np.abs(b.own_lut().astype(int) - base).max() > np.abs(a.own_lut().astype(int) - base).max()


def test_clear_asks_for_quiet_fx_and_follows_brightness():
    s = _scene(True)
    assert s.quiet_fx
    dim = s.own_lut(brightness=0.5).astype(int)
    assert np.abs(dim - palette.get("thermal").astype(int) // 2).max() <= 1


# -- palettes -----------------------------------------------------------------

def test_banded_palettes_change_hue_from_band_to_band():
    for name in ("thermal", "duotone", "toxic"):
        assert name in palette.PALETTE_NAMES
        lut = palette.get(name)
        stops = [lut[round(k / 4 * 255)] / 255.0 for k in (1, 2, 3)]
        hues = [colorsys.rgb_to_hsv(*rgb)[0] * 360 for rgb in stops]
        for h1, h2 in zip(hues, hues[1:]):
            d = abs(h1 - h2) % 360
            assert min(d, 360 - d) > 40, (name, hues)
        assert tuple(lut[0]) == (0, 0, 0)


def test_existing_palettes_keep_their_place():
    assert palette.PALETTE_NAMES[:14] == [
        "amber", "phosphor", "synthwave", "ice", "fire", "mono", "acid", "ultraviolet",
        "infrared", "cyber", "concrete", "blood", "void", "rust"]


# -- motion FX held off -----------------------------------------------------

def test_quiet_fx_holds_motion_and_restores_it():
    fx = PostFX(FXConfig(trails=0.5, zoom=0.01, spin=0.2, chroma=0.25, punch=0.03, bloom=0.45))
    q = QuietFX(fx)
    q.hold()
    assert all(getattr(fx.cfg, k) == 0.0 for k in MOTION_FX)
    assert fx.cfg.bloom == 0.45 and fx.cfg.vignette == FXConfig().vignette
    assert q.value("trails") == 0.5, "a preset saved now keeps the real value"
    fx.cfg.trails = 0.7                                 # the `t` key while held
    q.hold()
    assert fx.cfg.trails == 0.0 and q.value("trails") == 0.7
    fx._prev = np.zeros((2, 2, 3), np.uint8)
    q.release()
    assert (fx.cfg.trails, fx.cfg.zoom, fx.cfg.spin, fx.cfg.chroma, fx.cfg.punch) == \
        (0.7, 0.01, 0.2, 0.25, 0.03)
    assert fx._prev is None and not q.active
    q.release()                                         # harmless when not held
    assert fx.cfg.trails == 0.7


def test_quiet_fx_leaves_effects_that_were_off_alone():
    fx = PostFX(FXConfig(trails=0.0, zoom=0.0, spin=0.0, chroma=0.0, punch=0.0))
    q = QuietFX(fx)
    q.set(True)
    q.set(False)
    assert all(getattr(fx.cfg, k) == 0.0 for k in MOTION_FX)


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
