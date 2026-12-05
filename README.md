<p align="center">
  <img src="docs/logo.png" alt="aux" width="100%">
</p>

<p align="center">
  <b>Audio reactive visuals for DJ sets.</b><br>
  It listens to whatever your speakers are playing, reads the shape of the
  track, and throws it at a TV while you keep working on the laptop.
</p>

---

Thirteen scenes rendered as a live character grid. It follows the tempo, locks
to the beat, works out whether the track is in a breakdown, a buildup or a drop,
and restyles itself to match. Optional camera input turns you or the room into
part of the visuals, your own video clips can become scenes, and the whole look
saves to a preset you can reload.

```
./setup.sh      # once: creates .venv and installs dependencies
./aux           # start
```

## How it hears the music

It records the **monitor of your default audio sink**, which is literally the
signal going to the speakers. That has three useful consequences:

* **Your DJ software needs no configuration at all.** No routing, no virtual
  cable, no loopback device, no plugin. Just play, and the visuals follow.
* It follows *any* application, because it listens to the output rather than to
  a program. A browser, a media player, a second laptop coming in through your
  interface: all of it works the same way.
* Your headphone cue is not picked up, because that goes to a different device.
  The visuals follow what the room hears, which is what you want.

Check what it will listen to:

```bash
./aux --list-audio          # sources; the ".monitor" ones are outputs
./aux --target alsa_output.pci-0000_63_00.6.analog-stereo.monitor
```

If you later run the master through a USB audio interface, switch your default
sink to it (or pass `--target <that sink>.monitor`) and nothing else changes.

> The app refuses to start if the chosen source does not exist, and warns loudly
> if it is not a monitor. Capturing the room mic instead of the mix is the one
> failure that would quietly ruin a set, so it is made noisy rather than silent.

## Testing it

**1. Does it hear the music?** No window, no TV, just a terminal meter:

```bash
./aux --probe          # 20s, or --probe 60
```

Play anything through your speakers. The bars should move, the tempo should
lock, and the beat marker `|` should walk across four positions with `*` on the
beat:

```
level           bass            mid             high                bpm  conf  beat
######........  ###########...  #########.....  ###...........    126.1  1.00  ..|.*
```

It finishes with `OK:` or a `FAIL:` explaining what to check. With nothing
playing, every bar reads empty and it reports no audio. That is the correct
result, not a bug.

**2. Does it draw?** Run it in a window on the laptop first:

```bash
./aux
```

Press `h` for the HUD and check it says `audio:pulse`, not `ERR` and not
`!MIC?`. That last one means it is listening to a microphone rather than your
mix. Then walk the scenes with `1` to `9`, and try palettes with `[` and `]`.

**3. Does the camera work?** Press `c`, then `3` for the camera scene and `m` to
cycle luma, edges, ghost and thresh. Check the privacy shutter is open: a
covered lens reports "camera has no contrast" rather than showing a black
screen.

**4. Does it read the vibe?** Run with `--hud full` and watch the `vibe:` line
during a track you know. It should say `break` when the kick drops out and
`build` while a riser climbs, and the tension meter should fill toward the drop.

**5. Then move it to the TV** (below), and use `-`, `=` and `b` to tune the grid
size and brightness to the screen and the room. Press `w` to save what you end
up with.

## Putting it on the TV

1. Plug the TV in and find its port:

   ```bash
   hyprctl monitors | grep -E "^Monitor|availableModes"
   ```

2. If your `~/.config/hypr/monitors.conf` uses a blanket `monitor=,preferred,auto,auto`
   with `GDK_SCALE=2`, that is right for a retina laptop panel but wrong for a
   1080p TV. Give the TV its own line so it renders 1:1:

   ```
   monitor = HDMI-A-1, 1920x1080@60, auto, 1
   ```

3. Send the window to the TV and fullscreen it. The window sets its app-id to
   `aux`, so a rule works reliably:

   ```
   windowrulev2 = monitor HDMI-A-1, class:^(aux)$
   windowrulev2 = fullscreen, class:^(aux)$
   ```

   Or skip the rules, drag it across, and press `f`.

Running fullscreen directly on a chosen output also works:

```bash
./aux --fullscreen --display 1
```

## Controls

Everything is one keypress, so it can be driven with the hand that is not on the
mixer.

