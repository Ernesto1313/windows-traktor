"""Video files as a frame source, so any clip can become an ASCII scene.

Decoding runs on its own thread at the clip's own frame rate, so a slow file
can never stall the render loop -- the scene just keeps drawing the last frame.

With `shuffle`, every clip change jumps to a random fragment instead: a random
clip (never the one just shown) from a random position. That turns a folder of
long recordings -- a camcorder's afternoon, a film -- into an endless supply of
short cuts. The jump itself (opening the file and seeking) also happens on the
decode thread, so the screen holds the last frame while it lands.
"""

from __future__ import annotations

import os
import threading
import time

import numpy as np

from .camera import frame_to_edges, frame_to_grid

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".gif")

#: Seconds kept clear at the end of a clip when picking a random start, so a
#: fragment does not run off the end and wrap round to the first frame.
MIN_TAIL_SECONDS = 5.0


def expand_paths(entries) -> list[str]:
    """Accept files, directories or globs and return a sorted list of clips."""
    import glob

    out: list[str] = []
    for entry in entries or ():
        path = os.path.expanduser(str(entry))
        if os.path.isdir(path):
            for root, _, files in os.walk(path):
                out += [os.path.join(root, f) for f in sorted(files)
                        if f.lower().endswith(VIDEO_EXTS)]
        elif any(ch in path for ch in "*?["):
            out += [p for p in sorted(glob.glob(path))
                    if p.lower().endswith(VIDEO_EXTS)]
        elif os.path.isfile(path):
            out.append(path)
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def pick_clip(n: int, prev: int | None, rng: np.random.Generator) -> int:
    """A random clip index out of n, never `prev` unless it is the only one."""
    if n <= 1:
        return 0
    if prev is None or not 0 <= prev < n:
        return int(rng.integers(n))
    i = int(rng.integers(n - 1))           # one of the other n-1 clips
    return i + 1 if i >= prev else i


def pick_start(duration: float | None, tail: float, rng: np.random.Generator) -> float:
    """A random start in seconds, leaving `tail` seconds before the end.

    A file that does not report its length (live streams, some containers)
    starts at 0, and so does one shorter than the tail.
    """
    if duration is None or not np.isfinite(duration) or duration <= tail:
        return 0.0
    return float(rng.uniform(0.0, duration - tail))


def clip_duration(frame_count: float, fps: float) -> float | None:
    """Length in seconds from OpenCV's frame count and rate, or None if unknown."""
    if not (frame_count and fps) or frame_count <= 0 or fps <= 0:
        return None
    if not (np.isfinite(frame_count) and np.isfinite(fps)):
        return None
    return float(frame_count) / float(fps)


class VideoPlayer:
    def __init__(self, paths, speed: float = 1.0, shuffle: bool = False,
                 rng: np.random.Generator | None = None):
        self.paths = list(paths)
        self.speed = speed
        self.shuffle = shuffle
        self.rng = rng if rng is not None else np.random.default_rng()
        self.index = pick_clip(len(self.paths), None, self.rng) if shuffle else 0
        self.available = False
        self.error: str | None = None
        #: Where the current fragment started (s). How long the last jump took:
        #: seeking plus decoding the first frame, and the same plus opening
        #: the file when it was a different clip.
        self.position = 0.0
        self.last_seek_s: float | None = None
        self.last_jump_s: float | None = None
        self._first = None
        self._tail = MIN_TAIL_SECONDS
        self._frame: np.ndarray | None = None
        self._colour: np.ndarray | None = None     # the same frame, BGR uint8
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._switch = threading.Event()

    @property
    def current(self) -> str | None:
        return self.paths[self.index] if self.paths else None

    def start(self) -> bool:
        if not self.paths:
            self.error = "no video files configured"
            return False
        try:
            import cv2  # noqa: F401
        except Exception as exc:
            self.error = f"opencv unavailable: {exc}"
            return False
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        deadline = time.time() + 4.0
        while time.time() < deadline and not self.available and self.error is None:
            time.sleep(0.05)
        return self.available

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.5)
        self.available = False

    def next_clip(self, delta: int = 1, tail: float | None = None) -> None:
        """Move on: the next/previous clip, or with shuffle a random fragment.

        `tail` is how many seconds a shuffled fragment should have left before
        the end of its clip (at least MIN_TAIL_SECONDS).
        """
        if not self.paths:
            return
        if self.shuffle:
            self._tail = max(MIN_TAIL_SECONDS, float(tail or 0.0))
            self.index = pick_clip(len(self.paths), self.index, self.rng)
        else:
            self.index = (self.index + delta) % len(self.paths)
        self._switch.set()

    def _jump(self, cap, fps: float) -> None:
        """Shuffle: seek the open clip to a random start (decode thread only)."""
        import cv2
        t0 = time.perf_counter()
        duration = clip_duration(cap.get(cv2.CAP_PROP_FRAME_COUNT), fps)
        start = pick_start(duration, self._tail, self.rng)
        if start > 0.0:
            cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0)
        self.position = start
        self._first = cap.read()               # the decode that makes it land
        self.last_seek_s = time.perf_counter() - t0

    def _run(self) -> None:
        import cv2
        cap, open_path = None, None
        while self._running:
            path = self.current
            if path is None:
                break
            # Without shuffle every switch reopens and starts at frame 0, as it
            # always did. With shuffle, a jump within the same (only) clip
            # reuses the open file.
            if cap is None or not self.shuffle or path != open_path:
                if cap is not None:
                    cap.release()
                t_open = time.perf_counter()
                cap, open_path = cv2.VideoCapture(path), path
                if not cap.isOpened():
                    cap, open_path = None, None
                    self.error = f"cannot open {os.path.basename(path)}"
                    if len(self.paths) <= 1:
                        return
                    self.paths.pop(self.index)
                    self.index %= max(1, len(self.paths))
                    if self.shuffle:
                        self.index = pick_clip(len(self.paths), None, self.rng)
                    continue
            else:
                t_open = time.perf_counter()
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            fps = float(np.clip(fps, 5.0, 60.0))
            self._switch.clear()
            self.error = None
            self._first = None
            if self.shuffle:
                self._jump(cap, fps)
                self.last_jump_s = time.perf_counter() - t_open
            failed = False
            while self._running and not self._switch.is_set():
                if self._first is not None:
                    (ok, frame), self._first = self._first, None
                else:
                    ok, frame = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)   # loop
                    ok, frame = cap.read()
                    if not ok:
                        failed = True
                        break
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                with self._lock:
                    self._frame, self._colour = gray, frame
                self.available = True
                time.sleep(1.0 / (fps * max(0.15, self.speed)))
            if failed:                         # undecodable: reopen, gently
                cap.release()
                cap, open_path = None, None
                time.sleep(0.2)
        if cap is not None:
            cap.release()
        self.available = False

    def raw(self) -> np.ndarray | None:
        with self._lock:
            return self._frame

    def raw_colour(self) -> np.ndarray | None:
        """The frame raw() was made from, in colour (BGR, uint8)."""
        with self._lock:
            return self._colour

    def grid(self, rows: int, cols: int, cell_aspect: float) -> np.ndarray | None:
        return frame_to_grid(self.raw(), rows, cols, cell_aspect, mirror=False)

    def edges_grid(self, rows: int, cols: int, cell_aspect: float) -> np.ndarray | None:
        frame = self.raw()
        return None if frame is None else frame_to_edges(frame, rows, cols, cell_aspect, False)
