"""reel: the bag (full coverage without repeats, never the same clip twice in
a row, persistence, a changed folder) and every transition drawing.

Run with pytest, or directly:  python tests/test_reel.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auxvj.reel.app import DEFAULT_FOLDER, build_parser, clips_folder
from auxvj.reel.bag import Bag, split, video_of
from auxvj.reel.transitions import Transitions

#: Fake clip lengths (s); the probe reads them from the file's name.
LENGTHS = {"a.mp4": 40.0, "b.mp4": 12.0, "c.mp4": 6.5, "d.mp4": 30.0, "e.mp4": 3.0}


def _probe(path):
    return LENGTHS.get(os.path.basename(path))


class _Folder:
    def __init__(self, names=LENGTHS):
        self.dir = tempfile.mkdtemp(prefix="reel-test-")
        self.clips = os.path.join(self.dir, "clips")
        os.makedirs(self.clips)
        self.state = os.path.join(self.dir, "state", "reel-state.json")
        for n in names:
            self.add(n)

    def add(self, name):
        with open(os.path.join(self.clips, name), "wb") as fh:
            fh.write(name.encode())

    def remove(self, name):
        os.remove(os.path.join(self.clips, name))

    def bag(self, seed=0, clip=6.0):
        return Bag(self.clips, clip, self.state, np.random.default_rng(seed), probe=_probe)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def test_split_into_fixed_segments_with_a_shorter_last():
    assert split(61.0, 6.0)[-1] == (60.0, 61.0)
    assert len(split(61.0, 6.0)) == 11
    assert split(60.5, 6.0)[-1] == (54.0, 60.5)      # a 0.5 s leftover joins the last
    assert split(3.0, 6.0) == [(0.0, 3.0)]
    assert split(None, 6.0) == [] and split(0.0, 6.0) == []


def test_every_segment_once_per_round_never_the_same_clip_twice_in_a_row():
    f = _Folder()
    try:
        bag = f.bag()
        total = bag.total
        assert total == sum(len(split(d, 6.0)) for d in LENGTHS.values())
        prev = None
        for rnd in range(3):
            seen = []
            for _ in range(total):
                seg = bag.draw()
                seen.append(seg.id)
                assert seg.video != prev, (rnd, seen[-3:])
                prev = seg.video
            assert sorted(seen) == sorted(bag.segments), f"round {rnd}: not every segment"
            assert bag.shown == total
        assert bag.round == 3
    finally:
        f.close()


def test_one_dominant_clip_gets_as_few_repeats_as_possible():
    # When one clip holds most of the bag, some repeats cannot be avoided; the
    # bag leads with that clip so there are no more than that.
    f = _Folder({"a.mp4": 0, "b.mp4": 0, "c.mp4": 0, "e.mp4": 0})
    try:
        for seed in range(20):
            os.path.exists(f.state) and os.remove(f.state)
            bag = f.bag(seed)
            vids = [bag.draw().video for _ in range(bag.total)]
            n_a = vids.count("a.mp4")
            least = max(0, n_a - 1 - (len(vids) - n_a))
            assert least > 0
            pairs = sum(1 for x, y in zip(vids, vids[1:]) if x == y)
            assert pairs == least, (seed, vids)
    finally:
        f.close()


def test_progress_survives_a_restart():
    f = _Folder()
    try:
        bag = f.bag(1)
        first = [bag.draw().id for _ in range(10)]
        last = bag.last
        again = f.bag(2)                                 # a new process
        assert again.shown == 10 and again.round == 1 and again.last == last
        rest = [again.draw().id for _ in range(again.total - 10)]
        assert sorted(first + rest) == sorted(again.segments)
        assert again.draw() is not None and again.round == 2
    finally:
        f.close()


def test_changed_folder_keeps_what_was_shown():
    f = _Folder()
    try:
        bag = f.bag(3)
        shown = {bag.draw().id for _ in range(12)}
        f.remove("b.mp4")
        f.add("z.mp4")
        LENGTHS["z.mp4"] = 18.0
        bag = f.bag(4)
        assert not any(video_of(s) == "b.mp4" for s in bag.segments)
        assert {"z.mp4#0", "z.mp4#1", "z.mp4#2"} <= set(bag.remaining)
        assert not set(bag.remaining) & shown, "a shown segment came back"
        assert any("new segment" in n for n in bag.notes)
        rest = {bag.draw().id for _ in range(len(bag.remaining))}
        assert rest | (shown & set(bag.segments)) == set(bag.segments)
    finally:
        LENGTHS.pop("z.mp4", None)
        f.close()


def test_other_clip_length_starts_a_fresh_bag_and_durations_are_cached():
    f = _Folder()
    try:
        bag = f.bag()
        for _ in range(5):
            bag.draw()
        calls = []
        Bag(f.clips, 6.0, f.state, probe=lambda p: calls.append(p) or _probe(p))
        assert calls == [], "unchanged clips are not probed again"
        fresh = f.bag(clip=4.0)
        assert fresh.shown == 0 and fresh.notes
        with open(f.state, encoding="utf-8") as fh:
            assert json.load(fh)["clip"] == 4.0
    finally:
        f.close()


def test_corrupt_state_is_ignored():
    f = _Folder()
    try:
        os.makedirs(os.path.dirname(f.state), exist_ok=True)
        with open(f.state, "w") as fh:
            fh.write("{not json")
        assert f.bag().shown == 0
    finally:
        f.close()


def _frames(w, h):
    rng = np.random.default_rng(0)
    a = np.full((h, w, 3), (200, 40, 40), np.uint8)
    b = np.full((h, w, 3), (40, 200, 40), np.uint8)
    a[::7] = rng.integers(0, 255, (len(range(0, h, 7)), w, 3), dtype=np.uint8)
    return a, b


def test_every_transition_draws_and_runs_from_a_to_b():
    w, h = 640, 360
    a, b = _frames(w, h)
    fx = Transitions(w, h, np.random.default_rng(5))
    assert len(fx.NAMES) >= 10
    for name in fx.NAMES:
        for rep in range(3):                   # several random directions
            fx.begin(name)
            mids = []
            for t in np.linspace(0.0, 1.0, 9):
                out = fx.render(a, b, float(t))
                assert out.shape == a.shape and out.dtype == np.uint8, name
                mids.append(out)
            assert np.abs(mids[0].astype(int) - a).mean() < 3, f"{name} starts on a"
            assert np.abs(mids[-1].astype(int) - b).mean() < 3, f"{name} ends on b"
            if name != "black":                # both clips on screen half-way
                m = mids[4].reshape(-1, 3).astype(int)
                has_a = (np.abs(m - (200, 40, 40)).sum(1) < 60).any()
                has_b = (np.abs(m - (40, 200, 40)).sum(1) < 60).any()
                assert has_a and has_b or name in ("crossfade", "zoom_in", "zoom_out",
                                                   "spin"), name


def test_pick_never_repeats_the_previous():
    fx = Transitions(64, 36, np.random.default_rng(0))
    prev = None
    for _ in range(200):
        n = fx.pick(prev)
        assert n != prev
        prev = n


def test_transition_cost_per_frame():
    w, h = 640, 360
    a, b = _frames(w, h)
    fx = Transitions(w, h, np.random.default_rng(1))
    worst = 0.0
    for name in fx.NAMES:
        fx.begin(name)
        t0 = time.perf_counter()
        for t in np.linspace(0, 1, 20):
            fx.render(a, b, float(t))
        worst = max(worst, (time.perf_counter() - t0) / 20)
    assert worst < 0.02, f"slowest transition {worst * 1000:.1f} ms/frame"


def test_clips_folder():
    def folder(*argv):
        parser = build_parser()
        return clips_folder(parser, parser.parse_args(list(argv)))
    assert folder() == DEFAULT_FOLDER
    assert DEFAULT_FOLDER.endswith(os.path.join("Videos", "aux"))
    assert folder("D:/clips") == "D:/clips"
    assert folder("--folder", "D:/clips") == "D:/clips"
    assert folder("D:/clips", "--folder", "D:/clips") == "D:/clips"
    try:
        folder("D:/a", "--folder", "D:/b")
    except SystemExit:
        pass
    else:
        raise AssertionError("two different folders were accepted")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
