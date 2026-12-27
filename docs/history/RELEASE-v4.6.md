# funkbox 4.6.0

Everything since 4.5.0.

## Loops
- **Style packs**: `--style papercraft|print|tape|gloss`, a finish (palette and post passes) over any look, shader or recipe.
- **New post passes**: `relief` (volume for flat pictures), `vhs` (tape wobble, colour bleed, tracking band), `papercut`.
- **Import**: `loop import-glsl` turns a numbered shader-collection study into a loop, keeping its licence.
- **Long videos**: `loop extend` repeats a seamless loop without re-encoding, with `--bitrate` and a size estimate.
- **Web**: `loop export-html` plays a shader loop live (WebGL2).
- **Seams and targets**: `seam_ratio` in `loop check` and `loop fits`; `signage` and `signage-portrait` targets.
- **Colourways**: `loop sheet --palettes`, one tile per palette.

## Reels
- **Countdown shot**: one number per beat, each in the text audit.
- **Captions and callouts**: `caption.fly`; a callout's leader line can follow a moving part.
- **Footage**: `"focus": "auto"` cropping, `source.hide`, `reel activity --windows` and `--idle` (with `--shots`).
- **Delivery**: a 3x4 format, `reel render --compare`, a sources ledger, and pushes and crops as keyframes in the timeline export.
- **Voices**: hear one copy line in several local voices before rendering.

## Posters, pictures, video, music
- 5x7, 4x6 and A6 print presets; PDF pages at real print size (`export.pdf_dpi`); a 3:4 `insta-grid` canvas.
- `poster animate --svg` writes an animated SVG.
- A generated picture saves its recipe, and `--recipe` redraws it.
- `video transcribe --script` lists where speech and script differ.
- `funkbox music notes` lists what a score plays, as JSON or GLSL.

## Promo
- New looks and real songs each day, checks against repeats, optional Instagram Reels through Buffer (off by default).

## Fixed
- A callout that never draws now fails the text audit.
- A missing brand font with a countdown is a listed error, not a crash. Countdown `every` accepts `bars:N`.
- A silent or very short music track no longer fails a reel that does not snap cuts to beats.

## Changed behaviour
- MCP `loop_render` runs its loop check at 192 px, as the CLI does.
- `loop write-shader` and `import-glsl` print the check's numbers and warn when nothing moves.
- A non-numeric `--seeds` exits 2.

## Internals
- CLI startup no longer imports `mcp` or OpenGL.
- `auto_reel` and `Renderer` are split into smaller parts; the CLI and MCP loop tools share one core.
- The reel variant tests run in about 2 minutes instead of 12.
