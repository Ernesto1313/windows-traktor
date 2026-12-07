# Handover: the Windows / Traktor work on aux

Hi Floyd. This is everything done on the fork `Ernesto1313/windows-traktor`,
in one place, so you can take what you want into `Shu-AFK/aux` and leave the
rest. It was all built and tested on Windows next to Traktor Pro 4 and a
Kontrol S3. **None of the work after PR #1 has been run on Linux.** The last
section says what to check first.

`windows-full` (this branch) has everything: it is `pulse` plus a small
cleanup commit and this file.

## 1. Branch map

The branches are stacked; each one starts from the one before it.

```
upstream/main (d68559d, PR #1 merged)
  └─ windows-core      53dc66d   = PR #1, merged
      └─ windows-extras  e566100   = PR #2, prepared, not opened
          └─ video-fragments 895c3d2
              └─ pulse         08b1979
                  └─ windows-full  (pulse + cleanup + HANDOVER.md)
```

| branch | contents | status |
|---|---|---|
| `windows-core` | WASAPI loopback capture (PyAudioWPatch) with `--device` / `--channels`, 44.1 → 48 kHz resampling, auto-reconnect, `--bpm-range`, DPI awareness, borderless "fullscreen" per display, `--list-displays`, below-normal priority, Windows fonts and camera backends, native-rate recording with a mux on stop, `%APPDATA%\auxvj` for personal presets, `run-aux.bat` / `setup.bat` | **PR #1, merged** into `Shu-AFK/aux:main` |
| `windows-extras` | 4 commits: `--global-keys` (Windows hotkeys), PyInstaller exe (`build_exe.bat`, `auxvj.spec`), `presets/projector720.toml`, `display.bold` in presets | **PR #2, written but not opened.** Already sits on top of what was merged, so `upstream/main..windows-extras` is just those 4 commits |
| `video-fragments` | video scene: random fragments of long clips (`video_shuffle`), `tools/prep_clips.py`, banded palettes, the still "clear" video modes 0–8, live mode keys `l` / `L` / `j` | pushed, no PR |
| `pulse` | dynamics engine (`dynamics.py`), flash guard, video mode 9, dynamics recording and replay, the pulse scene pack, `scenes.pattern`, palettes by kind of scene, bass shake, Christmas palettes, the `reel` program | pushed, no PR |
| `windows-full` | `pulse` plus: removes `docs/PLAN-pulse.md` (Spanish working notes), makes `reel.bat` look for `reel.exe` next to itself, ignores dynamics-tuning output in `.gitignore`, and adds this file | pushed, no PR |

The local `main` on the fork is an old mirror of upstream (8650bac); ignore it.

If you only want part of this, the branches are the natural cut points:
`windows-extras` for the Windows conveniences, `video-fragments` for the
video work, and `pulse` / `windows-full` for everything.

## 2. New features, options and preset keys

Only what is new since the fork. The README on this branch documents all of
it in more detail.

### Audio (windows-core)

| CLI | preset key | what |
|---|---|---|
| `--audio wasapi` (default on Windows via `auto`) | | WASAPI loopback of an output, never a microphone |
| `--device "<part of name>"` | `audio.device` | which output to record (e.g. `"Kontrol S3"`); empty = the Windows default output. Ignored by the PulseAudio backend |
| `--channels A,B` | | which channels of a multichannel endpoint to analyse (default 1,2 = master, not the headphone cue) |
| `--bpm-range LO-HI` | `audio.bpm_range` | the octave tempo is folded into, default `88-176`. **Cross-platform** |
| `--kick-decay BEATS` | `audio.kick_decay` | how fast the dynamics' kick envelope falls (default 0.8 beats). **Cross-platform** |

### Window and display

| CLI | preset key | what |
|---|---|---|
| `--list-displays` | | index, size, refresh, position and name, numbered like `--display`. **Cross-platform** |
| `--display N --fullscreen` | | on Windows, a borderless window over display N; on Linux, unchanged |
| `--fps` | | default 30 on Windows, 60 elsewhere |
| `--bold` | `display.bold` | bold glyphs (windows-extras) |
| `--global-keys` | | Windows only: `Ctrl+Alt+N/P/A/O/B/V/H/C/L/J` (and `Ctrl+Alt+Shift+L`) work while Traktor has the focus |
| `--no-flash-guard` | `display.flash_guard` | turn the 3 Hz flash guard off (it is on by default) |

