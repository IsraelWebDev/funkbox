# Loops: seamless shader loops

GPU shader art that loops exactly: **MP4 / GIF / PNG** from GLSL fragment shaders, composed as layers with blend
modes, post passes and text, with a machine check that the loop is seamless. No accounts, no API keys, no credits,
no NVIDIA GPU (software OpenGL works). Use it from the command line (`python -m funkbox loop ...`) or by Claude over
MCP (the `loop_*` tools). On the target laptop (Iris Xe, GL 3.3) a 1080x1080 frame renders and reads back at ~74 fps.

## Setup

```
python install.py --register desktop          # or --register code; see AGENTS.md
```

That creates a `.venv`, installs numpy / Pillow / a bundled ffmpeg / the MCP SDK / moderngl, renders a smoke test and
registers the one `funkbox` server (a timestamped backup of the Claude config is written first). On a headless Linux
box set `FUNK_GL_BACKEND=egl` (Mesa llvmpipe works, slowly); on Windows leave it unset. `funkbox doctor` shows what
was detected.

## Command line

```
python -m funkbox loop list                                      # presets, shaders, palettes, blend modes, look keys
python -m funkbox loop sheet  --preset hypno-tunnel --seeds 1-9  # pick a variation
python -m funkbox loop sheet  --random --seeds 1-12 --cols 4     # roll whole random looks
python -m funkbox loop sheet  --preset frozen-kaleido --seed 12 --palettes ice,gold,sunset   # pick a colourway
python -m funkbox loop sheet  --preset frozen-kaleido --seed 12 --palettes all --cols 4      # every palette
python -m funkbox loop render --preset liquid-disco --seed 7
python -m funkbox loop render --random --seed 5 --text "FUNK WAS HERE"
python -m funkbox loop render --preset lava-lamp --set palette=toxic kaleido=6 chroma=5
python -m funkbox loop render --recipe out/hero-sun-mandala.json  # reproduce anything exactly
python -m funkbox loop check  shaders/plasma.frag                  # compile + loop check, exit 1 on failure
python -m funkbox loop fits   my-canvas.mp4 --target canvas        # a finished file vs a target + its seam, exit 1 on a FAIL
python -m funkbox loop extend out/loop.mp4 --minutes 60 --audio mix.mp3 -o out/stream.mp4   # an hour from one loop
python -m funkbox loop extend out/loop.mp4 --minutes 60 --bitrate 8M -o out/stream.mp4       # ... about 4 GB, not 22
python -m funkbox loop sheet  --shader shaders/voronoi_pop.frag --seeds 1-9 -o out/vp.png
python -m funkbox loop export-html --shader shaders/plasma.frag --palette vapor -o out/plasma.html  # play it live in a browser
python -m funkbox loop still  --recipe examples/disco_cat.json --t 0.25 -o out/x.png
python -m funkbox loop render --shader shaders/plasma.frag --palette vapor --post chroma=4 grain=0.03
python -m funkbox loop render --recipe examples/disco_cat.json --size 720 --seconds 6   # add --gif for a GIF too
python -m funkbox loop write-shader --ports                        # rewrite the six shaders/*.frag classic looks
```

`--webm` and `--apng` also write a VP9 `.webm` and a looping, silent `.apng` (both are made from the mp4, so they need
an mp4 pass; `--target` delivers an MP4 only and refuses them). `--blur N` (1-16, default 1 = off) averages N sub-frames
per frame for motion blur, centred on the frame with a half-frame shutter; it renders N times slower, and because loop time
wraps, frame 0 blends with the end of the loop, so the seam stays seamless. Film grain gets softer under blur.

`loop render` runs the loop check first and refuses a broken loop (`--no-check` to override). Every render writes
`<name>.json`: a recipe with the shader source inlined, so it reproduces the render even if the `.frag` changes later.
Its `loop_check` entry keeps the seam numbers, and `seam_ratio` says them in one: the step from the last frame to the
first as a multiple of an ordinary frame-to-frame step (about 1.0 means the wrap moves like any other frame; the check
fails above 2.5x). `loop check` prints the same line: `the step at the loop point is 0.99x an ordinary frame-to-frame step`.
Older sidecars written by funk v1 load too (they become shader-layer recipes). Defaults: 540x540, 30 fps, 4 s.

