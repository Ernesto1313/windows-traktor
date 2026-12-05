"""scenes.pattern, [palettes] by kind of scene, and dynamics.shake.

Run with pytest, or directly:  python tests/test_rotation.py
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj import palette
from auxvj.analysis import Features
from auxvj.app import App, build_parser
from auxvj.config import Config
from auxvj.rotation import BassShake, KindPalettes, Pattern, scene_kind

PATTERN = ["camera", "scene", "video", "camera", "scene"]
PALETTES = {"camera": ["navidad_rojo", "dorado", "mono"],
            "video": ["navidad_verde", "nieve", "ice"],
            "scene": ["navidad", "fire", "dorado"]}


class _Scene:
    def __init__(self, name, camera=False):
        self.name, self.wants_camera = name, camera


class _Video(_Scene):
    clear_mode = 9

    def __init__(self):
        super().__init__("video")
        self.mono_palette = None

    @property
    def quiet_fx(self):
        return True

    def set_mono(self, name):
        self.mono_palette = name


class _Trans:
    style = "fade"

    def begin(self, style):
        self.style = style


def _app(pattern=PATTERN, palettes=PALETTES, camera=True) -> App:
    app = App(build_parser().parse_args([]))
    app.ctx = SimpleNamespace(rng=np.random.default_rng(1), video_clear=9)
    app.scenes = [_Scene("camera", camera=True), _Scene("pulse_rings"),
                  _Scene("pulse_tunnel"), _Scene("pulse_grid"), _Video()]
    app.scene_i = 0
    app.camera = SimpleNamespace(available=True) if camera else None
    app.trans = _Trans()
    app.analyzer = SimpleNamespace(get=lambda: Features(bpm=128.0, bpm_confidence=0.9))
    app.section_cfg = {"drop": {"palette": "acid"}}
    cfg = Config({"scenes": {"pattern": pattern}, "palettes": palettes,
                  "dynamics": {"shake": 1.5}})
    app._load_rotation(cfg)
    return app


def _switch(app):
    app.trans_prog = app.prev_scene = None
    app._move_on(Features(bpm=128.0, bpm_confidence=0.9))
    return app.scene


def test_kinds():
    assert scene_kind(_Scene("camera", True)) == "camera"
    assert scene_kind(_Video()) == "video"
    assert scene_kind(_Scene("pulse_rings")) == "scene"


def test_pattern_loops_in_order_and_never_repeats_a_scene():
    app = _app()
    kinds, plain = [scene_kind(app.scene)], []
    for _ in range(20):
        sc = _switch(app)
        kinds.append(scene_kind(sc))
        if scene_kind(sc) == "scene":
            plain.append(sc.name)
    want = (["camera", "scene", "video", "camera", "scene"] * 5)[:21]
    assert kinds == want
    assert all(a != b for a, b in zip(plain, plain[1:])), plain


def test_manual_switch_and_the_pattern_carries_on_from_there():
    app = _app()
    app.set_scene(4)                       # by hand: the video
    assert app.pattern.pos == 2
    assert scene_kind(_switch(app)) == "camera"
    app.set_scene(1)                       # by hand: a scene, from the camera slot 3
    assert app.pattern.pos == 4
    assert scene_kind(_switch(app)) == "camera"


def test_no_camera_skips_its_slots():
    app = _app(camera=False)
    kinds = [scene_kind(_switch(app)) for _ in range(6)]
    assert "camera" not in kinds and "video" in kinds


def test_without_pattern_drop_cuts_and_sections_paint_as_before():
    app = _app(pattern=[], palettes={})
    assert not app.pattern and not app.kind_pal
    app._apply_section(Features(bpm=128.0, section="drop", drop_event=True))
    assert app.scene_i != 0                                 # the drop cut away
    assert palette.PALETTE_NAMES[app.palette_i] == "acid"   # the section's palette


def test_with_pattern_drop_does_not_cut_nor_repaint():
    app = _app()
    pal = app.palette_i
    app._apply_section(Features(bpm=128.0, section="drop", drop_event=True))
    assert app.scene_i == 0 and app.palette_i == pal


def test_each_kind_takes_its_own_next_palette_never_the_previous():
    app = _app()
    seen = [(scene_kind(app.scene), palette.PALETTE_NAMES[app.palette_i])]
    for _ in range(15):
        sc = _switch(app)
        name = palette.PALETTE_NAMES[app.palette_i]
        seen.append((scene_kind(sc), name))
        if scene_kind(sc) == "video":
            assert sc.mono_palette == name          # mode 9 starts on it
    for kind, name in seen:
        assert name in PALETTES[kind], (kind, name)
    names = [n for _, n in seen]
    assert all(a != b for a, b in zip(names, names[1:])), names
    cams = [n for k, n in seen if k == "camera"]
    assert cams[:3] == ["navidad_rojo", "dorado", "mono"]


def test_avoid_skips_the_palette_on_screen():
    kp = KindPalettes({"scene": ["dorado", "fire"]}, palette.PALETTE_NAMES)
    assert kp.next("scene", avoid="dorado") == "fire"
    assert kp.next("scene", avoid="fire") == "dorado"
    assert KindPalettes({"scene": ["dorado"]}, palette.PALETTE_NAMES).next(
        "scene", avoid="dorado") == "dorado"
    assert kp.next("camera") is None


def test_new_palettes_exist_and_reach_white():
    for name in ("navidad_rojo", "navidad_verde", "dorado", "nieve", "navidad"):
        lut = palette.get(name)
        assert name in palette.PALETTE_NAMES and lut[-1].min() >= 240, name


def test_pattern_sync_ignores_unnamed_scenes():
    p = Pattern(["camera", "video"])
    p.pos = 1
    p.sync(_Scene("pulse_rings"))
    assert p.pos == 1


def _frame():
    f = np.zeros((90, 160, 3), np.uint8)
    f[30:60, 60:100] = 200
    return f


def _feat(**kw):
    base = dict(kick=0.0, kick_hold=0.0, drop_glow=0.0, kick_count=0, section="groove",
                silent=False)
    base.update(kw)
    return SimpleNamespace(**base)


def test_shake_moves_and_lights_with_the_kick_and_more_on_a_drop():
    frame = _frame()
    sh = BassShake(1.5, np.random.default_rng(0))
    for _ in range(60):
        sh.update(1 / 30, _feat(kick_hold=1.0))
    still = sh.apply(frame, _feat(kick=0.0))
    assert np.array_equal(still, frame), "no kick, full bass: untouched"
    hit = sh.apply(frame, _feat(kick=1.0, kick_count=1))
    assert not np.array_equal(hit, frame) and hit.sum() > frame.sum()
    drop = sh.apply(frame, _feat(kick=1.0, kick_count=1, drop_glow=1.0))
    assert drop.sum() > hit.sum()
    assert sh.hit(_feat(kick=1.0, drop_glow=1.0)) > sh.hit(_feat(kick=1.0))


def test_no_bass_is_slower_and_darker():
    sh = BassShake(1.5)
    for _ in range(150):
        sh.update(1 / 30, _feat(kick_hold=0.0, section="break"))
    assert sh.speed() < 0.65
    assert sh.apply(_frame(), _feat()).sum() < _frame().sum() * 0.8
    assert sh.apply(_frame(), _feat(), weight=0.0).sum() == _frame().sum()


def test_shake_off_by_default():
    app = App(build_parser().parse_args([]))
    assert not app.shake and not app.pattern and not app.kind_pal
    assert Config({}).shake == 0.0 and Config({}).scene_pattern == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
