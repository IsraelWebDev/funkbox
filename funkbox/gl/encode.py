"""High-level render_recipe(): a recipe in, a seamless loop (mp4 / gif / webm / apng / png / json sidecar) out."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import numpy as np

from funkbox.config import resolve_path
from funkbox.media import encode

from .engine import Engine
from .recipe import Recipe2, save_recipe


MAX_BLUR = 16
SHUTTER = 0.5  # fraction of one frame interval the virtual shutter stays open (a 180 degree shutter)


def blurred_frame(eng: Engine, rec: Recipe2, i: int, n: int, blur: int) -> np.ndarray:
    """Frame ``i`` of ``n`` as the mean of ``blur`` sub-frames spread across the shutter, centred on the frame.
    Loop time wraps (t mod 1), so frames 0 and n-1 blur across the seam and the loop stays seamless."""
    if blur <= 1 or rec.settings.drawings < rec.settings.frames:  # a held drawing does not smear into the next
        return eng.render(rec, i)
    acc = np.zeros((eng.h, eng.w, 3), np.float32)
    for j in range(blur):
        t = ((i + (((j + 0.5) / blur) - 0.5) * SHUTTER) / n) % 1.0
        acc += eng.render_at_t(rec, t)
    return np.clip(acc / blur + 0.5, 0, 255).astype(np.uint8)


@dataclass
class RenderResult:
    paths: dict[str, str]
    frames: int
    width: int
    height: int
    seconds: float  # wall time spent rendering+encoding
    recipe: Recipe2 = field(repr=False, default=None)  # type: ignore[assignment]

    @property
    def fps(self) -> float:
        return self.frames / self.seconds if self.seconds > 0 else float("inf")

    def timing_line(self) -> str:
        return f"{self.frames} frames {self.width}x{self.height} in {self.seconds:.1f}s ({self.fps:.1f} fps)"


def render_recipe(
    recipe: Recipe2,
    out_dir: str | Path,
    name: str,
    mp4: bool = True,
    gif: bool = True,
    png: bool = True,
    gif_width: int = 400,
    engine: Engine | None = None,
    loop_check: dict | None = None,
    audio_section: dict | None = None,
    preview: bool = False,
    webm: bool = False,
    apng: bool = False,
    blur: int = 1,
) -> RenderResult:
    """Render the whole loop to out_dir/name.{mp4,gif,png,json}. The JSON sidecar is a v2 recipe
    with inline shader source, so it reproduces the render by itself. ``loop_check`` (see
    ``loopcheck.loop_check_entry``) is recorded in it as "loop_check" when given, and ``audio_section`` (where an
    audio loop was cut from, ``audioloop.Section.to_dict``) as "audio_section". ``preview=True`` marks the sidecar ``"preview": true`` (a moving preview). ``blur`` > 1 renders that many sub-frames per
    frame and averages them (motion blur; costs ``blur`` times the render time, 1 to 16). ``webm`` / ``apng`` add those files."""
    if not 1 <= blur <= MAX_BLUR:
        raise ValueError(f"blur must be between 1 and {MAX_BLUR} sub-frames, got {blur}")
    rec = copy.deepcopy(recipe)
    st = rec.settings
    st.width -= st.width % 2
    st.height -= st.height % 2
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / name
    t0 = time.perf_counter()
    own = engine is None
    eng = engine or Engine(st.width, st.height)
    try:
        eng.prepare(rec)  # fail fast on compile errors before ffmpeg starts
        n = st.frames

        def gen() -> Iterator[np.ndarray]:
            for i in range(n):
                yield blurred_frame(eng, rec, i, n, blur)

        audio = resolve_path(st.audio, rec.base_dir) if st.audio else None
        paths = encode(
            gen(),
            eng.w,
            eng.h,
            st.fps,
            base,
            mp4=mp4,
            gif=gif,
            gif_width=gif_width,
            poster=png,
            audio=audio,
            webm=webm,
            apng=apng,
        )
    finally:
        if own:
            eng.release()
    dt = time.perf_counter() - t0
    paths["json"] = f"{base}.json"
    resolved = save_recipe(
        rec, f"{base}.json", outputs=paths, loop_check=loop_check, audio_section=audio_section, preview=preview
    )
    return RenderResult(paths, n, eng.w if own else st.width, eng.h if own else st.height, dt, resolved)