| key | action | key | action |
|---|---|---|---|
| `1` to `9` | pick a scene | `n` / `p`, arrows | next / previous scene |
| `space` | auto-switching on/off | `m` / `M` | cycle that scene's own modes |
| `[` `]` | palette | `,` `.` | character ramp |
| `b` / `B` | brighter / dimmer | `g` | gamma toggle |
| `u` / `U` | hue shift / reset | `s` / `S` | audio sensitivity |
| `c` | camera on/off | `v` / `V` | next / previous video clip |
| `x` / `t` | post-FX / trails | `-` `=` | grid resolution |
| `k` / `K` | transition style | `z` / `Z` | feedback zoom / kick punch |
| `h` | HUD: min, full, off | `w` | quick-save preset |
| **`tab`** | **preset / look menu** | | (load, save, new text scene) |
| `r` | **record on/off** | `0` | **scene mixer on/off** |
| `f` | fullscreen | `q`, `esc` | quit |
| `l` / `L` | next / previous video mode | `j` | pin the video scene (auto stays on it) |

Auto-switching changes scene on a **16 beat phrase boundary** when the tempo is
locked, so transitions land musically instead of arbitrarily. A drop overrides
that and cuts immediately.

## Transitions

Scenes hand over cell by cell on the character grid, not with a video
crossfade. On the moving edge, characters "decode" as random bright glyphs
before they settle.

| style | what it does | length |
|---|---|---|
| `dissolve` | cells flip over at random | 1 bar, in beat steps |
| `wipe` | a decoding front sweeps across, in a random direction | 1 bar, in beat steps |
| `iris` | a circle opens from the centre, pushed out on each kick | 1 bar |
| `glitch` | bands of rows flicker, slide sideways and flip over | 2 beats |
| `flash` | a white flash, then a hard cut | about 0.5s |
| `fade` | the old plain crossfade | about 0.5s |
| `cut` | instant | none |

When the tempo is locked, lengths are counted in beats. The stepped styles jump
forward at the start of each beat and hold, so a wipe crosses the screen in four
moves that land on the kicks.

`k` cycles the style. `auto` (the default) picks one by section: dissolve in a
break, glitch in a build, iris in a drop, wipe in the groove. The moment a drop
lands always uses the `drop` style, a flash by default. Set them in the preset:

```toml
[transitions]
style = "auto"
drop = "flash"

[sections.build]
transition = "glitch"
```

The mixer uses the same styles, so the crossfader drives a wipe or iris rather
than a fade.

Palette and ramp changes blend in too. A palette change fades between the two
colour tables, and a ramp change dissolves cell by cell. When the section
changes, both take one bar. When you change them by hand, they take a fraction
of a second.

### Hiding the overlay

Three HUD levels, cycled with `h` or set with `--hud`:

* **`off`**: nothing is drawn over the visuals at all. This is the one to
  project. `--clean` is shorthand for it.
* **`min`** (default): a brief centred message when *you* press a key. Automatic
  scene changes stay silent, so nothing flashes up during a set.
* **`full`**: the diagnostic overlay, with fps, tempo, beat position, band
  levels, the detected section and a tension meter.

```bash
./aux --clean            # pure visuals
./aux --hud full         # everything, for setting up
```

## The scene mixer

Press `0` for two decks and a crossfader, the way a DJ mixer works. Both scenes
render at once and the fader blends between them, so you can bring a scene in
gradually instead of cutting.

