"""content.video_clear: still modes 1-8; the beat only ever in the colour.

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
from auxvj.scenes.video_ascii import (CLEAR_LEVELS, CLEAR_MODES, N_CLEAR, VideoAscii,
                                     at_luma, clear_field, clear_mode_of, luma)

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
        # Colour, muted as a camcorder's is: reddish on the left half,
        # bluish on the right.
        g = frame * 255.0
        self.colour = np.repeat((g * 0.6)[:, :, None], 3, axis=2)  # BGR
        half = frame.shape[1] // 2
        self.colour[:, :half, 2] = g[:, :half]
        self.colour[:, half:, 0] = g[:, half:]
        self.colour = self.colour.astype(np.uint8)
        self._last = None

    def raw(self):
        self._last = self.frame.copy() if self.fresh else self.frame
        return self._last

    def raw_colour(self):
        return self.colour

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


def _scene(clear, fresh: bool = False) -> VideoAscii:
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


def _fg() -> np.ndarray:
    """Resolved colours as the app would hand them to tint(): lit cells, and
    a blank column that must stay blank."""
    fg = np.full((ROWS, COLS, 3), 120, np.uint8)
    fg[:, 0] = 0
    return fg


def test_kick_sends_a_colour_ring_out_from_the_centre_and_fades_fast():
    s, c = _scene(True), _Canvas()
    s.update(1 / 30, _features(0, beat=True), c)        # first beat: nothing to compare
    assert np.array_equal(s.tint(_fg()), _fg())
    s.update(1 / 30, _features(4, beat=True), c)        # a new kick
    near = np.abs(s.tint(_fg()).astype(int) - _fg()).sum(axis=2)
    r = s._radius
    assert near[r < 0.15].mean() > near[r > 0.8].mean() + 20, "starts at the centre"
    for _ in range(4):                                  # ~0.13 s on: the ring has moved out
        s.update(1 / 30, _features(4, beat=True), c)
    later = np.abs(s.tint(_fg()).astype(int) - _fg()).sum(axis=2)
    assert later[(r > 0.3) & (r < 0.6)].mean() > later[r < 0.05].mean()
    for _ in range(15):                                 # half a second later: gone
        s.update(1 / 30, _features(4, beat=True), c)
    assert np.abs(s.tint(_fg()).astype(int) - _fg()).max() <= 3


def test_bursts_change_the_colour_never_the_shape():
    s, c = _scene(True), _Canvas()
    s.update(1 / 30, _features(0, beat=True), c)
    s.update(1 / 30, _features(4, beat=True, drop=True), c)
    out = s.tint(_fg())
    assert out.shape == _fg().shape and out.dtype == np.uint8
    assert not out[:, 0].any(), "a blank cell stays blank"
    assert c.color is not None                          # the field itself is in test above


def test_drop_burst_is_bigger_longer_and_many_coloured():
    a, b, c = _scene(True), _scene(True), _Canvas()
    for s in (a, b):
        s.update(1 / 30, _features(0, beat=True), c)
    a.update(1 / 30, _features(4, beat=True), c)
    b.update(1 / 30, _features(4, beat=True, drop=True), c)
    for _ in range(10):                                 # 1/3 s on
        a.update(1 / 30, _features(4, beat=True), c)
        b.update(1 / 30, _features(4, beat=True), c)
    da = np.abs(a.tint(_fg()).astype(int) - _fg()).sum()
    tb = b.tint(_fg())
    db = np.abs(tb.astype(int) - _fg()).sum()
    assert db > 2 * da
    lit = tb[:, 1:].reshape(-1, 3)
    hues = {round(colorsys.rgb_to_hsv(*(px / 255.0))[0] * 6) % 6
            for px in lit[::37] if px.max() - px.min() > 60}
    assert len(hues) >= 3, hues


def test_burst_strength_follows_the_config():
    out = []
    for gain in (0.0, 0.5, 1.0):
        s, c = _scene(True), _Canvas()
        s.ctx.video_kick_burst = gain
        s.update(1 / 30, _features(0, beat=True), c)
        s.update(1 / 30, _features(4, beat=True), c)
        out.append(np.abs(s.tint(_fg()).astype(int) - _fg()).sum())
    assert out[0] == 0 and out[0] < out[1] < out[2]


def test_no_bursts_without_clear():
    s, c = _scene(False), _Canvas()
    s.update(1 / 30, _features(0, beat=True), c)
    s.update(1 / 30, _features(4, beat=True, drop=True), c)
    assert np.array_equal(s.tint(_fg()), _fg())


def test_clear_asks_for_quiet_fx_and_follows_brightness():
    s = _scene(True)
    assert s.quiet_fx
    assert np.array_equal(s.own_lut(), palette.get("thermal")), "no hue flash any more"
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



# -- the numbered modes -------------------------------------------------------

def _run(mode, frames, fresh=False):
    """Run a scene in `mode` through `frames` [(beat_count, drop, section,
    tension)], returning (glyph fields, colour grids) per frame."""
    s, c = _scene(mode, fresh), _Canvas()
    fields, cols = [], []
    for beat, drop, section, tension in frames:
        f = Features(bpm=128.0, bpm_confidence=0.9, beat_count=beat,
                     beat_pulse=1.0 if beat % 2 else 0.0, bass=0.9 if beat % 2 else 0.1,
                     energy=0.8, tension=tension, drop_event=drop, section=section)
        s.update(1 / 30, f, c)
        fields.append(c.inten.copy())
        cols.append(s.tint(np.zeros((ROWS, COLS, 3), np.uint8)).astype(int))
    return s, fields, cols


def _beats(n=20, drop_at=None, section="groove", tension=0.5):
    return [(i // 2, i == drop_at, section, tension) for i in range(n)]


def test_mode_numbers():
    assert N_CLEAR == 10 and set(CLEAR_MODES) == set(range(10))
    assert (clear_mode_of(True), clear_mode_of(False), clear_mode_of(4),
            clear_mode_of(12), clear_mode_of("x")) == (8, 0, 4, 9, 0)
    for m in range(1, 8):
        assert CLEAR_MODES[m]["clahe"] in (1.5, 2.5, 4.0), m


def test_every_still_mode_draws_glyphs_from_brightness_alone():
    for mode in range(1, 10):
        for fresh in (False, True):
            _, fields, _ = _run(mode, _beats(drop_at=9), fresh)
            for g in fields[1:]:
                assert np.array_equal(g, fields[0]), mode


def test_still_modes_play_at_1x():
    for mode in range(1, 10):
        s, _, _ = _run(mode, _beats(4))
        assert s.player.speed == 1.0, mode
    s, _, _ = _run(0, _beats(4))
    assert s.player.speed != 1.0, "mode 0 keeps following the energy"


def test_colour_luminance_follows_brightness():
    """Dark cells dark, light cells light: the colour's luminance is exactly
    the cell's brightness (between the mode's floor and ceiling)."""
    for mode in (1, 2, 3, 4, 5, 7):
        s, _, cols = _run(mode, _beats(6, section="break"))
        cfg = CLEAR_MODES[mode]
        light = s._base["light"]
        want = cfg["floor"] + (cfg["ceil"] - cfg["floor"]) * light
        got = luma(cols[-1] / 255.0)
        assert np.abs(got - want).max() < 0.02, (mode, np.abs(got - want).max())


def test_at_luma_keeps_hue_and_sets_luminance():
    rgb = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0], [0.2, 0.9, 0.1]])
    for y in (0.1, 0.5, 0.95):
        out = at_luma(rgb, np.full(4, y))
        assert np.allclose(luma(out), y, atol=1e-4)
        assert out.min() >= 0 and out.max() <= 1 + 1e-6
    assert at_luma(rgb, np.full(4, 0.3))[0].argmax() == 0, "red stays red"


def test_mode1_mono_with_an_accent_on_the_kick():
    s, _, cols = _run(1, _beats(3))
    c = cols[2]                                         # a kick just landed
    chroma = c.max(axis=2) - c.min(axis=2)
    light = s._base["light"]
    top = light >= np.quantile(light, 0.85)
    assert chroma[top].mean() > 20 and chroma[~top].max() <= 2
    s, _, cols = _run(1, [(0, False, "groove", 0.0)] * 2 + [(1, False, "groove", 0.0)]
                      + [(1, False, "groove", 0.0)] * 20)
    late = cols[-1]
    assert (late.max(axis=2) - late.min(axis=2)).max() <= 3, "gone between kicks"


def test_mode2_duotone_ignores_the_beat_and_flashes_softly_on_a_drop():
    _, _, cols = _run(2, _beats(12))
    assert all(np.array_equal(c, cols[2]) for c in cols[2:])
    dark = cols[2][np.unravel_index(np.argmin(luma(cols[2] / 255.0)), (ROWS, COLS))]
    lit = cols[2][np.unravel_index(np.argmax(luma(cols[2] / 255.0)), (ROWS, COLS))]
    assert dark[2] > dark[0], "dark end is cold"
    assert lit[0] >= lit[2], "light end is warm"
    _, _, cols = _run(2, _beats(80, drop_at=10))
    assert luma(cols[10] / 255.0).mean() > luma(cols[9] / 255.0).mean() + 0.03
    assert np.abs(cols[-1] - cols[9]).max() <= 4, "and it fades"


def test_mode3_changes_palette_each_phrase_with_a_fade():
    s = _scene(3)
    s.ctx.palette_name = "fire"
    c = _Canvas()
    frames = [(i // 4, False, "groove", 0.0) for i in range(0, 4 * 17)]   # 17 beats
    out = []
    for beat, *_ in frames:
        s.update(1 / 30, Features(bpm=128.0, beat_count=beat), c)
        out.append(s.tint(np.zeros((ROWS, COLS, 3), np.uint8)).astype(int))
    assert s._pal == ["fire", "phosphor"], s._pal
    # the phrase turned at beat 16: frame 64, then a ~2 s fade, not a cut
    assert 0 < np.abs(out[65] - out[63]).mean() < np.abs(out[-1] - out[63]).mean() + 1
    k = s._pal_t / CLEAR_MODES[3]["fade"]
    assert k < 1.0, "still fading a few frames later"


def test_mode4_shows_the_clips_real_colour_without_the_beat():
    _, _, cols = _run(4, _beats(10))
    c = cols[-1]
    left, right = c[:, : COLS // 3], c[:, -COLS // 3:]
    assert left[..., 0].mean() > left[..., 2].mean() + 15, "red half is red"
    assert right[..., 2].mean() > right[..., 0].mean() + 15, "blue half is blue"
    assert all(np.array_equal(x, cols[2]) for x in cols[2:])


def test_mode5_saturation_rises_on_the_kick_only():
    _, _, cols = _run(5, [(0, False, "groove", 0.0)] * 2 + [(1, False, "groove", 0.0)] * 25)
    sat = [float((c.max(axis=2) - c.min(axis=2)).mean()) for c in cols]
    assert sat[2] > sat[1] + 5, "kick"
    assert abs(sat[-1] - sat[1]) < 1.5, "back down between beats"
    assert np.allclose(luma(cols[2] / 255.0), luma(cols[1] / 255.0), atol=0.02), \
        "brightness unchanged"


def test_mode6_neon_outlines_light_up_on_the_kick():
    s, _, cols = _run(6, [(0, False, "groove", 0.0)] * 2 + [(1, False, "groove", 0.0)] * 20)
    edges = s._base["edges"]
    assert edges.any() and not edges.all()
    kick, calm = luma(cols[2] / 255.0), luma(cols[-1] / 255.0)
    assert kick[edges].mean() > calm[edges].mean() + 0.05
    assert calm[edges].mean() > calm[~edges].mean(), "outlines brighter than the picture"
    assert calm[~edges].max() <= CLEAR_MODES[6]["base_ceil"] + 0.02, "picture dim"
    e = cols[-1][edges].mean(axis=0)
    b = cols[-1][~edges].mean(axis=0)
    assert (e[0] > e[2]) != (b[0] > b[2]), "complementary: warm on cold"


def test_mode7_tone_follows_the_section_smoothly():
    s, _, cols = _run(7, [(i, False, "break", 0.0) for i in range(150)])
    blue = cols[-1].reshape(-1, 3).mean(axis=0)
    assert blue[2] > blue[0], "break is cold"
    frames = [(i, False, "drop", 1.0) for i in range(150)]
    c = _Canvas()
    first = None
    for beat, drop, section, tension in frames:
        s.update(1 / 30, Features(bpm=128.0, beat_count=beat, section=section,
                                  tension=tension), c)
        col = s.tint(np.zeros((ROWS, COLS, 3), np.uint8)).reshape(-1, 3).mean(axis=0)
        if first is None:
            first = col
    assert first[2] > first[0], "no jump: still cold right after the section turns"
    assert col[0] > col[2], "drop is warm"


def test_mode8_is_the_earlier_thermal_look():
    s = _scene(8)
    assert s.own_lut() is not None and s.quiet_fx
    for m in range(1, 8):
        assert _scene(m).own_lut() is None



# -- mode 9: mono estable -----------------------------------------------------

def test_mode9_is_mode0s_picture_held_still():
    from auxvj.camera import frame_to_grid
    _, fields, _ = _run(9, _beats(20, drop_at=9))
    for g in fields[1:]:
        assert np.array_equal(g, fields[0]), "no wobble, no pump, not even on a drop"
    g = frame_to_grid(_picture(), ROWS, COLS, 0.5, mirror=False)
    lo, hi = np.percentile(g, 2), np.percentile(g, 98)
    want = np.clip((g - lo) / (hi - lo), 0, 1)
    assert np.abs(fields[0] - want).max() < 1e-5, "brightness straight onto the ramp"
    s = _scene(9)
    assert s.quiet_fx


def test_mode9_steps_to_the_next_mono_palette_on_each_drop():
    names = CLEAR_MODES[9]["palettes"]
    assert {"phosphor", "amber", "ice", "blood", "void"} <= set(names)
    for start, first in (("amber", "amber"), ("thermal", names[0])):
        s, c = _scene(9), _Canvas()
        s.ctx.palette_name = start
        f = Features(bpm=128.0, beat_count=1)
        s.update(1 / 30, f, c)
        assert s.mono_palette == first
        assert np.array_equal(s.own_lut(), palette.get(first))
        s.update(1 / 30, Features(bpm=128.0, beat_count=2, drop_event=True), c)
        nxt = names[(names.index(first) + 1) % len(names)]
        assert s.mono_palette == nxt
        mid = s.own_lut()
        assert not np.array_equal(mid, palette.get(nxt)), "fades, does not cut"
        for _ in range(40):
            s.update(1 / 30, Features(bpm=128.0, beat_count=3), c)
        assert np.array_equal(s.own_lut(), palette.get(nxt))
        assert s.mono_palette == nxt, "beats alone never change it"


def test_mode9_leaves_the_resolved_colours_alone():
    s, c = _scene(4), _Canvas()
    s.update(1 / 30, _features(0, beat=True), c)        # leaves mode 4's picture cached
    s.ctx.video_clear = 9
    s.update(1 / 30, _features(4, beat=True), c)
    assert np.array_equal(s.tint(_fg()), _fg())
    dim = s.own_lut(brightness=0.5).astype(int)
    assert np.abs(dim - palette.get(s.mono_palette).astype(int) // 2).max() <= 1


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
