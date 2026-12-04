"""Record what the analyser hears, and analyse it again offline.

  --dyn-wav set.wav      while running (visuals or --probe), also write the
                         captured audio to a WAV at the endpoint's native rate
                         (the untouched stream, as the recorder takes it).
  --dyn-replay set.wav   no window, no audio device: run the WAV through the
                         same resampler and Analyzer as live, as fast as the
                         CPU allows, and write --dyn-log (default set.csv).

Together they let the dynamics be tuned against real sets without anyone
playing them again: record once with --dyn-wav --dyn-log, then change the
code and replay until the curves look right.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import wave

import numpy as np

from .audio import CHANNELS, SAMPLE_RATE, AudioSource, LinearResampler


class WavTap:
    """A native-rate tap on a WASAPI source, written to a 16-bit WAV on its
    own thread (the tap runs on the capture thread and must return fast)."""

    def __init__(self, path: str, source):
        self.path = path
        self.source = source if hasattr(source, "add_tap") else None
        self.error: str | None = None
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._wav: wave.Wave_write | None = None
        self._rate = 0
        self.frames = 0
        self._writer = threading.Thread(target=self._write_loop, daemon=True)
        self._rng = np.random.default_rng()

    def start(self) -> bool:
        if self.source is None:
            self.error = "--dyn-wav needs the WASAPI capture (Windows); nothing recorded"
            return False
        self._writer.start()
        self.source.add_tap(self._on_audio)
        return True

    def _on_audio(self, frames: np.ndarray, rate: int) -> None:
        self._q.put((frames, rate))

    def _write_loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                break
            frames, rate = item
            try:
                if self._wav is None:
                    self._rate = rate
                    self._wav = wave.open(self.path, "wb")
                    self._wav.setnchannels(CHANNELS)
                    self._wav.setsampwidth(2)
                    self._wav.setframerate(rate)
                if rate != self._rate:          # device came back at another rate
                    frames = np.zeros((int(round(len(frames) * self._rate / rate)),
                                       CHANNELS), np.float32)
                noise = (self._rng.random(frames.shape, np.float32)
                         - self._rng.random(frames.shape, np.float32))
                pcm = np.clip(frames * 32767.0 + noise, -32768, 32767)
                self._wav.writeframes(np.round(pcm).astype("<i2").tobytes())
                self.frames += len(frames)
            except Exception as exc:              # a full disk must not stop the show
                self.error = str(exc)

    def stop(self) -> None:
        if self.source is not None:
            self.source.remove_tap(self._on_audio)
        if self._writer.is_alive():
            self._q.put(None)
            self._writer.join(timeout=10.0)
        if self._wav is not None:
            self._wav.close()
            self._wav = None


def read_wav(path: str) -> tuple[np.ndarray, int]:
    """(frames, rate): float32 (n, 2) in -1..1 from a 16/24/32-bit PCM WAV."""
    with wave.open(path, "rb") as w:
        nch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float32) / float(1 << 23)
    elif width == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / float(1 << 31)
    else:
        raise ValueError(f"{path}: {8 * width}-bit WAV not supported")
    x = x.reshape(-1, nch)
    if nch == 1:
        x = np.repeat(x, 2, axis=1)
    return np.ascontiguousarray(x[:, :2]), rate


class _Clock:
    """The analyser's clock during a replay: it follows the audio."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def replay(wav_path: str, csv_path: str, sensitivity: float = 1.0,
           bpm_range=None, kick_decay: float | None = None, progress: bool = True):
    """Run a WAV through the live pipeline (resampler + Analyzer) offline.
    Returns the last Features."""
    from . import analysis
    from .dynamics import KICK_DECAY_BEATS

    frames, rate = read_wav(wav_path)
    source = AudioSource(seconds=8.0)
    clock = _Clock()
    an = analysis.Analyzer(source, sensitivity=sensitivity,
                           bpm_range=bpm_range or (analysis.FOLD_LO, analysis.FOLD_HI),
                           kick_decay=KICK_DECAY_BEATS if kick_decay is None else kick_decay,
                           dyn_log=csv_path, clock=clock)
    rs = LinearResampler(rate, SAMPLE_RATE, CHANNELS)
    ring = source.ring
    chunk = max(1, rate // 20)                    # ~50 ms, like WASAPI's buffers
    end = analysis.WINDOW
    total = len(frames)
    last_pct = -1
    try:
        for pos in range(0, total, chunk):
            ring.write(rs.process(frames[pos:pos + chunk]))
            while end <= ring.total:
                block = ring.read_ending_at(end, analysis.WINDOW)
                clock.now += analysis.HOP / SAMPLE_RATE
                if block is not None:
                    an._process(block)
                end += analysis.HOP
            pct = 100 * (pos + chunk) // total
            if progress and pct // 10 != last_pct // 10:
                last_pct = pct
                print(f"\r[replay] {min(pct, 100):3d}%", end="", flush=True)
    finally:
        an.stop()
        if progress:
            print()
    return an.get()


def run_replay(args) -> int:
    wav = args.dyn_replay
    if not os.path.isfile(wav):
        print(f"[replay] no such file: {wav}", file=sys.stderr)
        return 2
    csv_path = args.dyn_log or os.path.splitext(wav)[0] + ".csv"
    f = replay(wav, csv_path, sensitivity=args.sensitivity, bpm_range=args.bpm_range,
               kick_decay=args.kick_decay)
    print(f"[replay] wrote {csv_path}  (last tempo {f.bpm:.1f} BPM, {f.kick_count} kicks)")
    print(f"[replay] plot it:  python tools/plot_dynamics.py {csv_path}")
    return 0