| key | action |
|---|---|
| `0` | mixer on/off |
| `;` / `'` | crossfader toward deck A / deck B |
| `\` | hard cut to the other deck |
| `/` | transition to the other deck in the current style (one bar for most) |
| `1`-`9` | set the scene on the **audible** deck |
| `shift`+`1`-`9` | cue a scene on the **idle** deck |

With the mixer up, automatic switching changes too: it cues the next scene on
the idle deck and rides the fader across using the section's transition, timed
to the beat, so transitions land on the music.

Deck assignments and the mixer state are saved with the preset.

## Recording your set

Press `r`. It writes an MP4 to `~/Videos/aux/` with the visuals as video and the
music as the audio track, pulled from the same source the visualiser listens to,
so nothing needs routing or syncing by hand.

```bash
./aux --record                      # start recording at launch
./aux --rec-fps 60                  # default is 30
./aux --rec-scale 1280x720          # scale down to keep the encoder light
./aux --rec-dir ~/sets              # somewhere else
```

Encoding runs on a background thread behind a bounded queue. If the encoder
falls behind, frames are **dropped rather than allowed to block the render
loop**: a stuttering recording is a nuisance, stuttering visuals in front of a
room are not. The HUD shows elapsed time and the dropped count while recording.

On Windows the audio is written by aux itself and muxed when you stop; see
[Recording on Windows](#recording-on-windows).

Requires `ffmpeg`. At a 160x51 grid, 30 fps recording with x264 `veryfast` runs
alongside 60 fps output with frames to spare; raise `--rec-fps` or drop
`--rec-scale` if your machine has the headroom.

## Scenes

Eighteen of them. Keys `1` to `9` cover the first nine, and `n` / `p` reach the
rest.

| # | scene | camera | what it does |
|---|---|---|---|
| 1 | `tunnel` | | forward tunnel; bass drives speed, mids the twist |
| 2 | `spectrum` | | mirrored spectrum with peak-hold caps |
| 3 | `camera` | **yes** | you, as characters: luma, edges, ghost, thresh |
| 4 | `grid` | | infinite perspective floor grid |
| 5 | `rings` | | shockwaves fired by every kick, plus a radar sweep |
| 6 | `strobe` | | hard geometric flashes locked to the beat |
| 7 | `glitch` | | block displacement, tearing and dropped rows |
| 8 | `ridges` | | scrolling spectrum ridgelines |
| 9 | `kaleido` | | mandala whose fold count follows the vibe |
| 10 | `contours` | | moving topographic isolines |
| 11 | `plasma` | | sine field warped by each frequency band |
| 12 | `matrix` | | glyph rain; each column follows its own frequency band |
| 13 | `starfield` | | warp stars, bursting on onsets |
| 14 | `waveform` | | oscilloscope and stereo vectorscope |
| 15 | `hexdump` | | a live hex dump of the actual waveform |
| 16 | `life` | | Conway's life, seeded by the drums |
| 17 | `banner` | | big text: your messages, the BPM, the section |
| 18 | `video` | | **your own clips** |

Six of these lean cold and machine-like, and pair well with the harder
palettes: `grid`, `strobe`, `glitch`, `contours`, `hexdump` and `matrix`.
`./aux --config techno` loads a preset built around them.

`hexdump` is not decoration: the bytes are the actual waveform quantised to
0-255, scrolling in step with the tempo, with loud bytes brighter.

The lissajous mode in `waveform` is useful as well as decorative: a vertical
line means mono, a wide blob means a wide stereo image, and a hard diagonal
warns of a phase inverted channel.

The `edges` mode of the camera scene reads best on a TV from across a room,
because flat luminance turns to mush at a distance.

> **Photosensitivity.** `strobe` flashes, and so does `glitch` to a lesser
> degree. Flashes fire only on beats, never on subdivisions, which caps the rate
> at roughly 2 to 3 Hz at club tempos and keeps it under the threshold usually
> cited for photosensitive epilepsy. If you modify it, do not strobe on eighths
> or sixteenths: at 140 BPM that is 9.3 Hz, squarely in the risky band. Drop
> `strobe` from `scenes.enabled` if you would rather not have it at all.

### Your own video clips

Point `content.videos` at files, folders or globs. Clips loop, playback speed
follows the energy, they advance every couple of phrases, and a drop cuts
straight to the next one. `v` and `V` step through them by hand.

If no clips are configured or none are found, **the `video` scene is left out
entirely**. It does not appear in the rotation, does not take a number key, and
auto-switching never lands on it. The same applies to the camera scenes when no
camera is available, so nothing in the rotation is ever a dead screen.

```toml
[content]
videos = ["~/Videos/vj", "~/clips/*.mp4"]
video_fragment_phrases = 2   # phrases (16 beats) between clip changes
```

#### Random fragments of long footage

With `video_shuffle = true` every clip change, whether on the phrase, on a drop or
with `v`, jumps to a random fragment: a random clip (never the one just
shown) from a random point, leaving enough of the clip for the fragment to
play out. A folder of long recordings becomes an endless supply of short
cuts. The jump runs on the decode thread, so the last frame stays on screen
while it lands. A file that does not report its length starts from the top.

```toml
[content]
videos = ["~/Videos/vj-small"]
video_shuffle = true
```

Seeking is only quick in files with frequent keyframes. Camera footage
usually has few, and in some containers OpenCV lands nowhere near the point
it was asked for: on 7-minute MPEG-2 camcorder files (`.MOD`), a jump took
0.3 s typically and up to 2 s, and landed minutes off. `tools/prep_clips.py`
makes small copies that seek in ~15 ms (it needs ffmpeg). They are about
640 px wide (the grid is far coarser than that anyway), deinterlaced,
square-pixelled, H.264 with a keyframe every 25 frames, and have no audio.
Files already converted are skipped, so you can run it again after adding
footage:

```bash
python tools/prep_clips.py ~/Videos/camcorder ~/Videos/vj-small
```
```bat
prep-clips.bat "%USERPROFILE%\Videos\camcorder" "%USERPROFILE%\Videos\vj-small"
```

It reads camcorder formats the scene itself does not list (`.MOD`, `.TOD`,
`.MTS`, `.VOB`, ...), and writes `.mp4` files the scene does read.

#### A clear picture for projectors

Through a dim, soft projector the default video look (wobbling rows on the
bass, contrast pumping with the kick, trails and feedback on top) can turn to
mush. `video_clear` picks one of ten looks, to compare on the projector:

| | mode | colour | with the music | contrast |
|---|---|---|---|---|
| 0 | off | the original look, motion and all | everything | none |
| 1 | mono acento | black and white | each kick tints only the brightest cells, for an instant | medium |
| 2 | duotono | navy (dark) to cream (light) | none; a soft flash on a drop | soft |
| 3 | paleta lenta | the current palette's ramp | a new palette each phrase, fading over ~2 s | medium |
| 4 | color real | the clip's own colours, a little more saturated | none | medium |
| 5 | color real + beat | as 4 | saturation rises on each kick, falls between | medium |
| 6 | neon contornos | dim picture in one tone, outlines in the complementary colour | outlines light up on the kick | strong |
| 7 | energia | follows the section: break cold blue, build warming, drop magenta/orange | smooth changes | medium |
| 8 | thermal | the earlier banded look (`video_palette`), with colour rings on the beat | rings | medium |
| 9 | mono estable | mode 0's picture (brightness onto one single-hue palette: phosphor, amber, ice, blood, void, ...) | the next palette on each drop, fading ~1 s | stretch only |

Every mode but 0 is **still**:

* The glyphs come from the video's brightness alone (after local contrast,
  OpenCV's CLAHE, and a level stretch), and the clip plays at exactly 1x. The
  music only ever touches the colour.
* In modes 1-5 and 7 the colour's luminance *is* the cell's brightness: dark
  areas get dark colours, light areas light ones. Only hue and saturation
  differ from mode to mode. (6 lifts its outlines on purpose; 8 is kept as it
  was, to compare.)
* Nothing outside the scene follows the music either while the video is on
  screen: trails, feedback zoom, chromatic aberration and kick punch are held
  at zero, bloom stops pulsing with the energy, a transition into or out of
  the video is a plain fade (no beat-stepped wipe, breathing iris, glitch or
  flash), and a section's brightness or ramp change waits until the video has
  gone. All of it comes back when the video leaves. Pressing `w` meanwhile
  saves the real values.

Every mode's parameters (colours, contrast, floors, decay times) are in one
table, `CLEAR_MODES`, at the top of `auxvj/scenes/video_ascii.py`.

```toml
[content]
video_clear = 9              # 0..9; true still loads, as 8
video_palette = "thermal"    # mode 8's palette
video_kick_burst = 1.0       # mode 8: strength of the ring on each kick; 0 = off
video_drop_burst = 1.0       # ...and of the bigger one on a drop
```

Live, `l` (or `ctrl+alt+l` with `--global-keys`) steps to the next mode and
`L` (`ctrl+alt+shift+l`) to the previous one, with a large notice on screen,
e.g. `VIDEO 4 · color real` (with the HUD on `min` or `full`); `w` saves the
mode. `j` (`ctrl+alt+j`) pins the video scene: it cuts to it, and
auto-switching and drops stay there until you press it again. The startup
log says which mode a session starts in, e.g.
`[aux] video_clear: VIDEO 4 · color real`.

The picture (CLAHE, the grid, outlines, the clip's colours) is worked out once
per decoded frame; per rendered frame only the colours are recomputed.

### Dynamics: kick, level, drive

The analyser's bands are normalised against a ceiling that decays in ~15 s,
which keeps the original scenes lively at any gain but makes a long break
look as strong as the drop. `auxvj/dynamics.py` adds values with a long
memory, for the pulse scenes:

* `kick`: the kick's envelope (sub + bass), instant attack, down to ~10 %
  after `audio.kick_decay` beats (default 0.8; `--kick-decay`). Its height is
  relative to the last 64 kicks (90th percentile). Counted in kicks, not
  time: a break has none and cannot lower it, and a new, quieter track is
  back to full height after ~64 kicks.
* `kick_hold`: a peak line over it, held ~1/4 beat, then falling slowly.
* `level`: power relative to how loud the last ~32 s of music *with a kick*
  were. Break ~0.2, drop and groove ~1.
* `drop_glow`: 1 on a drop, easing to 0 over ~16 bars.
* `drive`: a ceiling per section times `kick`: break low, build rising with
  tension, drop 1 and lifted by `drop_glow`. A long groove's ceiling tires
  from 1 to 0.75 over 32 bars, so the next drop stands out.

To check them against your own tracks:

```
run-aux.bat --probe 400 --device "Kontrol S3" --dyn-log set.csv --dyn-wav set.wav
.venv\Scripts\python tools\plot_dynamics.py set.csv                       # -> set.png
.venv\Scripts\python tools\plot_dynamics.py set.csv --start 95 --end 105  # zoom on some kicks
```

`--dyn-wav` keeps the captured audio (WASAPI, native rate, 16-bit). After a
change to the engine, run it again without playing anything:

```
.venv\Scripts\python -m auxvj --dyn-replay set.wav --dyn-log set2.csv
```

The replay goes through the same resampler and analyser as live, ~9x faster
than real time.

`--dyn-log` also works with the visuals running. The PNG shows, per lane:
section and tension; `level` (and, in grey, the 15 s-normalised bass); `kick`
with `kick_hold` and a tick per beat; `drive`; `beat_pulse`.

### The pulse pack

Seven scenes, `pulse_*`, that run on the dynamics above instead of the 15 s
bands, with one rule: a break is minimal and calm, a build rises, a drop is
the most, and every kick is a hit that has fallen away before the next one.
Strong hits light a region (a ring, a bar, a band), never the whole screen.
While one is on screen the motion post-FX (trails, feedback zoom, chroma,
kick punch) are held off: they would smear each hit into the next.

| scene | |
|---|---|
| `pulse_meter` | equaliser bars against long-memory band levels, peak lines that fall slowly; the bass bars ride the kick |
| `pulse_rings` | one ring per kick, gone before the next; dark between; several per kick in a drop; the roll's ticks in a build |
| `pulse_tunnel` | a tunnel that steps one ring forward per kick and creeps in a break |
| `pulse_build` | a gauge that fills with the build's tension, a ring that ticks the roll (1/4, 1/8, 1/16), and bursts on the drop |
| `pulse_scope` | an oscilloscope, a hairline in the calm and thick on each kick |
| `pulse_stars` | the starfield, jumping forward on each kick, drifting in a break |
| `pulse_grid` | the perspective floor, one tile per kick, a line racing out of the horizon |

Their shared pieces (what "calm" means, the resting brightness, the roll's
speed by tension, kick events) are in `auxvj/scenes/pulse_common.py`.

### Flash safety

Whatever the scene, the whole screen never flashes more than three times a
second: a rise of the screen's mean luminance by 10 % or more within 1/3 s
of the previous one is capped (the frame is dimmed just under it). A strong
hit confined to part of the screen moves the mean little and passes. Turn it
off with `--no-flash-guard` or `display.flash_guard = false` -- not advisable
with an audience.

### Without a camera

Pass `--no-camera`, or set `camera.enabled = false`. Auto-switching skips camera
scenes when no camera is available, so the show never lands on a dead screen. If
the camera is on but the lens is covered, it says so instead of going black.

```bash
./aux --no-camera                 # generated scenes only
./aux --list-cameras              # which indices actually deliver frames
./aux --camera 2                  # e.g. an external USB camera
```

Laptops often expose an infrared sensor as a second video device.
`--list-cameras` reports both as working, but you want the RGB one, usually
index 0.

## Reading the vibe

It works out what the track is doing and changes the look to match. Five
sections, derived from features measured against a 45 second running median, so
it adapts to the record rather than to absolute levels:

| section | what it means |
|---|---|
| `intro` | almost nothing playing |
| `break` | the kick has dropped out and energy sags; pads and vocals carry it |
| `build` | energy and brightness climbing together: risers, snare rolls |
| `drop` | energy and kick slam back after a build or a break |
| `groove` | the steady state |

Alongside it is **`tension`**, from 0 to 1, which ramps through a buildup, peaks
on the drop and settles in the groove. Scenes use it to push their own
intensity: `kaleido` shatters into more folds, `ridges` grows taller, `banner`
tears itself apart.

Give each section its own look in the config. Anything you omit is left alone:

```toml
[sections.break]
palette = "ice"
scenes  = ["plasma", "waveform", "life"]

