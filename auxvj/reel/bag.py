"""The bag of segments: every fixed-length piece of every clip, drawn at
random without repeats until all have been shown, then a fresh round.

Every clip is cut into segments of `clip` seconds (the last one of a clip may
be shorter; a leftover under MIN_LAST seconds joins the one before it). All
segments of all clips go into one bag. Each draw takes a random one that is
still in the bag, never from the clip just shown when another clip has
segments left -- and if one clip holds so many of the remaining segments that
the rest could no longer keep them apart, it goes first. When the bag is
empty, a new round refills it. Left running, every segment of every clip is
shown once before any is shown twice.

The bag lives in a JSON file (reel-state.json), rewritten after every draw,
so closing and reopening carries on with the same round. When the folder
changes, segments of deleted clips leave the bag, segments of new clips join
it, and what was already shown this round stays shown. A different clip
length or folder starts a fresh bag.

Clip lengths come from OpenCV's frame count and are cached in the same file
by size and modification time, so a restart does not open every clip again.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass

import numpy as np

from ..video import clip_duration, expand_paths

STATE_VERSION = 1
#: A clip's last segment shorter than this (s) joins the one before it.
MIN_LAST = 1.0


@dataclass(frozen=True)
class Segment:
    video: str           # path relative to the folder, with forward slashes
    index: int           # 0-based segment of that clip
    count: int           # segments in that clip
    start: float         # seconds
    end: float

    @property
    def id(self) -> str:
        return seg_id(self.video, self.index)

    @property
    def length(self) -> float:
        return self.end - self.start


def seg_id(video: str, index: int) -> str:
    return f"{video}#{index}"


def video_of(sid: str) -> str:
    return sid.rsplit("#", 1)[0]


def split(duration: float | None, clip: float) -> list[tuple[float, float]]:
    """[(start, end)] for a clip of `duration` seconds."""
    if not duration or duration <= 0 or not math.isfinite(duration):
        return []
    n = int(duration // clip)
    if duration - n * clip >= MIN_LAST or n == 0:
        n += 1
    bounds = [(i * clip, (i + 1) * clip) for i in range(n)]
    bounds[-1] = (bounds[-1][0], duration)
    return bounds


def probe_duration(path: str) -> float | None:
    """Clip length in seconds via OpenCV, or None if it will not open."""
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return None
        return clip_duration(cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS))
    finally:
        cap.release()


class Bag:
    def __init__(self, folder: str, clip: float, state_path: str,
                 rng: np.random.Generator | None = None, probe=probe_duration):
        self.folder = os.path.abspath(os.path.expanduser(folder))
        self.clip = float(clip)
        self.state_path = state_path
        self.rng = rng if rng is not None else np.random.default_rng()
        self.probe = probe
        self.segments: dict[str, Segment] = {}
        self.remaining: list[str] = []
        self.round = 1
        self.last: str | None = None          # video of the last segment shown
        self.files: dict[str, dict] = {}      # duration cache
        self.notes: list[str] = []            # what load() changed, to print
        self.load()

    # -- the folder and the saved state ------------------------------------
    def _scan(self) -> None:
        cache = self.files
        files: dict[str, dict] = {}
        segs: dict[str, Segment] = {}
        for path in expand_paths([self.folder]):
            rel = os.path.relpath(path, self.folder).replace(os.sep, "/")
            try:
                st = os.stat(path)
            except OSError:
                continue
            old = cache.get(rel)
            if old and old.get("size") == st.st_size and old.get("mtime") == int(st.st_mtime):
                dur = old.get("duration")
            else:
                dur = self.probe(path)
            files[rel] = {"size": st.st_size, "mtime": int(st.st_mtime), "duration": dur}
            bounds = split(dur, self.clip)
            for i, (a, b) in enumerate(bounds):
                s = Segment(rel, i, len(bounds), a, b)
                segs[s.id] = s
        self.files = files
        self.segments = segs

    def load(self) -> None:
        state = self._read()
        same = (state.get("version") == STATE_VERSION
                and state.get("folder") == self.folder
                and float(state.get("clip", -1)) == self.clip)
        if same:
            self.files = dict(state.get("files") or {})
        self._scan()
        if not same:
            if state:
                self.notes.append("new bag (folder or --clip changed)")
            self._new_round(first=True)
        else:
            known = set(state.get("known") or [])
            self.round = int(state.get("round", 1))
            self.last = state.get("last")
            kept = [s for s in state.get("remaining") or [] if s in self.segments]
            gone = len(state.get("remaining") or []) - len(kept)
            new = [s for s in self.segments if s not in known]
            self.remaining = kept + new
            if gone:
                self.notes.append(f"{gone} segment(s) of removed clips left the bag")
            if new:
                self.notes.append(f"{len(new)} new segment(s) joined the bag")
            if not self.remaining:
                self._new_round()
        self.save()

    def _read(self) -> dict:
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self) -> None:
        data = {
            "version": STATE_VERSION, "folder": self.folder, "clip": self.clip,
            "round": self.round, "last": self.last,
            "remaining": self.remaining, "known": sorted(self.segments),
            "files": self.files,
        }
        d = os.path.dirname(os.path.abspath(self.state_path))
        os.makedirs(d, exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, self.state_path)

    # -- drawing --------------------------------------------------------------
    def _new_round(self, first: bool = False) -> None:
        if not first:
            self.round += 1
        self.remaining = sorted(self.segments)

    @property
    def total(self) -> int:
        return len(self.segments)

    @property
    def shown(self) -> int:
        """Segments shown this round."""
        return self.total - len(self.remaining)

    def peek(self) -> Segment | None:
        """Choose the next segment without taking it out of the bag."""
        if not self.segments:
            return None
        if not self.remaining:
            self._new_round()
        rem = self.remaining
        counts: dict[str, int] = {}
        for s in rem:
            v = video_of(s)
            counts[v] = counts.get(v, 0) + 1
        n = len(rem)
        top = max(counts, key=lambda v: counts[v])
        if top != self.last and counts[top] > n - counts[top]:
            # Any other choice would leave this clip's segments with too few
            # others to keep them apart.
            cands = [s for s in rem if video_of(s) == top]
        else:
            cands = [s for s in rem if video_of(s) != self.last] or rem
        return self.segments[cands[int(self.rng.integers(len(cands)))]]

    def take(self, seg: Segment) -> None:
        """Mark a segment shown (when it comes on screen) and save."""
        if not self.remaining:
            self._new_round()
        if seg.id in self.remaining:
            self.remaining.remove(seg.id)
        self.last = seg.video
        self.save()

    def draw(self) -> Segment | None:
        seg = self.peek()
        if seg is not None:
            self.take(seg)
        return seg
