"""Plot a --dyn-log CSV as a PNG: the dynamics of a set over time.

    python tools/plot_dynamics.py dyn.csv                 # -> dyn.png, whole file
    python tools/plot_dynamics.py dyn.csv --start 60 --end 75 -o kicks.png

Lanes, top to bottom: section (coloured) with tension; level, with the
analyser's 15 s-normalised bass in grey for comparison; kick (filled) with its
peak line and a tick on every beat of the beat clock; drive; beat_pulse.

What to look for: in a break `level` sits low (~0.2) while the grey bass has
crept back up; in a drop each kick is a spike that has fallen to ~10 % before
the next beat tick.

Uses numpy and OpenCV only (both already in requirements.txt).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

import numpy as np

SECTION_BGR = {"intro": (90, 90, 90), "break": (200, 120, 40), "build": (40, 170, 230),
               "drop": (60, 60, 230), "groove": (80, 170, 80)}
BG, GRID, TEXT = (18, 18, 18), (52, 52, 52), (210, 210, 210)
LEFT, RIGHT, TOP = 90, 20, 10
LANE_H, GAP = 130, 14


def load(path: str) -> dict[str, np.ndarray]:
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"{path}: no rows")
    out = {}
    for key in rows[0]:
        if key == "section":
            out[key] = np.array([r[key] for r in rows])
        else:
            out[key] = np.array([float(r[key] or 0) for r in rows], np.float64)
    return out


def plot(d: dict[str, np.ndarray], start: float | None, end: float | None,
         pps: float | None) -> np.ndarray:
    import cv2

    t = d["t"]
    t0 = t[0] if start is None else start
    t1 = t[-1] if end is None else end
    m = (t >= t0) & (t <= t1)
    if m.sum() < 2:
        raise ValueError("nothing in that time range")
    d = {k: v[m] for k, v in d.items()}
    t = d["t"]
    span = max(t1 - t0, 1e-3)
    if pps is None:
        pps = min(60.0, max(8.0, 16000.0 / span))
    w_plot = int(min(30000, max(400, span * pps)))
    lanes = [("section / tension", None), ("level  (grey: bass, 15 s norm.)", None),
             ("kick / kick_hold", None), ("drive  (red: drop_glow)", None),
             ("beat_pulse", None)]
    h = TOP + len(lanes) * (LANE_H + GAP) + 30
    w = LEFT + w_plot + RIGHT
    img = np.full((h, w, 3), BG, np.uint8)
    x = (LEFT + (t - t0) / span * (w_plot - 1)).astype(np.int32)

    def lane_y(i):
        return TOP + i * (LANE_H + GAP)

    def ys(i, v):
        y0 = lane_y(i)
        return (y0 + LANE_H - 1 - np.clip(v, 0, 1) * (LANE_H - 1)).astype(np.int32)

    def line(i, v, col, th=1):
        pts = np.stack([x, ys(i, v)], axis=1).reshape(-1, 1, 2)
        cv2.polylines(img, [pts], False, col, th, cv2.LINE_AA)

    # frame, grid and time axis
    step = next(s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300)
                if s * pps >= 70)
    for i, (label, _) in enumerate(lanes):
        y0 = lane_y(i)
        cv2.rectangle(img, (LEFT, y0), (LEFT + w_plot - 1, y0 + LANE_H - 1), GRID, 1)
        for frac in (0.1, 0.2, 0.5, 1.0):
            yy = int(y0 + LANE_H - 1 - frac * (LANE_H - 1))
            cv2.line(img, (LEFT, yy), (LEFT + w_plot - 1, yy), (34, 34, 34), 1)
            cv2.putText(img, f"{frac:g}", (LEFT - 30, yy + 4), cv2.FONT_HERSHEY_PLAIN,
                        0.8, (120, 120, 120), 1)
        cv2.putText(img, label, (LEFT + 6, y0 + 14), cv2.FONT_HERSHEY_PLAIN, 1.0, TEXT, 1)
    k = np.ceil(t0 / step) * step
    while k <= t1:
        xx = int(LEFT + (k - t0) / span * (w_plot - 1))
        cv2.line(img, (xx, TOP), (xx, h - 30), (40, 40, 40), 1)
        mm, ss = divmod(k, 60)
        cv2.putText(img, f"{int(mm)}:{ss:04.1f}" if step < 1 else f"{int(mm)}:{int(ss):02d}",
                    (xx - 18, h - 12), cv2.FONT_HERSHEY_PLAIN, 0.9, TEXT, 1)
        k += step

    # lane 0: sections as coloured blocks, tension on top
    sec = d["section"]
    y0 = lane_y(0)
    i = 0
    while i < len(sec):
        j = i
        while j + 1 < len(sec) and sec[j + 1] == sec[i]:
            j += 1
        col = SECTION_BGR.get(sec[i], (90, 90, 90))
        cv2.rectangle(img, (int(x[i]), y0 + 1), (int(x[j]), y0 + LANE_H - 2),
                      tuple(c // 3 for c in col), -1)
        if x[j] - x[i] > 40:
            cv2.putText(img, sec[i], (int(x[i]) + 4, y0 + LANE_H - 8),
                        cv2.FONT_HERSHEY_PLAIN, 1.0, col, 1)
        i = j + 1
    line(0, d["tension"], (230, 230, 230), 2)

    # lane 1: level vs. the 15 s-normalised bass
    line(1, d["bass"], (90, 90, 90), 1)
    line(1, d["level"], (80, 220, 255), 2)

    # lane 2: kick filled, peak line, beat ticks
    y_k = ys(2, d["kick"])
    base = lane_y(2) + LANE_H - 1
    poly = np.concatenate([np.stack([x, y_k], 1), [[x[-1], base], [x[0], base]]])
    cv2.fillPoly(img, [poly.astype(np.int32).reshape(-1, 1, 2)], (40, 110, 255), cv2.LINE_AA)
    line(2, d["kick_hold"], (255, 255, 255), 1)
    beats = np.nonzero(np.diff(d["beat_count"]) > 0)[0] + 1
    for b in beats:
        cv2.line(img, (int(x[b]), base - 10), (int(x[b]), base), (0, 255, 255), 1)

    # lanes 3, 4
    if "drop_glow" in d:
        line(3, d["drop_glow"], (60, 60, 230), 1)
    line(3, d["drive"], (90, 255, 140), 2)
    line(4, d["beat_pulse"], (200, 160, 255), 1)
    return img


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("csv")
    ap.add_argument("-o", "--out", default=None, help="PNG path (default: next to the CSV)")
    ap.add_argument("--start", type=float, default=None, help="from this second")
    ap.add_argument("--end", type=float, default=None, help="to this second")
    ap.add_argument("--pps", type=float, default=None,
                    help="pixels per second (default: fit ~16000 px, 8..60)")
    a = ap.parse_args(argv)
    import cv2

    try:
        img = plot(load(a.csv), a.start, a.end, a.pps)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    out = a.out or os.path.splitext(a.csv)[0] + ".png"
    if not cv2.imwrite(out, img):
        print(f"could not write {out}", file=sys.stderr)
        return 1
    print(f"wrote {out}  ({img.shape[1]}x{img.shape[0]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