[sections.drop]
palette    = "infrared"
brightness = 1.2
scenes     = ["tunnel", "starfield", "matrix", "kaleido"]
```

**A drop always cuts to a new scene on the beat it lands**, ignoring the phrase
clock, because that is the moment worth cutting on.

Measured on real tracks by grouping the audio by the section the detector
reported, then measuring bass energy straight from the waveform:

| detector says | share of time | bass vs. groove |
|---|---|---|
| `intro` | 9% | 0.15x |
| `break` | 9% | 0.38x |
| `build` | 3% | 0.68x |
| `drop` | 12% | 1.00x |
| `groove` | 67% | 1.00x |

Cleanly monotonic, with no hand labelling involved.

## Presets

### The menu

Press **`Tab`** for an on-screen menu to load, save and adjust presets without
touching a config file or the command line. It is drawn in the character grid
like everything else, so it works on the projected output too, and the visuals
keep running behind it.

```
+- aux ---------------------------------+
| > load preset          3 available    |
|   save preset as...                   |
|   overwrite            techno.toml    |
|   palette              concrete       |
|   ramp                 classic        |
|   brightness           1.15           |
|   grid width           150            |
|   hud                  min            |
|   auto-switch          on             |
|   post-fx              on             |
|   scene                grid  (10 en.) |
|   close menu                          |
| arrows move/adjust  enter ok  tab close |
+---------------------------------------+
```

Arrow keys (or `hjkl`) move and adjust in place, `Enter` activates, `Esc` steps
back and then closes. **Save preset as...** opens a name field. Loading applies
immediately: palette, ramp, FX, the scene rotation and the per-section styling
all change without a restart.

### Making a text scene

**New text scene...** in the menu opens a field, and whatever you type becomes
its own scene in the rotation: a shout-out, the set title, a "last track" card.
It gets its own name and its own number key, and it renders through the same
machinery as `banner`, so it pulses on the beat and shears with the bass.

Text scenes are part of the preset. Save it (`w`, or **overwrite** in the menu)
and they come back next time. In the file they live in a `[text]` table, keyed
by scene name, so you can also write them by hand:

```toml
[text]
setname  = "NIGHTSHIFT"
lasttune = "LAST TRACK"
crew     = "SHOUT OUT TO THE CREW"
```

### The file

A preset is one TOML file holding the whole look: scenes in rotation, palette,
grid, post-FX, video clips, and the per-section styling. The intended workflow
is to tweak it live and then save it.

```bash
./aux --config default      # balanced starting point
./aux --config techno       # colder, harder, built for 140-165 BPM
./aux --list-presets        # what is available
```

Press **`w`** at any time to write the current look back out: grid size,
palette, brightness, FX, which scene you are on, all of it. It saves to
`~/.config/aux/live.toml` unless you pass `--save-config`.

Presets are searched in `~/.config/aux/` and the repository's `presets/`. On
Windows the personal folder is `%APPDATA%\auxvj` instead
(`C:\Users\<you>\AppData\Roaming\auxvj`): `AUX` is a reserved device name
there, which no folder can take.
Anything on the command line beats the config, so `--config myset --cols 220`
does what you would expect.

See `presets/default.toml` for a commented example of every option.

## Tuning it for the room

```bash
./aux --cols 200 --brightness 1.4 --palette phosphor --ramp blocks
```

* `--cols` is the character grid width, and the single biggest look and feel
  knob. Lower is chunkier and more readable from a distance, higher is more
  detailed. Adjustable live with `-` and `=`.
* `--brightness` matters because TVs vary enormously. Raise it if the room is
  bright.
* `--sensitivity` can be raised for quiet or heavily compressed material.
* `--no-fx` turns off bloom, trails, scanlines, chromatic aberration, feedback
  zoom and kick punch if you want clean characters.
* **Feedback zoom** (`z`) scales the trails up a little every frame, so the
  image streams out of the centre like pointing a camera at its own monitor. It
  surges on the kick. Set `zoom` and `spin` under `[look.fx]`. It needs trails
  on.
* **Kick punch** (`Z`) pushes the whole picture toward the viewer on each beat.
  Set its strength with `punch`.

Palettes: `amber phosphor synthwave ice fire mono acid ultraviolet infrared cyber`

Harder, colder ones for techno: `concrete blood void rust`

Banded ones, where each quarter is a different hue rather than just a lighter
one, made for `video_clear` but fine anywhere: `thermal duotone toxic`

Ramps: `classic blocks long tech shade binary dots minimal`

## Windows + Traktor

Everything above works on Windows too: scenes, rendering, presets, controls.
What differs is how the music gets in, how the window reaches a projector or
TV, and how aux shares one laptop with the DJ software. The examples use
Traktor Pro with a Kontrol S3, but any DJ software that plays through a WASAPI
device works the same way.

```bat
setup.bat          :: once: creates .venv and installs dependencies
run-aux.bat        :: start (not aux.bat: AUX is a reserved name on Windows)
```

You need Python 3.12 (`winget install Python.Python.3.12`) and, for recording,
ffmpeg on the PATH (`winget install ffmpeg`).

### Traktor setup

* **Preferences > Audio Setup:** Audio Device = *Traktor Kontrol S3*, driver
  **WASAPI** (shared). aux listens to what Windows mixes into the device; ASIO
  bypasses that mixer entirely, so with ASIO there is nothing to hear.
* **Preferences > Output Routing:** Mixing Mode **Internal**, Output Master
  **1/2**, Output Monitor **3/4**.

### How it hears the music

On Windows aux records the *loopback* of an output device, the Windows
equivalent of the Linux sink monitor: exactly what that device plays. Like on
Linux, by default that is **the default output**. A DJ controller is usually
not the default output, though (the laptop speakers or an HDMI screen often
are), so name the device your DJ software plays through:

```bat
run-aux.bat --list-audio                 :: outputs, channels, sample rates
run-aux.bat --device "Kontrol S3"        :: record that output (part of its name)
run-aux.bat --probe --device "Kontrol S3"  :: terminal meter, as on Linux
```

or put it in your preset, so you never have to type it:

```toml
[audio]
device = "Kontrol S3"
```

* aux analyses channels **1/2**, which on a 4-out controller like the S3 is the
  master, so pre-listening on the cue (3/4) never moves the visuals.
  `--channels 3,4` picks others.
* The S3 runs at 44.1 kHz. The audio is converted to 48 kHz before analysis;
  without that, every tempo would read about 9% fast.
* If the device is unplugged or Traktor is closed, aux keeps running, shows
  `RECONNECTING` (or `no signal, retrying`) and picks the device up again by
  itself, checking every two seconds. Without `--device` it follows whatever
  the default output is by then.
* `--bpm-range 95-190` shows drum & bass at full tempo (see
  [Known limitations](#known-limitations)).

Only output devices are ever considered. It never opens a microphone unless you
ask for one with `--audio sounddevice`, and then the HUD flags it `!MIC?`.

### Projector or TV

1. Plug it in and press `Win+P` > **Extend**.
2. Find its number:

   ```bat
   run-aux.bat --list-displays
   ```

3. Start on it:

   ```bat
   run-aux.bat --config projector720 --fullscreen --display 1
   ```

On Windows "fullscreen" is a borderless window laid exactly over that display,
not exclusive fullscreen, so clicking into Traktor on the laptop screen never
minimises it or makes it flicker. If the display is not connected, aux stays
in a window instead of covering your screen. `f` toggles as usual. aux is DPI
aware, so 125 % display scaling does not blur or misplace it.

`presets/projector720.toml` is tuned for small LED projectors: fewer, larger,
bold cells, high-contrast palettes, lifted brightness, and none of the effects
a dim, soft lens swallows. It also records the Kontrol S3
(`device = "Kontrol S3"`); change that line for another interface.

### Controlling it while Traktor has the focus

```bat
run-aux.bat --global-keys
```

| key | action | key | action |
|---|---|---|---|
| `Ctrl+Alt+N` / `P` | next / previous scene | `Ctrl+Alt+A` | auto-switching on/off |
| `Ctrl+Alt+O` | next palette | `Ctrl+Alt+B` / `V` | brighter / dimmer |
| `Ctrl+Alt+H` | HUD | `Ctrl+Alt+C` | camera on/off |
| `Ctrl+Alt+L` / `+Shift` | next / previous video mode | `Ctrl+Alt+J` | pin the video scene |

These are system-wide hotkeys for exactly those combinations, not a keyboard
hook: Traktor still receives every other key. They are letters only because
on many European layouts `Ctrl+Alt` is `AltGr`, and digits or brackets would
take `@`, `#`, `[`, `]` away from every program. If another program already
owns a combination, aux says so and leaves it alone.

