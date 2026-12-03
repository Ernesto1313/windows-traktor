"""The video scene's shuffle: random clips, random starts, cuts on phrases.

The choices are pure functions, tested directly. The player is then run for
real on two small clips written by OpenCV (every frame a keyframe, so seeks
are exact), and the scene's phrase counting with a fake player.

Run with pytest, or directly:  python tests/test_video_shuffle.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj.analysis import Features
from auxvj.video import VideoPlayer, clip_duration, pick_clip, pick_start

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "tools"))
import prep_clips  # noqa: E402


# -- pure choices -----------------------------------------------------------

def test_pick_clip_never_repeats_the_previous_one():
    rng = np.random.default_rng(0)
    for n in (2, 3, 7):
        prev, seen = 0, set()
        for _ in range(500):
            i = pick_clip(n, prev, rng)
            assert 0 <= i < n and i != prev, (n, prev, i)
            seen.add(i)
            prev = i
        assert seen == set(range(n)), "every clip comes up"


def test_pick_clip_is_even_among_the_others():
    rng = np.random.default_rng(1)
    counts = np.bincount([pick_clip(5, 2, rng) for _ in range(20000)], minlength=5)
    assert counts[2] == 0
    others = counts[[0, 1, 3, 4]]
    assert others.min() > 0.9 * 20000 / 4 and others.max() < 1.1 * 20000 / 4, counts


def test_pick_clip_edge_cases():
    rng = np.random.default_rng(2)
    assert pick_clip(1, 0, rng) == 0                 # a single clip repeats
    assert pick_clip(0, None, rng) == 0
    assert {pick_clip(2, 0, rng) for _ in range(50)} == {1}
    assert {pick_clip(4, None, rng) for _ in range(400)} == {0, 1, 2, 3}
    assert {pick_clip(3, 9, rng) for _ in range(300)} == {0, 1, 2}   # stale prev


def test_pick_start_stays_clear_of_the_end():
    rng = np.random.default_rng(3)
    starts = [pick_start(600.0, 20.0, rng) for _ in range(5000)]
    assert min(starts) >= 0.0 and max(starts) <= 580.0
    assert min(starts) < 30.0 and max(starts) > 550.0, "spread over the whole clip"


def test_pick_start_without_a_usable_duration_starts_at_zero():
    rng = np.random.default_rng(4)
    for duration in (None, 0.0, -1.0, float("nan"), float("inf"), 4.0, 5.0):
        assert pick_start(duration, 5.0, rng) == 0.0, duration


def test_clip_duration_from_opencv_properties():
    assert clip_duration(250, 25.0) == 10.0
    for frames, fps in ((0, 25.0), (-1, 25.0), (250, 0.0), (float("nan"), 25.0),
                        (250, float("inf")), (None, 25.0)):
        assert clip_duration(frames, fps) is None, (frames, fps)


# -- the player, for real ---------------------------------------------------

def _write_clip(path: str, seconds: float, fps: int = 25, level: int = 0) -> None:
    """A small clip whose brightness says which clip and which second it is."""
    import cv2
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), fps, (64, 48))
    for i in range(int(seconds * fps)):
        frame = np.full((48, 64, 3), level + (i // fps) % 2 * 10, np.uint8)
        out.write(frame)
    out.release()


def _wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_player_shuffles_fragments():
    tmp = tempfile.mkdtemp()
    try:
        paths = [os.path.join(tmp, f"clip{i}.avi") for i in range(3)]
        for i, p in enumerate(paths):
            _write_clip(p, 40.0, level=60 * i + 20)
        player = VideoPlayer(paths, shuffle=True, rng=np.random.default_rng(5))
        assert player.start(), player.error
        try:
            assert player.last_seek_s is not None
            prev, starts = player.index, [player.position]
            for _ in range(8):
                last = player.last_jump_s
                player.next_clip(tail=12.0)
                assert player.index != prev
                prev = player.index
                assert _wait(lambda: player.last_jump_s is not last), "jump never landed"
                assert 0.0 <= player.position <= 40.0 - 12.0, player.position
                starts.append(player.position)
                # The frame shown is from the clip it jumped to.
                assert _wait(lambda: abs(float(player.raw().mean()) * 255
                                         - (60 * prev + 20)) < 15)
            assert len({round(s) for s in starts}) > 3, "starts vary"
            assert player.raw() is not None
        finally:
            player.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_player_without_shuffle_plays_in_order_from_the_start():
    tmp = tempfile.mkdtemp()
    try:
        paths = [os.path.join(tmp, f"clip{i}.avi") for i in range(3)]
        for p in paths:
            _write_clip(p, 4.0)
        player = VideoPlayer(paths, rng=np.random.default_rng(6))
        assert player.start(), player.error
        try:
            order = [player.index]
            for _ in range(4):
                player.next_clip()
                order.append(player.index)
            assert order == [0, 1, 2, 0, 1]
            time.sleep(0.3)
            assert player.position == 0.0 and player.last_seek_s is None
        finally:
            player.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_player_keeps_the_last_frame_while_jumping():
    """The jump runs on the decode thread; the scene never sees a gap."""
    tmp = tempfile.mkdtemp()
    try:
        paths = [os.path.join(tmp, f"clip{i}.avi") for i in range(2)]
        for p in paths:
            _write_clip(p, 20.0)
        player = VideoPlayer(paths, shuffle=True, rng=np.random.default_rng(7))
        assert player.start()
        try:
            gaps = 0
            for _ in range(10):
                player.next_clip()
                t_end = time.time() + 0.3
                while time.time() < t_end:
                    gaps += player.raw() is None or not player.available
                    time.sleep(0.002)
            assert gaps == 0
        finally:
            player.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# -- the scene's phrase counting --------------------------------------------

class _FakePlayer:
    available = True
    speed = 1.0

    def __init__(self):
        self.tails: list[float] = []

    def next_clip(self, delta=1, tail=None):
        self.tails.append(tail)

    def grid(self, rows, cols, aspect):
        return np.zeros((rows, cols), np.float32)

    edges_grid = grid


def _run_scene(phrases: int, beats: int, drop_at: int | None = None):
    from auxvj.scenes.video_ascii import VideoAscii
    ctx = SimpleNamespace(video_fragment_phrases=phrases, cell_aspect=0.5,
                          rng=np.random.default_rng(8), videos=[])
    scene = VideoAscii(ctx, 10, 20)
    scene._started, scene.player = True, _FakePlayer()
    canvas = SimpleNamespace(draw_field=lambda *a, **k: None)
    for beat in range(beats):
        f = Features(bpm=120.0, beat_count=beat, drop_event=(beat == drop_at))
        scene.update(1 / 30, f, canvas)
    return scene.player.tails, scene.player.speed


def test_scene_cuts_every_n_phrases():
    assert len(_run_scene(2, 16 * 8)[0]) == 3       # phrases 2, 4, 6 (as before)
    assert len(_run_scene(1, 16 * 8)[0]) == 7
    assert len(_run_scene(4, 16 * 8)[0]) == 1
    assert len(_run_scene(0, 16 * 8)[0]) == 7       # nonsense -> every phrase


def test_scene_drop_cuts_and_tail_matches_fragment_length():
    tails, speed = _run_scene(2, 20, drop_at=10)
    assert len(tails) == 1
    # 2 phrases x 16 beats at 120 BPM is 16 s, times the playback speed
    # the scene set from the (quiet) energy.
    assert 0.3 < speed < 1.0
    assert abs(tails[0] - 16.0 * speed) < 1e-6, (tails, speed)


# -- tools/prep_clips.py ----------------------------------------------------

def test_prep_plan_skips_nothing_twice_and_keeps_names_apart():
    pairs = dict(prep_clips.plan(["a.MOD", "b.mov", "b.avi", os.path.join("day2", "a.MOD")]))
    assert pairs["a.MOD"] == "a.mp4"
    assert pairs["b.mov"] == "b_mov.mp4" and pairs["b.avi"] == "b_avi.mp4"
    assert pairs[os.path.join("day2", "a.MOD")] == os.path.join("day2", "a.mp4")


def test_prep_finds_camcorder_files_and_skips_converted_ones():
    tmp = tempfile.mkdtemp()
    try:
        src, dst = os.path.join(tmp, "src"), os.path.join(tmp, "dst")
        os.makedirs(os.path.join(src, "sub"))
        for name in ("MOV001.MOD", "MOV001.MOI", "x.jpg", os.path.join("sub", "c.MTS")):
            open(os.path.join(src, name), "wb").close()
        assert prep_clips.find_sources(src) == ["MOV001.MOD", os.path.join("sub", "c.MTS")]
        os.makedirs(dst)
        open(os.path.join(dst, "MOV001.mp4"), "wb").write(b"x")
        # Dry run: only the missing one is listed.
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert prep_clips.main([src, dst, "--dry-run"]) == 0
        out = buf.getvalue()
        assert "1 already converted, 1 to do" in out and "MOV001.MOD" not in out, out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_prep_ffmpeg_arguments():
    args = prep_clips.ffmpeg_args("ffmpeg", "in.MOD", "out.part.mp4", 640, 25, 23)
    joined = " ".join(args)
    for piece in ("-an", "-preset veryfast", "-g 25", "-c:v libx264", "min(640\\,iw*sar)",
                  "bwdif=deint=interlaced"):
        assert piece in joined, piece
    assert args[-1] == "out.part.mp4"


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