### Video scene (video-fragments, pulse)

| key | preset key | what |
|---|---|---|
| | `content.video_shuffle` | every clip change jumps to a random fragment of a random clip |
| | `content.video_fragment_phrases` | phrases (16 beats) between clip changes, default 2 |
| `l` / `L` | `content.video_clear` | still video modes 0–9 (0 = the original look; 9 = "mono estable", the one used live). Table in the README and `CLEAR_MODES` in `scenes/video_ascii.py` |
| | `content.video_palette` | palette for mode 8 (`thermal`, `duotone`, `toxic`) |
| | `content.video_kick_burst`, `content.video_drop_burst` | mode 8's ring strength on kick and drop |
| `j` | | pin the video scene (auto-switching stays on it) |

`tools/prep_clips.py SRC DST` (or `prep-clips.bat`) makes small, fast-seeking
H.264 copies of long footage with ffmpeg. **Cross-platform.** In
`presets/default.toml` the comment next to `video_clear` still describes the
old true/false option. It now takes 0–9, and `true` still loads as 8.

### Dynamics and diagnostics (pulse)

| CLI | what |
|---|---|
| `--dyn-log FILE.csv` | one CSV row per analysis hop: section, tension, level, kick, kick_hold, drive, ... **Cross-platform** |
| `--dyn-wav FILE.wav` | also save the captured audio at the endpoint's native rate. **Windows only** (needs the WASAPI source; on Linux it prints that and records nothing) |
| `--dyn-replay FILE.wav` | no window, no device: run a WAV through the same resampler and analyser, ~9x real time, and write `--dyn-log`. **Cross-platform** |
| `tools/plot_dynamics.py FILE.csv [--start s --end s]` | PNG with one lane per value (OpenCV, already a dependency). **Cross-platform** |

### Scenes, rotation, palettes (pulse)

| preset key | what |
|---|---|
| `scenes.enabled` | add `pulse_meter`, `pulse_rings`, `pulse_tunnel`, `pulse_build`, `pulse_scope`, `pulse_stars`, `pulse_grid`. They are registered but **not** in `default.toml`'s list; `--scene pulse_rings` also works |
| `scenes.pattern` | fixed order for auto-switching, one slot per switch, looping: `"camera"`, `"video"`, `"scene"` (any other scene, never the same twice running) or a scene's name |
| `[palettes]` `camera = [...]`, `video = [...]`, `scene = [...]` | each kind of scene takes the next palette from its own list; when set, the section palettes are ignored |
| `dynamics.shake` | the bass shake, 0 (off) to ~3: each kick shakes, zooms and lights scenes and the camera, more after a drop. The still video is never touched |

New palettes: `thermal`, `duotone`, `toxic` (banded), and `navidad_rojo`,
`navidad_verde`, `dorado`, `nieve`, `navidad` (Christmas).

### reel (pulse): finished

A separate program, `python -m auxvj.reel [FOLDER]` (`reel.bat` on Windows,
`reel.exe` from the build). It plays the clips themselves, in colour and full
screen, with no audio and nothing following the music. Every clip is cut into
segments, drawn from a shuffled bag without repeats, and joined by one of 17
animated transitions.

| CLI | what |
|---|---|
| `FOLDER` or `--folder FOLDER` | clips folder (default `~/Videos/aux`) |
| `--clip S` | segment length, default 6 s |
| `--transition S` | transition length, default 0.8 s |
| `--display N` | default: the second display when there is one, else the first |
| `--windowed`, `--fps`, `--height` | window instead of full screen, frame-rate cap (50), working height (360 px) |
| `--state FILE` | bag state, default `<user config dir>/reel-state.json`, so a round survives restarts |
| `--list-displays` | as in aux |

Keys: `n` next, `space` pause, `f` full screen / window, `q` / `Esc` quit.

## 3. How it is built

**Audio.** `audio.py` gains `WasapiLoopbackSource`. It records the loopback
of a WASAPI output through PyAudioWPatch, which is imported lazily and only on
Windows. It resamples the endpoint rate to 48 kHz with a streaming linear
resampler, so the analyser, structure tracker and recorder keep their single
internal rate. It writes silence while nothing plays and re-attaches every 2 s
if the device goes away. Recording and `--dyn-wav` take a *native-rate tap*
(`add_tap`) before the resampler, never the resampled stream. The Linux path
(`parec`) is unchanged.