### Sharing the laptop with Traktor

Traktor's audio comes first. On Windows aux runs at below-normal priority, caps
itself at 30 fps, and keeps OpenCV to one thread (its default pool kept six
cores busy for no extra frames). With 100 columns that is about 30 fps for
under one core of an i7-11800H while Traktor plays. If you must choose, lower
`--cols` or the frame rate; never the other way round.

### Recording on Windows

`r` works as on Linux, with one difference under the hood: ffmpeg cannot read a
WASAPI loopback, so aux writes the audio itself, at the device's own sample
rate, to a WAV next to the video, and muxes the two when you stop. That takes a
few seconds in the background (the HUD says `saving recording...`); quitting
waits for it.

### A standalone .exe

```bat
build_exe.bat
```

builds `dist\auxvj\auxvj.exe` with PyInstaller. It is a folder, not a single
file: copy the whole `dist\auxvj` folder wherever you like and run the exe
from there, with the same options as `run-aux.bat`. A one-file exe would unpack
itself to a temp folder on every start and trips antivirus far more often. The
presets travel inside the folder; ffmpeg does not, so install it separately if
you want to record (aux says so when you press `r` without it). The exe is
called `auxvj.exe` because, again, Windows will not create anything named
`aux`.

### Checklist before a gig

1. `run-aux.bat --list-audio` shows the S3 with 4 channels.
2. `run-aux.bat --probe 60 --device "Kontrol S3"` with a track playing: bars
   move, BPM matches Traktor.
