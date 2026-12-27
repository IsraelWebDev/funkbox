"""What ``funkbox loop`` (cli.py) and the ``loop_*`` MCP tools (tools.py) both do: check and save a shader, draw a sheet,
check and render a loop. The front ends read their input, apply their own limits and word the result; anything that
decides pixels or a verdict belongs here, so the two cannot drift apart.

Nothing here prints. ``engine`` arguments let the MCP server reuse its engines.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

from funkbox.gl.encode import RenderResult, render_recipe
from funkbox.gl.engine import Engine
from funkbox.gl.loopcheck import LoopReport, loop_check_entry, seam_words, validate_loop
from funkbox.gl.recipe import Layer, Recipe2, Settings2, resample_params
from funkbox.gl.shader import SHADER_NAME_RE, ShaderSource
from funkbox.loops.presets import parse_palettes, parse_seeds
from funkbox.media import font

SHADER_CHECK_SIZE = 160
STATIC_HINT = "static - nothing moves. Animate with iPhase * integer or loopNoise()."


def fit_side(w: int, h: int, size: int) -> tuple[int, int]:
    """``w`` x ``h`` scaled so that its longest side is ``size``."""
    if w >= h:
        return size, max(2, round(size * h / w))
    return max(2, round(size * w / h)), size


def loop_line(rep: LoopReport) -> str:
    """The loop check's verdict and its numbers, on one line."""
    return (
        f"loop check: {'OK' if rep.ok else 'FAIL'} - {rep.reason} "
        f"(bad_px={rep.bad_pixel_frac:.4f}, seam_step={rep.seam_step:.2f}, "
        f"typical_step={rep.typical_step:.2f}); {seam_words(rep.seam_step, rep.typical_step)}"
    )


# --------------------------------------------------------------------------- #
# shaders
# --------------------------------------------------------------------------- #
@dataclass
class ShaderCheck:
    src: ShaderSource
    errors: list[dict]  # compile errors, in the source's own line numbers
    report: LoopReport | None = None  # None: not checked (it did not compile, or the check was off or skipped)

    @property
    def ok(self) -> bool:
        """It compiles, and loops if that was checked."""
        return not self.errors and (self.report is None or self.report.ok)

    @property
    def static(self) -> bool:
        return self.report is not None and self.report.reason.startswith("static")


def shader_recipe(source: str) -> Recipe2:
    """The one-layer recipe a shader is checked (and previewed) with."""
    settings = Settings2(width=SHADER_CHECK_SIZE, height=SHADER_CHECK_SIZE, seed=1)
    return Recipe2(settings=settings, palette="vapor", layers=[Layer(source=source)])


def check_shader(source: str, name: str, ctx, *, loop: bool = True) -> ShaderCheck:
    """Compile a shader on ``ctx`` and, with ``loop``, run the loop check (not on one marked ``@noloopcheck``)."""
    src = ShaderSource(source, name=name)
    res = src.compile(ctx)
    if not res.ok:
        return ShaderCheck(src, res.errors)
    rep = validate_loop(shader_recipe(source), size=SHADER_CHECK_SIZE) if loop and not src.no_loopcheck else None
    return ShaderCheck(src, [], rep)


def shader_file(folder: Path, name: str) -> Path:
    if not SHADER_NAME_RE.match(name or ""):
        raise ValueError(f"bad shader name {name!r}: use 1-40 chars of a-z 0-9 _ - (no paths, no dots)")
    return folder / f"{name}.frag"


def save_shader(path: Path, source: str) -> bool:
    """Write the shader; True when it replaced one."""
    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8", newline="\n")
    return existed


# --------------------------------------------------------------------------- #
# sheets
# --------------------------------------------------------------------------- #
def sheet_tiles(seeds: str, palettes: str | None, seed: int | None = None) -> tuple[list[int], list[str]]:
    """The seed of every tile, and its palette (an empty list on a sheet across seeds). With ``palettes`` every tile
    has one seed, ``seed`` or else the first of ``seeds``, so only the colours change."""
    seed_list = parse_seeds(seeds)
    if not palettes:
        return seed_list, []
    names = parse_palettes(palettes)
    return [seed if seed is not None else seed_list[0]] * len(names), names


def draw_sheet(
    eng: Engine,
    recipe: Recipe2 | Callable[[int], Recipe2],
    seeds: list[int],
    palettes: list[str],
    *,
    t: float = 0.25,
    cols: int = 3,
    keep_params: bool = False,
) -> Image.Image:
    """A grid of labelled stills, one per seed (or per palette, see ``sheet_tiles``), at the engine's size. ``recipe``
    may be a function of the seed, for a different look in every tile. The seed resamples each shader's @param values
    unless ``keep_params``."""
    tiles = []
    for k, s in enumerate(seeds):
        r = recipe(s) if callable(recipe) else copy.deepcopy(recipe)
        r.settings.seed = s
        if palettes:
            r.palette = palettes[k]
        if not keep_params:
            resample_params(r)
        label = f"{palettes[k]} (seed {s})" if palettes else f"seed {s}"
        tiles.append((label, r))
    return draw_labelled(eng, tiles, t=t, cols=cols)


def draw_labelled(eng: Engine, tiles: list[tuple[str, Recipe2]], *, t: float = 0.25, cols: int = 3) -> Image.Image:
    """A grid of stills, each with its label in the top left corner, at the engine's size."""
    cols = max(1, min(cols, len(tiles)))
    sheet = Image.new("RGB", (cols * eng.w, math.ceil(len(tiles) / cols) * eng.h), "#000")
    for k, (label, recipe) in enumerate(tiles):
        im = Image.fromarray(eng.render_at_t(recipe, t))
        ImageDraw.Draw(im).text(
            (8, 6), label, font=font(max(12, eng.h // 16)), fill="#ffffff", stroke_width=2, stroke_fill="#000000"
        )
        sheet.paste(im, ((k % cols) * eng.w, (k // cols) * eng.h))
    return sheet


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #
def plays_whole_track(rec: Recipe2) -> bool:
    """A whole audio track does not loop, so its loop check is skipped; a section cut by an audio loop does."""
    return bool(rec.settings.audio) and not rec.settings.audio_loop


def render_loop(
    rec: Recipe2,
    out_dir: Path,
    name: str,
    *,
    engine: Engine | None = None,
    check: bool = True,
    section: dict | None = None,
    gif: bool = False,
    **outputs,
) -> tuple[RenderResult | None, LoopReport | None]:
    """Run the loop check, then render. A loop that fails is not rendered: (None, its report). The report is None when
    the check did not run (``check=False``, or a whole audio track). ``outputs`` go to ``render_recipe``."""
    whole_track = plays_whole_track(rec)
    rep = validate_loop(rec) if check and not whole_track else None
    if rep is not None and not rep.ok:
        return None, rep
    entry = loop_check_entry(rep, "audio" if whole_track else "no_check")
    res = render_recipe(rec, out_dir, name, engine=engine, gif=gif, loop_check=entry, audio_section=section, **outputs)
    return res, rep
