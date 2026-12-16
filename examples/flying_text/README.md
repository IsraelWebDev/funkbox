# Flying text, exactly as typed

Four captions, each flying in from a different edge of a 9:16 frame and settling in place. The lines are complex on
purpose: Hebrew with niqqud (`שָׁלוֹם`), right-to-left wrapping, Latin and digits in the same line. The text audit
checks every drawn string byte for byte against `copy.json`, so the motion never changes what is written.

The background is a 3-second seamless loop of the mating screw threads study from
[gokayfem/glsl-studies](https://github.com/gokayfem/glsl-studies) (MIT, Copyright (c) 2026 Gökay Aydoğan), imported
with `funkbox loop import-glsl`. Its shader is `shaders/glsl_mating_screw_threads.frag` and its licence and third-party
notices are in `shaders/licenses/glsl-studies/` (as `.txt`). `bg_loop.mp4` is the render of that loop, 1080x1920.

```bash
python -m funkbox loop render --shader shaders/glsl_mating_screw_threads.frag --width 1080 --height 1920 --seconds 3 --name bg_loop
python -m funkbox reel validate examples/flying_text/flying_text.reel.json
python -m funkbox reel render examples/flying_text/flying_text.reel.json --name flying_text --out out/flying_text --audit
```

`preview.mp4` is a downscaled copy of the full render (the render itself goes to `out/`, not committed).

| shot | copy | fly | seconds |
|---|---|---|---|
| 1 | `hook` (Hebrew with niqqud, Latin) | left | 0-3 |
| 2 | `p1` (Hebrew, two lines) | right | 3-6 |
| 3 | `p2` (Hebrew, a line with `API`) | up | 6-9 |
| 4 | `p3` (Latin and Hebrew, digits) | down | 9-12 |

The end card follows at 12-15 s. Every shot shows the same loop, which repeats for as long as it is on screen.

`caption.fly` is the option that does it (`left`, `right`, `up`, `down`) and `caption.fly_seconds` sets the slide.
See `docs/reel.md`, the caption section.

Validation warns that the Hebrew letters fall back from the caption font (Oswald) to Rubik. That is expected and the
text is drawn as typed, with the fallback named in the warning.