**dynamics.py.** This is pure computation, fed by the analyser every hop
(~94/s), with no threads and no I/O. The 15 s-normalised bands make a long
break look as strong as the drop, so dynamics measures against references
that last minutes. `kick` is relative to the last 64 *kicks*, so a break
cannot lower it. `level` is relative to ~32 s of music that had a kick.
`drop_glow` fades over 16 bars. `drive` is a per-section ceiling times
`kick`, and a groove's ceiling tires to 0.75 over 32 bars. `kick_count`
lets a scene never miss a kick between frames. It was tuned on a recorded
real set with `--dyn-wav` / `--dyn-replay` / `plot_dynamics.py`. The tests
are in `tests/test_dynamics.py`.

**Video modes.** `scenes/video_ascii.py`. Modes 1–9 are "still": glyphs come
from the frame's brightness only (CLAHE + level stretch), the clip plays at
1x, and the music only touches colour. While the video is on screen, trails,
feedback zoom, chroma and kick punch are held at zero, and transitions into or
out of it are plain fades. Every mode's parameters are in one table,
`CLEAR_MODES`. The picture work is done once per decoded frame; each render
only recolours it.

**Pulse pack.** `scenes/pulse_*.py` with shared pieces in
`pulse_common.py`. Every scene follows one rule: a break is minimal, a build
rises, a drop is the most, and each kick has faded before the next. Strong
hits light a region, never the whole screen. While a pulse scene is on, the
motion post-FX are held off.

**scenes.pattern, palettes by kind, shake.** All three are in
`rotation.py`: `Pattern`, `KindPalettes` and `BassShake`, each off unless
the preset asks for it. Pattern switches still land on the phrase clock. A
switch by hand moves the pattern to the slot that matches what is on screen.

**Flash guard.** `safety.py`, after WCAG 2.3.1. It runs on every frame after
the post-FX. If the screen's mean linear luminance rises by 10 % or more
within 1/3 s of the previous rise, the frame is dimmed to just under that
limit. A strong hit in one region moves the mean little and passes. This
covers the strobe scene, transition flashes and the pulse scenes alike.

**reel.** `auxvj/reel/`. `bag.py` holds the shuffled bag of (clip, segment)
pairs and its JSON state, which adjusts when clips are added or removed.
`decoder.py` decodes one segment per thread with OpenCV, ahead of time, and
the render loop owns the clock. `transitions.py` holds the 17 transitions in
numpy. `app.py` runs a pygame window and reuses `winsys.py` for display
bounds and window placement.

**winsys.py.** OS glue: DPI awareness, process priority, display bounds
through pygame's own SDL2 library, window moves, and `GlobalHotkeys`
(`RegisterHotKey`). Every function is a no-op off Windows, except
`displays()`, which also works on Linux.

## 4. Windows-only vs cross-platform, and what Linux would need