3. Cue a track on headphones only, channel fader down: the bars stay empty.
4. `run-aux.bat --config projector720 --fullscreen --display 1 --global-keys`:
   the picture fills the projector and stays there while you work in Traktor.
5. `Ctrl+Alt+N` from inside Traktor changes the scene.
6. Unplug and replug the S3: `RECONNECTING`, then the visuals come back.
7. A ten second recording with `r` plays back with sound, in sync.

> **Why is the Python package `auxvj` and not `aux`?** `AUX` is a reserved DOS
> device name, so Windows refuses to create a file or directory called `aux`,
> extension or not. A package directory named `aux/` would make the repository
> impossible to check out on Windows and `py -m aux` impossible to import. The
> command, the window, the config directory and everything else you actually
> type stay `aux`. Only the folder on disk carries the suffix.

## reel: the clips as they are

`reel` is a separate program in the same repository (`auxvj/reel/`) for when
the projector should just play your clips: in colour, as normal video, full
screen, no audio and nothing following the music.

    reel.bat --display 1                  # or: python -m auxvj.reel --display 1
    reel.bat --display 1 --clip 8 --transition 1.2 D:\clips

- Every clip is cut into segments of `--clip` seconds (6 by default; the last
  one of a clip may be shorter). All segments of all clips go into one
  shuffled bag and are drawn without repeats until every one has been shown,
  then a new round starts -- never two segments of the same clip in a row
  when there is another to take.
