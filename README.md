# funkbox

Funky seamless loops, posters, AI-generated scenes and short vertical product ads, made on your own computer and
driven by Claude over MCP or from the command line. Free, MIT-licensed, local: no cloud, no accounts, no credits,
and no NVIDIA GPU required.

> **Prefer not to install anything?** A hosted version runs in the browser at
> **[funkbox.israelwebdev.com](https://funkbox.israelwebdev.com/)** (account and credits; see [Hosted version](#hosted-version)).

- **Loops:** GPU shader loops from a photo, a logo or a named preset, machine-checked to be seamless.
- **Ads:** a product photo, a logo and music become a 9:16 or 16:9 ad whose captions and voiceover match the wording you approved, byte for byte.
- **Posters and images:** layered posters with exact text, palette variations, many sizes, SVG/PDF and GIMP layers; FastSD text-to-image on an Intel iGPU or the CPU.
- **Video and music:** scene cuts, trims, subtitles, a shared reel timeline, and short scores from sampled instruments.

<table><tr>
<td width="25%"><img src="docs/gallery/ad.gif" alt="The GLOWMOP demo ad"></td>
<td width="25%"><img src="docs/gallery/disco-cat.gif" alt="Disco cat loop"></td>
<td width="25%"><img src="docs/gallery/liquid-disco.gif" alt="liquid-disco preset loop"></td>
<td width="25%"><img src="docs/gallery/party-poster.gif" alt="party-poster preset loop"></td>
</tr></table>

*Everything on this page was rendered locally: the ad on an Intel Iris Xe laptop, the loops on a CPU-only Linux box.*

## Quickstart

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/IsraelWebDev/funkbox funkbox
cd funkbox
python install.py --with reel --register desktop --shortcuts   # Windows: py -3 install.py ...
```

- **Claude Desktop:** quit it before `--register desktop` and start it again afterwards.
- **More parts:** add `fastsd,gimp` to `--with` for image generation and GIMP, and `transcribe` for speech to text.
- **Other flags:** `--register code` connects Claude Code instead; `--dry-run` prints the plan without changing
  anything; `--unregister` removes funkbox's entries again.
- **Without Claude:** `python -m funkbox loop render --preset liquid-disco --text FUNK`, or `python -m funkbox --help`
  (`python funkbox.py ...` from a checkout). Upgrading from v3? See [docs/migration-v4.md](docs/migration-v4.md).
- **Claude Code plugin** (needs `uv`; the reel models and FastSD still come from `install.py`):
  `/plugin marketplace add IsraelWebDev/funkbox`, then `/plugin install funkbox@funkbox`.
- **For AI agents:** see [AGENTS.md](AGENTS.md) (install, verify and uninstall steps for Windows, macOS and Linux)
  and [skills/funk-studio/SKILL.md](skills/funk-studio/SKILL.md) (how to drive the tools).

`python -m funkbox doctor` prints the resolved settings and what was found (GL, ffmpeg, models, apps). Add `--bench`
to time a few 1080x1920 frames and estimate how long a 20-second vertical Short takes on this machine
(`--bench-seconds 45` for a 45-second one). From Claude, `loop_gl_info` with `bench_frames=30` runs the same bench.

## Features, with real examples

Once funkbox is connected, you talk to Claude in plain words. Each example shows the kind of prompt that produces
it and the files that hold the exact result.

### A seamless loop from a photo

> Make a 4-second seamless loop of examples/cat.png: put the cat on a vapor-coloured warp background, add a
> soft feedback echo and some blobs, wobble the words "DISCO CAT" over it, then finish with chromatic aberration,
> a vignette and film grain. Show me a preview frame before rendering.

Recipe: [`examples/disco_cat.json`](examples/disco_cat.json). Claude previews a frame (`loop_preview`), renders
(`loop_render`), and every loop is checked automatically so the last frame flows into the first.

### A loop from a named look

> Show me the loop presets, then render liquid-disco with the word FUNK, and a party-poster one with seed 5.
> Square, 4 seconds.

Twelve presets ship (`python -m funkbox loop list`). Ask for tweaks in words ("more kaleidoscope", "toxic
palette", "less grain") and Claude turns them into overrides like `kaleido=8 palette=toxic`. `loop render --blur N`
adds motion blur (N sub-frames per frame, N times slower), and `--webm` / `--apng` also write a VP9 `.webm` and a
looping `.apng` next to the mp4.

### Photos from a description (FastSD, on the iGPU)

![Six FastSD scenes](docs/gallery/fastsd-scenes.jpg)

> Start the image generator. Then generate square photorealistic scenes for a carpet-cleaner ad, no text or
> logos: an extreme macro of beige wool carpet fibers, a bright modern living room with beige carpet, a red
> carpet extractor on the carpet, a cleaner in a maroon polo working with a wand, a coffee stain close-up, and a
> golden retriever lying on clean carpet. Two seeds each, then upscale the best ones 2x.

These are the six used in the demo ad (prompts in [`examples/mimic/README.md`](examples/mimic/README.md)). Once
the model is warm, SD-Turbo makes a 512x512 image in seconds on an Intel iGPU (the first run at a new size compiles
for a few minutes). `image_restyle` re-renders a picture in a new style; `image_edit` handles crops, adjustments
and text without AI.

### A poster with exact text, in four colourways

![Four palette variations of the GLOWMOP poster](docs/gallery/poster-variations.jpg)

> Make an Instagram portrait poster for the GLOWMOP bottle in examples/stills: a flowing shader background, the
> bottle with a glow behind it, the headline and claim from the copy deck. Then give me four versions with the
> vapor, sunset, toxic and ice palettes side by side, and export my favourite as layers for GIMP.

Poster: [`examples/stills/glowmop_poster.poster.json`](examples/stills/glowmop_poster.poster.json). Every word comes
from the copy deck, so variations never misspell anything. `poster_export_ora` writes an OpenRaster file whose
layers open separately in GIMP.

### The demo ad, start to finish

[`examples/mimic/`](examples/mimic/) is a 23-second vertical (1080x1920) ad for **GLOWMOP**, a fictional carpet
shampoo. Watch [preview.mp4](examples/mimic/preview.mp4) (with sound) or the [storyboard](docs/mimic-storyboard.png).
It has 12 cuts snapped to a 110 BPM beat, red-box captions that type on, the product composited into three shots
with a contact shadow, and a voiceover that ducks the music. The scenes are the FastSD images above, the bottle is
drawn by code (so its label is exact), the music is synthesized, and the voice is local text-to-speech (Kokoro by
default, Piper as the fallback). Rendering took about 3.5 minutes on an Intel Iris Xe laptop.

> **1.** Start a new ad project called GLOWMOP. I'll drop the product shot, the logo and a music track in the inbox. \
> **2.** (files dropped) Ingest them, cut out the product, and pick brand colours from the logo. \
> **3.** Propose copy for a 20-second ad: a hook, "Meet GLOWMOP Deep Clean", one line about deep stains, one
> about being safe for wool, kids and paws, and an end card. Voiceover on every caption. \
> **4.** Change the hook to "LOOK CLOSER. SEE WHAT'S HIDING?" and approve. \
> **5.** Build a fast shot list with red-box captions using my scenes, and show me the storyboard. \
> **6.** Render it.

Claude can only *propose* wording. The approved lines are locked by a hash, and the renderer refuses anything that
changed since you approved it. The [demo's README](examples/mimic/README.md) lists where every asset came from and
what the engine can't do yet (real motion of people needs an NVIDIA GPU; drop in clips from any video generator).

### What is in the box

One package (`funkbox/`), one command line (`python -m funkbox`) and one MCP server (`funkbox`, 60 tools).

| area | what | command / tools |
|---|---|---|
| loops | GPU shader engine: GLSL layers, recipes, post passes, audio reactivity, tiling, a machine check that every loop is seamless, twelve preset looks, motion blur, and mp4/GIF/WebM/APNG output | `funkbox loop ...`, `loop_*` |
| reel + projects | a JSON shot list plus an approved copy deck become a 9:16 and/or 16:9 ad (parallax shots, screen recordings with push-ins and speed ramps, captions, end card, cuts on a beat grid, local voiceover, text audit), N variants with a contact sheet, and an FCPXML + .srt export of the cut (`reel export-timeline`). Projects add inbox ingest, product cut-out, brand colours, copy approval with a hash lock, and an automatic shot list | `funkbox reel ...`, `funkbox project ...`, `reel_*`, `project_*` |
| posters + images | layered posters and photo edits with exact text: shapes, SVG import, clipping, letter spacing, styled runs, text on any path; variations, one design in many sizes, animated posters (MP4), SVG/PDF export, OpenRaster for GIMP, scoring against a reference, tracing a logo into vectors; FastSD text-to-image, img2img and upscale | `funkbox poster ...`, `funkbox image ...`, `poster_*`, `image_*` |
| video | look inside a video, find its cuts (with reel-ready trims), trim it, burn in exact subtitles; a drag-and-drop timeline for reels that you and Claude edit together | `funkbox video ...`, `funkbox reel timeline`, `video_*`, `reel_timeline` |
| music | short scores played by sampled General MIDI instruments (a numpy SoundFont player), usable as a reel's music with its beat grid | `funkbox music ...`, `music_render` |
| apps | on-demand FastSD CPU image model and a GIMP 3 MCP bridge | `funkbox apps ...`, `apps_*`, `install.py --with fastsd,gimp` |

**Neural cut-out (opt-in).** Product cut-outs need a plain background by default. For a photo on a table or a busy
wall, `funkbox reel cutout photo.jpg -o out.png --neural` (or the `remove_background` edit with `"neural": true`)
finds the subject with the small u2netp model, installed by `funkbox reel setup-models --only u2netp`. Edges are
soft on large photos; see [docs/stills.md](docs/stills.md) for its limits.

## Hosted version

[funkbox.israelwebdev.com](https://funkbox.israelwebdev.com/) is a commercial hosted service for people who would
rather work in a browser than install anything. Its page lists pictures from a description and picture edits,
posters in square or story size, short videos, vertical reels from your clips with captions from lines you approve, text cards, short music as a WAV file, stock photos with the photographer's credit, and some
free chat tools for videos and pictures (trim, captions, scenes, upscale, SVG, brand colours, compare). The chat
shows a plan and its cost first, and nothing is charged until you approve it. It needs an account and runs on
credits; new accounts get free starting credits. See the site for current plans and pricing.

The hosted service is separate from this repository: the local tool stays free, MIT-licensed and account-free, and
the two do not offer the same feature list.

## Hardware

- **Graphics:** any machine with OpenGL 3.3 works, including Intel integrated graphics. Headless boxes can use
  software rendering (Mesa llvmpipe). funkbox tries the GPU first and falls back to software OpenGL on its own
  (one notice on stderr, slower renders); `FUNK_GL_BACKEND=egl|default|software` forces an order.
- **No GL at all?** On Linux, `python -m funkbox doctor` probes each backend and prints the install command for
  your distribution (apt, dnf, pacman, apk or zypper). Software OpenGL needs Mesa's EGL/GL libraries installed.
- **Depth estimation and the neural cut-out:** run on the CPU (ONNX).
- **FastSD:** runs on an Intel iGPU through OpenVINO, or on the CPU. About 4 GB of free RAM is enough.

## Tests

```bash
pip install -r requirements.txt pytest
FUNK_GL_BACKEND=egl pytest -q        # leave the variable out when a GPU driver is present
```

CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) runs the full suite on Linux with software OpenGL,
plus `ruff check .` and `ruff format --check .`.

## Documentation

- [docs/loops.md](docs/loops.md): loops, shader contract, recipes, presets, adding an effect
- [docs/reel.md](docs/reel.md): the ad engine, the projects flow, the copy lock, FCPXML export
- [docs/themes.md](docs/themes.md): eleven ready-made video looks (food, beauty, listings, fitness, menus, events and more)
- [docs/stills.md](docs/stills.md): posters, edits, typography, variations, sizes, motion, SVG/PDF, OpenRaster, tracing
- [docs/music.md](docs/music.md): scores, instruments, music for reels, and music variety
- [docs/video.md](docs/video.md): video files: info, scene cuts, trims, subtitles
- [docs/studio.md](docs/studio.md): FastSD images and GIMP on demand
- [docs/catalog.json](docs/catalog.json): every MCP tool and its input schema, generated by `python -m funkbox catalog`
- [docs/migration-v4.md](docs/migration-v4.md): old scripts and tool names to the new ones
- [AGENTS.md](AGENTS.md): installation for agents and humans
- [promo/](promo/README.md): how funkbox promotes itself with a daily Short made by funkbox
- [docs/history/](docs/history/): release notes ([4.6](docs/history/RELEASE-v4.6.md), [4.5](docs/history/RELEASE-v4.5.md), [4.4](docs/history/RELEASE-v4.4.md), [4.2](docs/history/RELEASE-v4.2.md)), plans and build reports
- [PRIVACY.md](PRIVACY.md): what funkbox reads, writes and sends (nothing)
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md): licences of everything funkbox uses or downloads

## Contributing

Issues and pull requests are welcome. Before opening a PR, run the tests above and `ruff check .`. If you add or
change an MCP tool, regenerate the catalog with `python -m funkbox catalog` (`--check` verifies it) and update the
tool count in this README and `llms.txt`.

## License

MIT, see [LICENSE](LICENSE). Optional components keep their own licences (GPL-3.0 for piper-tts, espeak-ng used by
kokoro-onnx, and gimp-mcp, which are installed on request and not bundled). FastSD images are covered by the
Stability AI Community License (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
