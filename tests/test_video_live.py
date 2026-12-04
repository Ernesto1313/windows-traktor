"""Live control of the still video: `l` toggles video_clear, `j` pins the
video scene, and while it is on screen nothing outside it follows the music.

Run with pytest, or directly:  python tests/test_video_live.py
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj.analysis import Features
from auxvj.app import GLOBAL_KEYS, App, build_parser


class _Scene:
    wants_camera = False

    def __init__(self, name, still=False):
        self.name, self._still = name, still

    @property
    def quiet_fx(self):
        return self._still


class _Trans:
    style = "fade"

    def begin(self, style):
        self.style = style


def _app(video_still=True) -> App:
    app = App(build_parser().parse_args([]))
    app.ctx = SimpleNamespace(video_clear=video_still, rng=np.random.default_rng(0))
    app.scenes = [_Scene("tunnel"), _Scene("video", video_still), _Scene("rings")]
    app.scene_i = 0
    app.camera = None
    app.trans = _Trans()
    app.analyzer = SimpleNamespace(get=lambda: Features(bpm=128.0, bpm_confidence=0.9))
    app.section_cfg = {"drop": {"transition": "iris", "brightness": 1.5, "ramp": "blocks",
                                "scenes": ["tunnel", "rings"]}}
    return app


def test_global_keys_are_free_letters_and_not_e():
    combos = [(v[0], len(v) > 4 and v[4]) for v in GLOBAL_KEYS.values()]
    assert len(combos) == len(set(combos))
    assert "E" not in {c[0] for c in combos}
    assert GLOBAL_KEYS["next video mode"][:4] == ("L", False, "K_l", False)
    assert GLOBAL_KEYS["previous video mode"] == ("L", False, "K_l", True, True)
    assert GLOBAL_KEYS["pin video"][2] == "K_j"


def test_transitions_touching_the_still_video_are_a_plain_fade():
    app = _app()
    app.set_scene(1)                                     # into the video
    assert app.trans.style == "fade" and app.still(), "still during the fade in"
    app.trans_prog = None
    app.prev_scene = None
    app.set_scene(2, style="flash")                      # a drop cutting away from it
    assert app.trans.style == "fade"
    app.trans_prog = app.prev_scene = None
    app.set_scene(0, style="iris")                       # nothing still involved
    assert app.trans.style == "iris" and not app.still()


def test_without_clear_nothing_changes():
    app = _app(video_still=False)
    app.set_scene(1, style="iris")
    assert app.trans.style == "iris" and not app.still()


def test_pin_holds_the_video_against_auto_and_drops():
    app = _app()
    app.toggle_video_pin()
    assert app.video_pinned and app.scene.name == "video"
    app.trans_prog = app.prev_scene = None
    app._last_switch = -1e9
    app._auto_switch(Features(bpm=128.0, bpm_confidence=0.9, beat_count=64))
    app._apply_section(Features(bpm=128.0, section="drop", drop_event=True))
    assert app.scene.name == "video"
    app.toggle_video_pin()                               # released: auto moves on again
    assert not app.video_pinned
    app._apply_section(Features(bpm=128.0, section="drop", drop_event=True))
    assert app.scene.name != "video"


def test_section_brightness_and_ramp_wait_until_the_video_is_gone():
    app = _app()
    app.set_scene(1)
    app.trans_prog = app.prev_scene = None
    bri, ramp = app.brightness, app.ramp_i
    app.auto = False
    app._apply_section(Features(bpm=128.0, section="drop"))
    assert (app.brightness, app.ramp_i) == (bri, ramp)
    assert app._pending_look == {"brightness": 1.5, "ramp": "blocks"}


def test_l_steps_through_the_modes_with_a_big_notice():
    app = _app()
    app.ctx.video_clear = 3
    app.cycle_video_mode(1)
    assert app.ctx.video_clear == 4 and app.big_msg == "VIDEO 4 · color real"
    app.cycle_video_mode(-1)
    app.cycle_video_mode(-1)
    assert app.ctx.video_clear == 2 and app.big_msg.startswith("VIDEO 2")
    app.ctx.video_clear = 8
    app.cycle_video_mode(1)
    assert app.ctx.video_clear == 9 and app.big_msg == "VIDEO 9 · mono estable"
    app.cycle_video_mode(1)
    assert app.ctx.video_clear == 0, "wraps round"
    app.ctx.video_clear = True                           # an old preset's value
    app.cycle_video_mode(-1)
    assert app.ctx.video_clear == 7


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