- The bag is kept in `%APPDATA%uxvjeel-state.json`: close it and open it
  again and the round carries on. Add or delete clips and the bag adjusts
  without forgetting what was already shown.
- Between segments, one of 17 animated transitions (`--transition` seconds,
  0.8 by default), never the same twice running: crossfade, through black,
  wipes (left, right, up, down, diagonal), push, slide, zoom in, zoom out,
  iris, blinds, checkerboard, dissolve, glitch strips and spin.
- Same window handling as aux: `--display N`, a borderless full-screen window
  that stays put when you click into Traktor, no cursor, below-normal
  priority. The picture keeps its aspect, with black bars if needed.
- Keys (window focused): `n` next clip, `space` pause, `f` full screen /
  window, `q` / `Esc` quit. The console prints one line per clip: the clip,
  the segment and the round's progress (`312/817`).

`build_exe.bat` builds `reel.exe` next to `auxvj.exe`, sharing its files.
Measured on an i7-11800H at 1920x1080: about 0.8 of one core.

## Performance

At a 160x51 grid (1440x816 internal, scaled up to the TV) a frame costs about
6 ms across all thirteen scenes, so 60 fps has roughly 2.5x headroom on a modern
laptop. The character grid is composited with vectorised numpy and OpenCV rather
than per-character blits, which cap out around a few thousand cells.

