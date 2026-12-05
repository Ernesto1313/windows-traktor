"""One segment of one clip, decoded on its own thread.

The render loop owns the clock: it moves `t` (seconds into the segment) on
while the reel plays and holds it while paused, and the thread decodes just
far enough to keep up -- frames it would show too late are skipped with
grab(). Opening the file and seeking happen on the thread too, before the
segment is due, so the cut never waits for them. Frames come out already
fitted (letterboxed) into the reel's working canvas.
"""

from __future__ import annotations

import threading
import time

import numpy as np


def fit(frame: np.ndarray, w: int, h: int) -> np.ndarray:
    """Scale a frame to fit inside w x h keeping its aspect; black bars."""
    import cv2
    fh, fw = frame.shape[:2]
    if (fw, fh) == (w, h):
        return frame
    s = min(w / fw, h / fh)
    nw, nh = max(1, int(round(fw * s))), max(1, int(round(fh * s)))
    small = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    if (nw, nh) == (w, h):
        return small
    out = np.zeros((h, w, 3), np.uint8)
    y, x = (h - nh) // 2, (w - nw) // 2
    out[y:y + nh, x:x + nw] = small
    return out


class SegmentDecoder:
    def __init__(self, path: str, start: float, length: float, size: tuple[int, int]):
        self.path = path
        self.start = start
        self.length = length
        self.size = size
        self.t = 0.0                       # set by the render loop
        self.error: str | None = None
        self.ready = threading.Event()     # first frame decoded (or failed)
        self._frame: np.ndarray | None = None
        self._lock = threading.Lock()
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    @property
    def frame(self) -> np.ndarray:
        with self._lock:
            if self._frame is not None:
                return self._frame
        w, h = self.size
        return np.zeros((h, w, 3), np.uint8)

    def stop(self) -> None:
        self._running = False

    def _store(self, fr: np.ndarray) -> None:
        fitted = fit(fr, *self.size)
        with self._lock:
            self._frame = fitted

    def _run(self) -> None:
        import cv2
        cap = cv2.VideoCapture(self.path)
        try:
            if not cap.isOpened():
                self.error = "cannot open"
                return
            fps = cap.get(cv2.CAP_PROP_FPS)
            fps = fps if fps and 1.0 < fps < 240.0 else 25.0
            step = 1.0 / fps
            if self.start > 0:
                cap.set(cv2.CAP_PROP_POS_MSEC, self.start * 1000.0)
            ok, fr = cap.read()
            if not ok:
                self.error = "no frames"
                return
            self._store(fr)
            self.ready.set()
            shown = 0.0                    # segment time of the stored frame
            while self._running:
                target = self.t
                if shown + step > target:
                    time.sleep(0.004)
                    continue
                # Behind by more than a frame: decode without converting.
                while shown + 2 * step <= target and self._running:
                    if not cap.grab():
                        break
                    shown += step
                ok, fr = cap.read()
                if not ok:                 # end of the clip: hold the last frame
                    while self._running:
                        time.sleep(0.02)
                    break
                shown += step
                self._store(fr)
        finally:
            cap.release()
            self.ready.set()