| feature | platform | for Linux |
|---|---|---|
| WASAPI capture, `--device`, `--channels` | Windows | not needed: `parec` + `--target` already do this. `audio.device` is ignored there |
| Resampler to 48 kHz | Windows path only | not needed while `parec` is asked for 48 kHz |
| `--dyn-wav` | Windows | would need a native-rate tap on the `parec` source (or record with `parec` directly). `--dyn-replay` of any WAV already works |
| Native-rate recorder + mux | Windows | Linux keeps its ffmpeg recorder |
| `--global-keys` | Windows | no code needed if Hyprland binds forward keys to the window, e.g. `bind = CTRL ALT, N, sendshortcut, , n, class:^(aux)$` per key (untested). A system-independent alternative would be a small control socket or FIFO in aux that a `bind = ..., exec, ...` writes to |
| Borderless fullscreen per display, DPI, priority | Windows | not needed: the compositor places the window (README's `windowrulev2` rules) |
| `--list-displays`, `--bpm-range`, `--kick-decay`, `--dyn-log`, `--dyn-replay`, `plot_dynamics.py`, `prep_clips.py` | cross-platform | should just work |
| dynamics, pulse pack, video modes, pattern, kind palettes, shake, flash guard | cross-platform (pure Python / numpy / OpenCV) | should just work; nothing platform-specific in them |
| `reel` | runs anywhere pygame and OpenCV do | its window sets no app id/class, and Wayland ignores `SDL_VIDEO_WINDOW_POS`, so `--display` will not place it on Hyprland. Set `SDL_APP_ID` / `SDL_VIDEO_WAYLAND_WMCLASS` to `reel` the way `app.py` does for `aux`, then use `windowrulev2 = monitor ..., class:^(reel)$` + `fullscreen`. Its state goes to `~/.config/aux/reel-state.json` |
| `.bat` launchers, `auxvj.spec` exe build | Windows | `./aux` and `python -m auxvj.reel` are the Linux equivalents |

## 5. What was tested, and how

### Tested for real: on the projector, with Traktor and the S3

The setup was Windows 10, Traktor Pro 4 with a Kontrol S3 (4-channel WASAPI
shared endpoint at 44.1 kHz), Traktor on the laptop screen, and an LED
projector at 1280x720 as an extended display.

- **The Windows port** (`windows-core`, `windows-extras`):
  - Capture: the S3 is found by name, and the tempo matches Traktor after the
    44.1 → 48 kHz conversion. The headphone cue does not drive the visuals.
    Unplugging and replugging the S3 recovers by itself (`RECONNECTING`).
  - Display: full screen on the projector stays put while I work in Traktor,
    and the DPI is correct at 125 %.
  - The global hotkeys work from inside Traktor without taking its keys or
    the AltGr characters.
  - Recording stays in sync with the sound after the mux.
  - The exe builds and runs from another folder.
- **The video scene:** all modes 0–9 were compared on the projector. Mode 9
  ("mono estable") was the one chosen.
- **The dynamics:** checked against my own tracks. I recorded them with
  `--dyn-wav` / `--dyn-log`, plotted the curves with
  `tools/plot_dynamics.py`, and replayed them with `--dyn-replay` after each
  change until kick, level and drive matched what I heard.

### Automated tests only, not yet tried in a real session

**The pulse pack, `scenes.pattern`, the palettes by kind of scene, the bass
shake and the reel** have automated tests (`tests/test_pulse.py`,
`test_rotation.py`, `test_reel.py`), but have not been used yet in a real
session with Traktor and the projector. The reel's CPU figure in the README
(about 0.8 of one core, i7-11800H at 1920x1080) is a measurement, not a
session.

### Unit tests

All of `tests/test_*.py` pass: dynamics, pulse, reel, rotation, safety,
video modes, shuffle, live keys, resampler/BPM and WASAPI reconnect. Each
runs with pytest or directly with `python tests/test_x.py`.

### Not tested on Linux

Nothing after PR #1 has been run on Linux: no `parec` run of the dynamics or
the pulse pack, no reel on Wayland, and no Hyprland binds. That is why the
`windows-core` changes to shared code were kept small.

## 6. Starting it on Linux

```bash
git fetch https://github.com/Ernesto1313/windows-traktor windows-full
git switch -c windows-full FETCH_HEAD
./setup.sh                      # or let ./aux create the venv
./aux --list-audio              # is the sink's .monitor listed?
./aux --probe                   # 20 s: BPM, sections, levels; should match the music
./aux --list-displays           # numbering for --display
./aux --list-scenes             # the pulse_* scenes and the new palettes should appear
./aux --scene pulse_rings       # one pulse scene by hand
./aux --dyn-log /tmp/d.csv --probe 60 && python tools/plot_dynamics.py /tmp/d.csv
python -m auxvj.reel ~/Videos/some-clips --windowed
```

Things to check first:

1. `--probe`: the tempo is right and the sections change with the music.
   Everything in `pulse` depends on the analyser behaving as before.
2. A pulse scene: a break is dark, each kick hits and fades before the next,
   and a drop is the brightest. If kicks look weak or constant, the `--dyn-log`
   plot shows where.
3. `--config projector720` loads; `audio.device` in it is ignored.
4. `./aux --global-keys` only prints that it is Windows-only.
5. reel opens windowed and plays; then try the window rule for full screen.

## 7. Ideas, not implemented yet

Nothing below exists in the code; they were planned and never started.

- **Real video cut to the beat (`video_real`).** Frames drawn as scaled
  images instead of characters, with modes that jump-cut, freeze-and-step or
  loop-roll the clip on each kick and build.
- **The DJ's screen, projected conceptually.**
  - **`booth`:** capture only the Traktor window at a low frame rate and
    redraw its decks, waveforms and BPM as characters in the palette.
  - **`mixer`:** read Traktor's faders, EQ, filters and FX over MIDI Out
    (a loopMIDI virtual port) and draw a mixer that highlights the control
    being moved.