Raise `--cols` freely. 200 and above still runs comfortably.

## The logo

`docs/logo.png` is not drawn by hand. It is generated by the project's own
rendering pipeline, using the same glyph atlas, palette, density ramp and post
processing as the visuals, so it is a genuine sample of the output:

```bash
./.venv/bin/python tools/make_logo.py             # writes docs/logo.png
./.venv/bin/python tools/make_logo.py --variants  # palette comparison sheet
```

## Known limitations

* **Tempo** was checked against reference BPM values for 40 tracks from a real
  library: 98% within 1 BPM, median error 0.11 BPM. The single miss read a track
  at exactly two thirds of its tempo, which is the "dotted" ambiguity, where a
  track's onset pattern genuinely repeats every 1.5 beats. Beat *phase* is
  corrected against onsets continuously, so the visuals stay on the beat even
  when the number drifts.
* **Tempo is folded into 88 to 176 BPM** by default, so a genuine 85 BPM hip
  hop track reports as 170 and pulses double time, and 187 BPM drum & bass as
  93.5. Move the octave with `--bpm-range` (or `audio.bpm_range` in a preset),
  e.g. `70-140` or `95-190`.
* **Tempo wobbles during breakdowns.** With no kick there is no beat to track.
  It recovers within a bar or two of the drop, confidence drops accordingly, and
  the HUD shows it.
* **Section detection is tuned for four to the floor club music.** The rules
  assume a kick that drops out for breakdowns and returns on drops. Live
  instrumentation, ambient or beatless material will mostly read as `groove`.
* It reads the audio, not your DJ software, so it does not know track titles or
  cue points. Wiring those in would need a controller script on the DJ software
  side, which is a worthwhile follow up if you want track titles on screen.
