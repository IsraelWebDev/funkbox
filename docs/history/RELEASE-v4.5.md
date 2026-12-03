# funkbox 4.5.0

Everything since 4.4.0, including 4.4.1 (the beat-grid phase fix, which was bumped on main but never tagged). About 180
non-merge commits. The full test suite collects 1,628 tests.

## Loops
- **Motion blur**: `loop render --blur N` (1 to 16 sub-frames, default off). It averages sub-frames across a half-frame
  shutter. Loop time wraps, so the seam stays seamless. It costs N times the render time.
- **Extra containers**: `--webm` (VP9, Opus if there is audio) and `--apng` (looping, silent). Both are made from the MP4 pass.
- **Targets**: `--target canvas` (9:16, 720 to 1080 px, 3 to 8 s, MP4, a Spotify Canvas loop) and `--target square` (1:1).
- **Fit check**: `funkbox loop fits` checks a finished video file against a target and its seam.
- **Quality**: `funkbox loop rig` for a quality rig; a 2-second moving preview; three new looks gated by the loop check;
  a liquid-metal look; an audio-loop mode (a loop that reacts to music and still loops); an iBeat beat grid in the shader.

## Stills and posters
- **Neural cut-out (opt-in)**: `remove_background {"neural": true}` and `funkbox reel cutout --neural`, using the small
  u2netp model (Apache-2.0, 4.5 MB). It needs no plain background. Install it with
  `funkbox reel setup-models --only u2netp`. Best on photos with a clear main subject; on a plain texture or an empty
  room it keeps almost nothing.
- **Inpaint**: an `inpaint` op for `image_edit` (LaMa, masked fill), with MobileSAM click-to-mask (`point` option).
- **Layers**: layer masks (a layer's alpha can come from an image), bevel and typed-text masks, `poster render --layers`,
  and `reel still --ora` writing one layer per visible element.
- **Overlays**: depth and shadow options; annotation layers (arrows, dashed guides, X and check stickers); callout tags.
- **Transparent generate**: `image_generate` can cut the subject out to `<name>-cutout.png`.
- **Compositor**: an engine entry point that takes bytes in and bytes out for the product compositor.

## Reels
- **Timeline export**: `reel export-timeline` writes the cut as FCPXML 1.10 plus an `.srt` of the approved captions.
- **Beat audit**: every cut's distance from the beat, saved as `<name>.beat_audit.json`.
- **Storyboard**: `--format all` draws every declared format on one sheet, a row each.
- **Captions and text**: `.srt` from `reel render --audit`; a ring text placement for round badges; a smaller label style
  for banners and footers; word highlight pills; callout tags; typewriter fixes; subtitles kept off faces.
- **Shots**: `bars:N` for shot durations and grid stagger; a text mask that comes from a copy line; an end-card banner template.
- **Variants**: music sets in variants with loudness per rendered variant; the folder is locked during a run.
- **Activity**: `reel activity` finds where a screen recording changes, as a frame rect to push in on.

## Video
- **Speech to text**: `video transcribe` (large-v3 for Hebrew by default), with filler words kept for the cut plan.
- **Cut plan**: `video_edit` renders a cut list into one graded 9:16 video, with grade and frame presets, a preview mode
  and stabilisation on by default. Cuts are proposed for approval: pauses, repeated takes, and filler words (um, uh,
  and Hebrew fillers). Filler cuts run past the word's end.
- **Highlights and sheets**: `video_highlights` proposes moments by motion; `video contact sheet` lists frames every N seconds with times.
- **Acceptance report**: `video` acceptance report for rendered output.
- **Import**: `video_import` copies a clip folder into the inputs folder.

## Music and audio
- **Beat grid**: the phase now comes from a low-band envelope (under about 150 Hz), with a full-band fallback. Tempo is unchanged. (4.4.1)
- **Music variety**: MV-2 and MV-3 (loudness per variant, music in reel variants).
- **Voice**: an opt-in Kokoro voice without a GPL package (gruut). The default stays espeak. `num2words` (LGPL) is approved.
- **Sampled GM**: a tests-only licence file check and a sampled GM instrument.

## Stock and sourcing
- `image_find` looks at stock photos first and records a licence for each picture. Pixabay is a source; Unsplash and
  Pixabay copies are removed after 24 hours.

## Install, diagnostics and docs
- `install.py --with transcribe`. The reel step downloads the depth, voice, inpaint, click-to-mask and neural cut-out models (about 775 MB).
- `funkbox doctor --bench` times the machine's frames and estimates a Short's render; `doctor --bench-seconds`.
- `funkbox doctor` falls back to software OpenGL with a distro install hint.
- THIRD_PARTY_NOTICES lists LaMa, MobileSAM and u2netp with their licences.
- README rewritten: standard structure, current features, a hosted-version section (account and credits, local tool
  unchanged). The "proposed, not live" section is removed.
- The generated tool catalog (`docs/catalog.json`) is regenerated for the new arguments.

## Development
- **Lint**: Ruff 0.17.3 is the formatter and linter, enforced in CI. The repo was formatted in a single commit.
- **Simplify pass**: music, studio, promo, examples, install, stills, reel, gl, loops and video modules (no behaviour
  change), plus five bug fixes from that pass.
- **Promo**: a daily runner setup script, a daily product PR, and a voiceover that can be heard back before review.

## Known issues
- The `opaque_frame` text audit does not yet track the `pop` caption fade.
- The neural cut-out's soft edges come from the model's 320 px input; large photos show it.
- The u2netp weight licence is declared as Apache-2.0 on the model card and matches rembg's copy; it was not re-verified at the upstream source.