**Spotify Canvas: `--target canvas`.** `funkbox loop render --preset lava-lamp --target canvas` renders a Canvas-ready
MP4: 9:16 at 720x1280, its length pulled into Canvas's 3-8 s window, loop check on, so it repeats behind the song
without a jump. A size or length you give is checked, never changed: `--size 1920` gives 1080x1920, while
`--seconds 12`, a non-9:16 `--width/--height` or a short side outside 720-1080 px stops with the rule it breaks
([Spotify's Canvas guidelines](https://support.spotify.com/us/artists/article/canvas-guidelines/)). It works with
`--audio ... --audio-loop` (the section is 3-8 s already) and refuses `--gif`/`--no-mp4`.

**Square: `--target square`.** `funkbox loop render --preset lava-lamp --target square` renders a 1:1 MP4 at 1080x1080 for
feeds and grids, loop check on. Unlike Canvas it has no length rule, so the length stays what you set (or the default).
`--size 720` gives 720x720; a non-square `--width/--height` stops with "is not 1:1", and `--gif`/`--no-mp4` are refused
as with Canvas.

**Store screens: `--target signage` / `--target signage-portrait`.** `funkbox loop render --preset frozen-kaleido
--target signage` renders a loop for a screen in a shop, lobby or window: a 16:9 MP4 at 1920x1080 (`signage-portrait`:
9:16 at 1080x1920), its length pulled into 15-30 s, the clip length signage guides recommend, loop check on, so the
screen repeats it without a visible restart. A landscape file on a portrait screen leaves black bars, so render one
per orientation. A size you give may be HD up to 4K (720-2160 px on the short side), e.g. `--size 3840`; a length
outside 15-30 s stops with the rule it breaks. `loop fits --target signage` checks a finished file the same way.

**Check a finished file: `loop fits`.** `funkbox loop fits my-canvas.mp4 --target canvas` checks any video file, made
with funkbox or not, before you upload it: shape (9:16), short side (720-1080 px), length (3-8 s), MP4 and H.264, one
`ok`/`FAIL` line each, and the seam: it decodes the file and compares the step from the last frame to the first with the
typical step between frames, with the loop check's thresholds, so a clip that jumps back at the wrap fails; the
seam line ends with that ratio, e.g. `(0.96x)`. An audio
track is a `warn` for Canvas (the song plays, not the clip), and the file size is printed. `--target square` checks
1:1, MP4, H.264 and the seam. `--json` prints the result as JSON; the exit code is 1 when any rule FAILs.

**A long video from one loop: `loop extend`.** For a lo-fi, study or stream background, render a short seamless loop
and repeat it rather than rendering an hour: `funkbox loop extend loop.mp4 --minutes 60 -o stream.mp4`. It checks the
clip's seam first, as `loop fits` does, and refuses a clip that jumps at the join (`--force` repeats it anyway); then
it repeats the video with a stream copy (no re-encode, so an hour takes seconds). The clip's own sound is dropped.
`--audio mix.mp3` lays one continuous audio file under the whole video, never cut where the picture repeats; with no
`--minutes`/`--seconds`, the video runs as long as the audio. The default output is `<loop>-extended.mp4`. After
the seam line it says how often that join is seen (`the loop point comes back 899 times in 3600 s` for a 4 s loop over
an hour), since one visible jump there is seen that many times. It prints
the projected size before writing (`size: about 21.8 GB`) and warns above 4 GB: a stream copy keeps the loop's own
bitrate, so a 24 MB, 4 s loop becomes about 21.8 GB an hour. `--bitrate 8M` re-encodes only the short loop once (H.264,
one keyframe per loop) and then repeats it, so the hour is still a stream copy: that 4 s loop at `--bitrate 8M` made
an hour of 4.2 GB in about 11 s on a 4-core CPU (the projection, from the bitrate, said about 3.6 GB; encoders
overshoot a little).

**A loop on a web page: `loop export-html`.** `funkbox loop export-html --shader my.frag --palette vapor --seed 12 -o
loop.html` writes one self-contained HTML file that plays the loop live with WebGL2: the same GLSL, palette, seeded
`@param` values and loop length, with `iPhase` driven by the clock, so it repeats every `--seconds` like the MP4 and
stays sharp at any size (the canvas fills the page; use it as a background or hero, or in an `<iframe>`). Add `?t=0.25`
to the URL to show one still frame. It works with `--shader`, `--recipe` and presets, but only for what the page can
reproduce exactly: one shader layer at blend normal and full opacity, no masks, bevels, image channels, loop text,
audio or beat grid. Anything else is refused with the reason. Presets carry post passes (grain, posterize, vignette
...), which the page does not run: `--drop-post` exports the loop without them.

## Presets

The eight classic looks are recipes (`funkbox/loops/presets.py`): `acid-plasma`, `pop-moire`, `liquid-disco`,
`hypno-tunnel`, `lava-lamp`, `op-art`, `frozen-kaleido`, `party-poster`. A preset is a shader (one of the six ports
below), a palette, kaleido/spin/zoom as shader params and a stack of post passes plus optional text.
A ninth look, `liquid-metal`, is the `metal` effect (`shaders/metal.frag`, liquid chrome) with the `chrome` palette; `gold`, `mercury` and `iridescent` fit it too.
Three more, `neon-grid` (moire, vapor, scanlines), `deep-sea` (blobs, ice, posterized) and `sun-mandala` (rings, sunset,
kaleido 6), make twelve.
`funkbox loop list` (or the `loop_list` tool) prints them. `docs/history/v1-to-v4-presets.png` compares them with the
retired v1 CPU renderer: same looks, not the same pixels.

**Adding a look.** A look is one entry in `LOOKS` in `funkbox/loops/presets.py`: only the keys that differ from
`LOOK_DEFAULTS` (see Look keys below). Try it with `validate_loop(preset_recipe(name))` (`funkbox.gl`) at the default
settings (540 px, 30 fps, 4 s). A look is only added if that seam check passes: if it fails, change the look or drop it, never
loosen `funkbox/gl/loopcheck.py`. `tests/test_loops.py` renders every entry in `LOOKS` and asserts the check passes, so a new
look is gated there. Then add its name to the list in that test, bump the count in `tests/loops/test_liquid_metal.py`, and run
`python -m funkbox catalog` (the look names are enums in the tool schemas).

## MCP tools

| tool | use |
|---|---|
| `loop_list` | shaders with `@param` ranges, post passes, blend modes, layer types, palettes, preset recipes |
| `loop_preview` | one frame of a recipe, fast. Iterate on the look here. `look` names a look instead of a recipe |
| `loop_sheet` | grid across seeds to choose a variation, or across `palettes` ("ice,gold" or "all", one seed) to choose a colourway. Takes a recipe or `look`; `t`, `cols` and `keep_params` work as `--t`, `--cols` and `--keep-params` do. At most 16 tiles |
| `loop_render` | the real MP4 + PNG + JSON (GIF opt-in). Takes a recipe or `look` |
| `loop_write_shader`, `loop_get_shader` | write GLSL with line-numbered errors and the loop check; read a shader |
| `loop_still` | one frame of a recipe, a `look` or a shader as a poster-sized PNG. `preset` is the canvas size (square, story, landscape ...), not the look |
| `loop_gl_info` | renderer, version, shader names, folders; `bench_frames=30` also times this machine and estimates a `video_seconds` render |

The closed options are enums in each tool's schema, so a client can list them without reading this page: the looks
(`look`), canvas sizes (`loop_still` `preset`), palettes, effects, blend modes and layer types inside a recipe, aspects,
and services. `docs/catalog.json` has the same lists.

Each tool returns a PNG preview with its text, so Claude sees the result and can critique it ("too busy, drop
halftone, push chroma") instead of rendering blind.

Try: *"Make a 6-second 720px loop for a party invite: something hypnotic and warm, with the text SHABBAT PARTY. Show
me 6 options first."*

## Look keys

A preset or `--set key=value` is made of these keys (the `--set` names are the same as the old v1 recipe fields):

| key | effect |
|---|---|
| `effect` | plasma, moire, warp, tunnel, blobs, rings |
| `palette` | acid, vapor, sunset, toxic, candy, ice, paper, mono |
| `cycles` | palette rotations per loop (int) |
| `spin` | rotations per loop (int, negative = counter-clockwise): the shader param `k_spin` |
| `zoom` | breathing zoom amplitude (0.1–0.3): `u_zoom` |
| `kaleido` | mirror segments (4, 6, 8...): `u_kaleido` |
| `posterize` | colour levels (5–10 = screenprint) |
| `halftone` | dot cell size in px (pop-art) |
| `chroma` | RGB split px (pulses with the loop) |
| `scanlines`, `vignette`, `grain` | CRT dressing |
| `text`, `text_size`, `text_wobble`, `text_color`, `shadow` | wavy title; auto-fits width, `\n` for line breaks |

The other post passes are not look keys: add them with `--post`, which replaces the look's own passes, or in a
recipe's `post` list. `--post vhs=3` is a tape look: line wobble in px, with colour bleed and a rolling tracking band
(`jitter`, `bleed`, `band` in a recipe). `--post relief=0.5` gives volume from brightness: a light shades each slope, so
flat shapes read as raised or pressed (`strength` 0 to 1, `angle` default 135°, from the upper left). Flat areas keep
their colour, and it needs no depth model.

## Why the loops are seamless

Time enters every shader only as `iPhase = 2*pi*t`, multiplied by an integer (or through `loopNoise`). Frame N is
therefore frame 0, and is pixel-identical to it except for grain. The loop check renders t=0 and t=1 and compares
them. Float traps are handled in the ports: the palette phase is reduced mod 1 *before* time is added so large field
values keep precision, and the tunnel's `sign()` edges are nudged off the exact symmetry diagonals, where `sin(0)` vs
`sin(2*pi) = -2e-16` would flip pixels between the first and last frame.

## Finishing in other apps (optional)

Loops are a base layer: point another MCP app's read root at the output folder, or use `poster_*` and `image_edit`
(see [stills.md](stills.md)) for layout, typography and compositing.

## Importing a study from a shader collection

`funkbox loop import-glsl STUDY.glsl --period 3` takes one numbered study from a WebGL2 collection (its own `main`,
`uResolution` and `uTime`, an `out vec4` colour) and saves it as a loop shader. Example: the mating-screw study from
[gokayfem/glsl-studies](https://github.com/gokayfem/glsl-studies) (MIT):

```bash
python -m funkbox loop import-glsl path/to/glsl-studies/mechanical/lib/01_mating_screw_threads.glsl --period 3
```

- `--period` is the study's own time cycle in seconds. The loop clock is `uTime = iLoop * period`, so one loop is one
  cycle of the study, and the loop check then decides whether it repeats.
- The rewrite is small and printed as it runs: the version and precision lines go, funkbox's uniforms become its
  macros, `main` becomes `study_main` called from a `mainImage`, and the study's own colour output is `fragColor`.
  Uniforms funkbox does not provide (for example `uOpen`, `uCamMode`) stay declared and read as zero.
- The result is compiled and loop-checked, and saved as `shaders/NAME.frag` with an attribution header. Its
  repository's `LICENSE`, `THIRD_PARTY_NOTICES.md` and `credit.md` are copied verbatim to `shaders/licenses/REPO/` as `.txt`. The
  importer finds the licence by looking above the study, or take `--licenses DIR`.
- Refused, with the reason: library modules with no `main` (import the study that includes them), Shadertoy files
  with `mainImage`, and files with `#include`. Slow studies can take a while to check: `--no-check` saves without it.

## Adding an effect

Write a shader (`funkbox loop write-shader NAME --file x.frag`, or the `loop_write_shader` tool):

```glsl
uniform int k_arms; // @param 2 7 4
vec4 effect(vec2 p) {
  float r = length(p) + 1e-3, a = atan(p.y, p.x);
  float f = 0.5 + 0.5 * sin(float(k_arms) * a + 6.0 * log(r) - 2.0 * iPhase);
  return vec4(palette(f), 1.0);
}
```

Keep every use of `iPhase` multiplied by an integer and the loop stays seamless. The seed samples the `@param`
values, so contact sheets show variations. Params flagged `fixed` (`// @param 0 12 0 fixed`, like the look controls
`u_kaleido`, `k_spin`, `u_zoom` on the six classic shaders) are never sampled: they keep their default or the recipe's value.

## Shader engine

## Shader contract

User shaders are fragment shaders **without a `#version` line**; define `vec4 effect(vec2 p)` (p = `uv()`)
or Shadertoy's `void mainImage(out vec4 fragColor, in vec2 fragCoord)`.

| name | type | meaning |
|---|---|---|
| `iResolution` | vec3 | (width, height, 1.0) |
| `iLoop` | float | loop position t in [0, 1) |
| `iPhase` | float | 2*pi*t. **The only sanctioned way to animate: always multiply it by an integer** |
| `iTime` | float | t * seconds. Shadertoy compat; **breaks loops** |
| `iFrame` | int | frame index |
| `iSeed` | float | the seed, for per-variation offsets |
| `iChannel0` | sampler2D | everything composited below this layer (post passes: their input) |
| `iChannel1..3` | sampler2D | images or typed text listed in the layer's `channels`; with audio, `iChannel3` is the 512x1 log spectrum |
| `iAudio` | vec4 | (bass, mid, treble, level) 0..1 for this frame; zeros without audio |
| `iBeat` | vec4 | (beat phase 0..1, bar phase 0..1, beat index, beats per loop) from `settings.beats`; zeros without it. Loop-safe: a flash on `iBeat.x` hits every beat and the loop still holds |
| `uv()` | vec2 | centred coords, short side spans [-1, 1], **+y points up** |
| `palette(x)` | vec3 | the recipe palette; rotates `cycles` times per loop |
| `pal(x,a,b,c,d)` | vec3 | Inigo Quilez cosine palette |
| `loopNoise(p, r)` | float | 2D simplex noise that loops exactly (circle of radius r in 4D noise) |
| `snoise2/3/4` | float | ashima/webgl-noise simplex noise (MIT) |
| `textAt(iChannel1, p)` | vec2 | a text channel at centred coords: x = coverage 0..1, y = distance to the letters' edge in `uv()` units, negative inside |
| `rot(p,a)`, `wrap01(x)`, `src0(p)` | | rotate; fract; sample `iChannel0` at centred coords |

Parameters: `uniform float u_freq; // @param 2.0 9.0 4.0` (min max default), `uniform int u_arms; // @param 2 8 5`,
`uniform vec3 u_tint; // @param color #ff2bd6`. The recipe seed samples floats/ints in declaration order;
explicit recipe `params` win. **Name integer multipliers of `iPhase` `k_*`** (a non-integer one breaks the loop).
Opt out of the automatic loop test with a `// @noloopcheck` comment (used by `feedback_echo.frag`, which loops
only if the layers beneath it do). Fix a failing loop in the shader; never loosen the checker.

Bundled: `plasma moire warp tunnel blobs rings` (the classic looks, with `u_kaleido`/`k_spin`/`u_zoom` controls) and
`fbm_flow voronoi_pop raymarch_blob feedback_echo` (GPU-only looks).

## Recipe (JSON)

```json
{
  "version": 2,
  "settings": {"width": 720, "height": 720, "fps": 30, "seconds": 4, "seed": 7},
  "palette": {"name": "vapor", "cycles": 1},
  "layers": [
    {"type": "shader", "shader": "shaders/warp.frag", "params": {"u_amp": 0.4}},
    {"type": "image", "path": "cat.png", "fit": "contain", "blend": "screen", "opacity": 0.8, "uv_warp": 1.0},
    {"type": "shader", "shader": "shaders/blobs.frag", "blend": "add", "opacity": 0.5}
  ],
  "post": [{"name": "chroma", "px": 4}, {"name": "grain", "amount": 0.03}],
  "text": {"text": "FUNK", "size": 0.13, "wobble": 6, "color": "#ffffff", "shadow": "#ff2bd6"}
}
```

Blend modes: `normal add screen multiply overlay difference softlight hue`. Post passes: `chroma halftone
posterize scanlines vignette grain relief vhs papercut sketch`.
`papercut` rebuilds the picture as stacked card (`layers`, `shadow`, `offset`, `fibre`); `offset` and the fibre are
measured at a 540 px short side and scale with the render.
`vhs` is a worn-tape pass (`{"name": "vhs", "jitter": 3, "bleed": 4, "band": 0.6}`); on the command line:
`funkbox loop render --preset liquid-disco --post vhs` (the band rolls once per loop, so the seam stays clean).

`sketch` redraws the picture by hand (`ink`, `width`, `boil`, `tones`, `hatch`): flat washes, ink lines where they meet
and hatched shadows. `boil` traces every drawing a little differently.
`settings.draw_fps` (`--draw-fps N`) holds each drawing, as hand-drawn animation does: `10` gives ten different
pictures a second in a 30 fps video. Use it with `sketch`, or the lines change on every frame. Motion blur is off
while drawings are held.

Relative paths resolve against the recipe's folder, then `FUNK_HOME`;
**files must live inside `FUNK_HOME`, `FUNK_OUT` or `FUNK_INPUTS`** (drop your images in `inputs/`). Optional
`"audio": "song.wav"` in `settings` (PCM WAV) drives `iAudio`/`iChannel3`, defaults `seconds` to the clip
length, is muxed into the mp4, and skips the loop check (a whole track does not loop). The JSON sidecar records which
happened in a `"loop_check"` entry: `{"status": "ok", ...}` with the report's numbers, or
`{"status": "skipped", "reason": "audio"}` (`"no_check"` with the CLI's `--no-check`). Loading the sidecar ignores it.

**Audio loops: react to the music and still loop.** `funkbox loop render ... --audio song.wav --audio-loop` (MCP:
`loop_render` with `audio_loop=true`) cuts a section of the track that is a whole number of bars and 3 to 8 s long,
rounds it to whole frames, crossfades the audio where it wraps (50 ms) and saves it as `<name>.loop.wav`. The loop
takes that file as its audio and its length, sets `"audio_loop": true` in `settings`, and the loop check stays on:
the audio is analysed as a circle, so the last frame leads into the first. Without options the section is chosen
automatically: any detected beat may start it, and the start and bar count whose two ends sound most alike win
(quiet intros and breaks are skipped). `--audio-start SECONDS` (`audio_start`) starts it at the nearest beat,
`--audio-bars N` (`audio_bars`) sets its length, `--audio-meter BEATS` (`audio_meter`, default 4) is the beats per
bar; the detector finds beats, not bars, so a track that is not in 4 needs the meter. The sidecar records the cut in
`"audio_section"` (source, start, bars, BPM, length, `drift_ms` = how far whole frames moved it off the bars) and
renders again by itself. The cut also sets `settings.beats` (bars x meter) and `settings.meter`, so a shader can
hit the beat exactly with `iBeat`: `iBeat.x` is the phase within the current beat (0 on the beat), `iBeat.y` the phase
within the bar (counted from the section's first beat; the detector does not know which beat is the downbeat),
`iBeat.z` the beat's index and `iBeat.w` the beats per loop. `exp(-8.0 * iBeat.x)` is a flash that decays after
every beat. `settings.beats` works without audio too (a 4 s loop with `"beats": 8` is 120 BPM); it must be a whole
number of bars so the loop still holds. For an audio loop the check compares the steps around the wrap with the largest step in
the rest of the loop, since a kick already makes the picture jump. A hand-made loop file works too: set
`"audio_loop": true` and make `seconds` its length; the check then tells you whether it wraps cleanly.
`examples/disco_cat.json` is a runnable sample; `python examples/make_cat.py` regenerates its image.

A shader or image layer can carry a `mask`: an image (PNG with alpha) whose alpha scales the layer, so the layer shows
only where the mask is opaque (a logo or text cut-out). `mask_fit` (`cover`, `contain` or `stretch`, default `cover`)
fits the mask to the frame as an image layer is fitted. Only the mask's alpha counts. `examples/layer_mask/`
holds the funkbox mark as an example: `funkbox-mask.png` is its white letters, grown slightly, from
`.claude-plugin/icon.png`, and `funkbox-chrome.json` fills them with the liquid-chrome metal shader.

A `mask` can also be typed text: `{"text": "FUNK BOX", "size": 0.22, "font": "Funkbox Block:800"}`. `size` is the text
height as a fraction of the frame (0.01 to 0.5, the poster range) and `align` is `left`, `center` or `right`. The text is drawn
by the poster text pipeline and checked by the text audit: text that is not drawn exactly is an error, never a different mask.
`examples/layer_mask/funkbox-text-chrome.json` is the example. A layer with a mask can also carry a `bevel` (`width` in pixels,
1 to 64; `strength` 0 to 1; `angle` in degrees): the mask's edges are lit so the shape reads as raised. Only colour changes;
coverage and the interior stay as they are. A bevel needs a mask.

**Typed text inside a shader.** A shader layer's `channels` also take text, with the same keys as a text mask, so a shader
can carve, light or float real words: `examples/text_channel/sand.json` writes in sand.

```json
{"type": "shader", "shader": "sand.frag", "channels": [{"text": "2027", "font": "Rubik:800", "size": 0.2}]}
```

`textAt(iChannel1, p)` reads it: a groove is `smoothstep(0.0, -0.05, textAt(iChannel1, p).y)`, a neon glow
`exp(-9.0 * abs(textAt(iChannel1, p).y))`. The text is drawn by the poster text pipeline; text that is not drawn exactly
is an error. It sits where a text mask would put it (near the top of the frame); shift `p` to move it. What the shader then does to the letters is up to the shader, so look at the result. With audio,
`iChannel3` is the spectrum, so text goes in the first two. In a reel, a `funk2` source may not carry text of its own:
use a text mask with `mask_copy_id`, or render the loop to a video first.

A legacy layer `{"type": "v1", "effect": "blobs"}` is still accepted and converted to the matching shader layer when
the recipe loads. Per-layer `palette` and `cycles` (as `extra` keys of a layer) are honoured by the engine.

Tools never raise: failures come back as a readable `ERROR: ...` string. Nothing is ever printed to stdout (it is the
MCP protocol).

## Quality rig

`funkbox loop rig --out DIR` renders the fixed set in `funkbox/loops/rig.json` (about a dozen looks and one recipe, each with
a seed and a note on what to look for) through the normal `loop render` path with the loop check on. DIR gets an MP4, PNG
poster and JSON sidecar per entry and a `scores.csv` with empty `loop_seam`, `motion`, `colour` and `comment` columns for the
team to fill in. `--size`, `--seconds` and `--fps` shrink it for a quick run. Outputs stay in DIR and are not committed.

## Tests

```
python -m pytest -q        # picks the EGL backend automatically on headless Linux
```


## Plan-driven renders (proposed, not live)

The tools and their input schemas are listed in [docs/catalog.json](https://github.com/IsraelWebDev/funkbox/blob/main/docs/catalog.json). The file is generated from the MCP server: `python -m funkbox catalog` (`--check` verifies it). The website is proposed to plan a render from this catalog: an AI planner writes a plan of these tools, the server checks the plan, and a preview runs it at low resolution or shows a storyboard before a paid render runs the same stored plan. Nothing here changes how the local tools work today. Decision and sign-offs: [docs/adr-plan-driven-renders.md in IsraelWebDev/funkbox-online](https://github.com/IsraelWebDev/funkbox-online/blob/main/docs/adr-plan-driven-renders.md).

## Style packs

A style pack is a finish: a palette and a stack of post passes under one name. `--style NAME` (MCP: `style`) puts it
over any look, shader or recipe and leaves the layers, text, length and motion alone.

| style | what it does |
|---|---|
| `papercraft` | stacked warm card with cast shadows, cut edges and paper fibre |
| `print` | few flat inks, a dot screen and paper grain |
| `tape` | home video tape: line wobble, colour bleed, tracking band, scan lines |
| `handdrawn` | ink lines that boil, flat washes, hatched shadows, ten drawings a second |
| `gloss` | lit edges that give flat shapes volume, with a soft lens fall-off |

```sh
funkbox loop render --preset liquid-disco --style papercraft
funkbox loop still  --shader shaders/plasma.frag --style print -o out/print.png
funkbox loop still  --preset liquid-disco --style all -o out/styles.png   # plain and every pack, labelled
```

The pack replaces the recipe's palette and post passes, and may set `draw_fps`; an explicit `--palette`, `--post` or
`--draw-fps` wins over the pack. The
palette only recolours shaders that use it, not image layers. Pixel sizes follow the render size, and the sidecar
records the resolved passes, so it reproduces the render by itself.

A pack is one file, `templates/styles/NAME.json`: `{"description", "palette", "post": [{"name", <param>: value}]}`, with an
optional `"draw_fps"`.
Unknown keys, passes or params, and values outside a pass's range, are errors.
