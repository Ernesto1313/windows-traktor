"""reel -- the clips themselves, in colour, full screen on the projector.

No audio and nothing follows the music: random segments of every clip in the
folder (see bag.py), joined by animated transitions (transitions.py). Shares
aux's Windows window handling (winsys.py): DPI awareness, below-normal
priority, a borderless window laid over display N that does not minimise
when the DJ clicks into Traktor, no cursor.

Keys, with the reel's window focused: n next clip, space pause,
f full screen / window, q or Esc quit.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

from .. import winsys
from ..config import USER_CONFIG_DIR
from .bag import Bag, Segment
from .decoder import SegmentDecoder
from .transitions import Transitions

DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Videos", "aux")
STATE_PATH = os.path.join(USER_CONFIG_DIR, "reel-state.json")
#: Seconds before a segment's end at which the next one starts decoding.
PRELOAD = 2.0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reel", description=__doc__.split("\n\n")[0])
    a = p.add_argument
    a("folder", nargs="?", default=None,
      help=f"folder of clips (default: {DEFAULT_FOLDER})")
    a("--folder", dest="folder_opt", default=None, metavar="FOLDER",
      help="the same, as an option")
    a("--clip", type=float, default=6.0, help="segment length in seconds (default 6)")
    a("--transition", type=float, default=0.8,
      help="transition length in seconds (default 0.8)")
    a("--display", type=int, default=None,
      help="display to fill (see --list-displays); default: the second one "
           "(the projector) when there is one, else the main one")
    a("--windowed", action="store_true", help="start in a window, not full screen")
    a("--fps", type=int, default=50, help="frame rate cap (default 50, the clips' own)")
    a("--height", type=int, default=360,
      help="working height in pixels: clips and transitions are drawn at this "
           "size, then scaled to the screen (default 360, the clips' own)")
    a("--state", default=STATE_PATH, help=f"bag state file (default {STATE_PATH})")
    a("--list-displays", action="store_true", help="list displays and exit")
    return p


def clips_folder(parser: argparse.ArgumentParser, args) -> str:
    """FOLDER or --folder (not two different ones), else DEFAULT_FOLDER."""
    if args.folder and args.folder_opt and args.folder != args.folder_opt:
        parser.error("give the clips folder once: as FOLDER or as --folder")
    return args.folder_opt or args.folder or DEFAULT_FOLDER


def fmt_time(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


class Playing:
    """A segment on its way to or on the screen."""

    def __init__(self, seg: Segment, folder: str, size: tuple[int, int]):
        self.seg = seg
        self.dec = SegmentDecoder(os.path.join(folder, seg.video), seg.start, seg.length, size)

    @property
    def t(self) -> float:
        return self.dec.t

    def advance(self, dt: float) -> None:
        self.dec.t += dt

    def stop(self) -> None:
        self.dec.stop()


class Reel:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.running = True
        self.paused = False
        self.fullscreen = not args.windowed
        self.rng = np.random.default_rng()
        self.bag = Bag(args.folder, args.clip, args.state, self.rng)
        self.cur: Playing | None = None
        self.nxt: Playing | None = None
        self.trans_t: float | None = None       # seconds into a transition
        self.trans_dur = args.transition
        self.trans_name: str | None = None
        self.skip = False
        self._windowed_pos = None
        self._borderless_on = None

    # -- window (as aux does it, see App._set_borderless) ---------------------
    def init_window(self) -> None:
        import pygame
        self.pygame = pygame
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
        pygame.init()
        pygame.display.set_caption("reel")
        self._set_mode()

    def _hwnd(self) -> int:
        return int(self.pygame.display.get_wm_info()["window"])

    def _set_mode(self) -> None:
        pygame = self.pygame
        if self.fullscreen and self._set_borderless():
            self._sized()
            return
        self.fullscreen = False
        self.screen = pygame.display.set_mode((1280, 720), pygame.RESIZABLE)
        if self._borderless_on is not None:
            d = self._borderless_on
            winsys.move_window(self._hwnd(), d["x"] + (d["w"] - 1280) // 2,
                               d["y"] + (d["h"] - 720) // 2)
        self._borderless_on = None
        pygame.mouse.set_visible(True)
        self._sized()

    def _set_borderless(self) -> bool:
        pygame = self.pygame
        screens = winsys.displays()
        if self.args.display is None:
            self.args.display = 1 if len(screens) > 1 else 0
        n = self.args.display
        if not 0 <= n < len(screens) or screens[n]["x"] is None:
            print(f"[reel] display {n} not found ({len(screens)} connected); "
                  f"staying windowed. See --list-displays.", file=sys.stderr)
            return False
        d = screens[n]
        if pygame.display.get_surface() is None:
            os.environ["SDL_VIDEO_WINDOW_POS"] = f"{d['x']},{d['y']}"
        self.screen = pygame.display.set_mode((d["w"], d["h"]), pygame.NOFRAME)
        winsys.move_window(self._hwnd(), d["x"], d["y"])
        self._borderless_on = d
        pygame.mouse.set_visible(False)
        return True

    def _sized(self) -> None:
        """Working canvas with the screen's aspect; the picture fills it."""
        sw, sh = self.screen.get_size()
        h = max(90, int(self.args.height))
        w = max(160, int(round(h * sw / max(sh, 1))) // 2 * 2)
        self.size = (w, h)
        self.fx = Transitions(w, h, self.rng)
        # Where the canvas lands on the screen, aspect kept (bars if needed).
        s = min(sw / w, sh / h)
        self.dst = (int(round(w * s)), int(round(h * s)))
        self.dst_pos = ((sw - self.dst[0]) // 2, (sh - self.dst[1]) // 2)
        # Segments already decoding keep their size until they end.

    # -- the reel -------------------------------------------------------------
    def _prepare_next(self) -> None:
        if self.nxt is None:
            seg = self.bag.peek()
            if seg is not None:
                self.nxt = Playing(seg, self.bag.folder, self.size)

    def _announce(self, seg: Segment, trans: str | None) -> None:
        print(f"[reel] {self.bag.shown:>4}/{self.bag.total}  round {self.bag.round}  "
              f"{seg.video}  segment {seg.index + 1}/{seg.count} "
              f"({fmt_time(seg.start)}-{fmt_time(seg.end)})"
              + (f"  {trans}" if trans else ""), flush=True)

    def _start_first(self) -> bool:
        self._prepare_next()
        if self.nxt is None:
            return False
        self.nxt.dec.ready.wait(5.0)
        self.cur, self.nxt = self.nxt, None
        self.bag.take(self.cur.seg)
        self._announce(self.cur.seg, None)
        return True

    def _start_transition(self) -> None:
        self.trans_name = self.fx.pick(self.trans_name)
        self.fx.begin(self.trans_name)
        self.trans_dur = max(0.05, min(self.args.transition, 0.5 * self.nxt.seg.length,
                                       0.5 * self.cur.seg.length))
        self.trans_t = 0.0
        self.bag.take(self.nxt.seg)
        self._announce(self.nxt.seg, self.trans_name)

    def step(self, dt: float) -> np.ndarray:
        """Advance the clocks by dt and return the frame to show."""
        cur = self.cur
        if not self.paused:
            cur.advance(dt)
            if self.trans_t is not None:
                self.nxt.advance(dt)
                self.trans_t += dt
        if self.trans_t is None:
            left = cur.seg.length - cur.t
            if left <= PRELOAD + self.args.transition or self.skip:
                self._prepare_next()
            due = self.skip or left <= min(self.args.transition, 0.5 * cur.seg.length)
            if due and self.nxt is not None and self.nxt.dec.ready.is_set():
                if self.nxt.dec.error:            # a clip that will not play
                    print(f"[reel] skipped {self.nxt.seg.video}: {self.nxt.dec.error}",
                          file=sys.stderr)
                    self.bag.take(self.nxt.seg)
                    self.nxt = None
                else:
                    self.skip = False
                    self._start_transition()
            return cur.dec.frame
        k = self.trans_t / self.trans_dur
        if k >= 1.0:
            cur.stop()
            self.cur, self.nxt, self.trans_t = self.nxt, None, None
            return self.cur.dec.frame
        a, b = cur.dec.frame, self.nxt.dec.frame
        if a.shape != b.shape:                   # the window was resized mid-way
            return b
        return self.fx.render(a, b, k)

    def show(self, frame: np.ndarray) -> None:
        import cv2
        pygame = self.pygame
        img = cv2.resize(frame, self.dst, interpolation=cv2.INTER_LINEAR)
        surf = pygame.image.frombuffer(img, self.dst, "BGR")    # no copy
        if self.dst_pos != (0, 0):
            self.screen.fill((0, 0, 0))
        self.screen.blit(surf, self.dst_pos)
        pygame.display.flip()

    def handle_key(self, key) -> None:
        K = self.pygame
        if key in (K.K_ESCAPE, K.K_q):
            self.running = False
        elif key == K.K_n:
            self.skip = True
        elif key == K.K_SPACE:
            self.paused = not self.paused
            print(f"[reel] {'paused' if self.paused else 'playing'}", flush=True)
        elif key == K.K_f:
            self.fullscreen = not self.fullscreen
            self._set_mode()

    def run(self) -> int:
        pygame = self.pygame
        if not self._start_first():
            print(f"[reel] no playable clips in {self.bag.folder}", file=sys.stderr)
            return 1
        clock = pygame.time.Clock()
        last = time.monotonic()
        while self.running:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    self.running = False
                elif ev.type == pygame.KEYDOWN:
                    self.handle_key(ev.key)
                elif ev.type == pygame.VIDEORESIZE and not self.fullscreen:
                    self._sized()
            now = time.monotonic()
            dt = min(0.1, now - last)
            last = now
            self.show(self.step(dt))
            clock.tick(self.args.fps)
        for p in (self.cur, self.nxt):
            if p is not None:
                p.stop()
        pygame.quit()
        return 0


def main(argv: list[str] | None = None) -> int:
    winsys.enable_dpi_awareness()
    parser = build_parser()
    args = parser.parse_args(argv)
    args.folder = clips_folder(parser, args)
    if args.list_displays:
        import pygame
        pygame.display.init()
        for d in winsys.displays():
            print(f"  {d['index']}: {d['name']}  {d['w']}x{d['h']} at {d['x']},{d['y']}")
        return 0
    if args.clip <= 0 or args.transition < 0:
        print("[reel] --clip must be > 0 and --transition >= 0", file=sys.stderr)
        return 2
    if winsys.lower_priority():
        print("[reel] running at below-normal priority, so the DJ software always wins")
    reel = Reel(args)
    bag = reel.bag
    print(f"[reel] {len(bag.files)} clips, {bag.total} segments of {args.clip:g} s in "
          f"{bag.folder}")
    for note in bag.notes:
        print(f"[reel] {note}")
    print(f"[reel] round {bag.round}: {bag.shown}/{bag.total} shown  (state: {args.state})")
    print("[reel] keys: n next clip, space pause, f full screen, q / Esc quit")
    reel.init_window()
    return reel.run()
