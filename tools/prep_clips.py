"""Make small, fast-seeking copies of a folder of videos for the video scene.

    python tools/prep_clips.py SOURCE_DIR DEST_DIR [--width 640] [--gop 25]

The video scene shows a few dozen columns of ASCII, so full-resolution
footage only costs decoding time; and with content.video_shuffle it seeks to
random positions, which is slow in long-GOP camera files (a seek has to decode
from the previous keyframe). Each file becomes DEST_DIR/<same path>.mp4:

- about --width pixels wide (never upscaled), the pixel aspect applied, so
  anamorphic camcorder footage (720x576 at 16:9) comes out square-pixelled;
- deinterlaced where the source is interlaced (bwdif, interlaced frames only);
- H.264, -preset veryfast, a keyframe every --gop frames, no audio.

Files already converted are skipped, so the script can be re-run after adding
footage, or after an interruption: a copy is written under a temporary name
and only renamed once ffmpeg has finished it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

#: Anything ffmpeg reads that is plausibly footage, including camcorder
#: formats the scene itself does not list (.MOD/.TOD, AVCHD .MTS, DVD .VOB).
SOURCE_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg",
               ".mod", ".tod", ".mts", ".m2ts", ".ts", ".vob", ".wmv", ".flv",
               ".3gp", ".dv")
PART_SUFFIX = ".part.mp4"


def find_sources(src: str) -> list[str]:
    """Source videos under src, as paths relative to it, sorted."""
    out = []
    for root, dirs, files in os.walk(src):
        dirs.sort()
        for f in sorted(files):
            if f.lower().endswith(SOURCE_EXTS):
                out.append(os.path.relpath(os.path.join(root, f), src))
    return out


def plan(sources: list[str]) -> list[tuple[str, str]]:
    """(source, destination) relative paths. Two sources that would map to the
    same .mp4 (clip.mov and clip.avi) keep their extension in the name."""
    def stem(rel):
        return os.path.splitext(rel)[0]

    counts: dict[str, int] = {}
    for rel in sources:
        key = stem(rel).lower()
        counts[key] = counts.get(key, 0) + 1
    pairs = []
    for rel in sources:
        base, ext = os.path.splitext(rel)
        if counts[base.lower()] > 1:
            base = f"{base}_{ext.lstrip('.').lower()}"
        pairs.append((rel, base + ".mp4"))
    return pairs


def ffmpeg_args(ffmpeg: str, src: str, dst: str, width: int, gop: int, crf: int) -> list[str]:
    w = f"trunc(min({width}\\,iw*sar)/2)*2"
    vf = (f"bwdif=deint=interlaced,"
          f"scale=w='{w}':h='trunc(ow/(iw*sar/ih)/2)*2',setsar=1")
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-stats", "-y",
            "-i", src, "-map", "0:v:0", "-an", "-sn", "-dn",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
            "-g", str(gop), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", dst]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("source", help="folder with the original videos")
    ap.add_argument("dest", help="folder for the small copies (created if needed)")
    ap.add_argument("--width", type=int, default=640, help="target width (default 640)")
    ap.add_argument("--gop", type=int, default=25,
                    help="frames between keyframes; shorter = faster seeks (default 25)")
    ap.add_argument("--crf", type=int, default=23, help="x264 quality (default 23)")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be done")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):     # accented names on a cp1252 console
        sys.stdout.reconfigure(errors="replace")

    src, dest = os.path.abspath(args.source), os.path.abspath(args.dest)
    if not os.path.isdir(src):
        print(f"not a folder: {src}", file=sys.stderr)
        return 2
    if os.path.normcase(dest) == os.path.normcase(src):
        print("the destination must be a different folder", file=sys.stderr)
        return 2
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None and not args.dry_run:
        hint = "winget install ffmpeg" if sys.platform == "win32" else "your package manager"
        print(f"ffmpeg not found on PATH (install it with {hint})", file=sys.stderr)
        return 2

    pairs = plan(find_sources(src))
    todo = [(s, d) for s, d in pairs if not os.path.isfile(os.path.join(dest, d))]
    print(f"{len(pairs)} videos in {src}; {len(pairs) - len(todo)} already converted, "
          f"{len(todo)} to do -> {dest}")
    failed = []
    for n, (rel_src, rel_dst) in enumerate(todo, 1):
        out = os.path.join(dest, rel_dst)
        print(f"[{n}/{len(todo)}] {rel_src} -> {rel_dst}", flush=True)
        if args.dry_run:
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        part = out[: -len(".mp4")] + PART_SUFFIX
        cmd = ffmpeg_args(ffmpeg, os.path.join(src, rel_src), part,
                          args.width, args.gop, args.crf)
        try:
            ok = subprocess.run(cmd).returncode == 0
        except KeyboardInterrupt:
            if os.path.exists(part):
                os.remove(part)
            print("\ninterrupted; run again to continue where it stopped")
            return 130
        if ok and os.path.isfile(part) and os.path.getsize(part) > 0:
            os.replace(part, out)
        else:
            failed.append(rel_src)
            if os.path.exists(part):
                os.remove(part)
            print(f"  FAILED: {rel_src}", file=sys.stderr)
    if failed:
        print(f"{len(failed)} failed: " + ", ".join(failed), file=sys.stderr)
        return 1
    if not args.dry_run:
        # A TOML literal string: backslashes in a Windows path stay as they are.
        print(f"done. Point the video scene at it:  videos = ['{dest}']")
    return 0


if __name__ == "__main__":
    sys.exit(main())
