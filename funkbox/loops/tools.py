"""MCP tools of the ``loop`` area: write GLSL shaders, compose recipes, preview, sheet, render seamless loops.

Plain module-level functions (``loop_*``) plus ``register(server)``. GL work runs on the one GL thread
(``mcp_util.on_gl``). Nothing may be printed to stdout: it is the protocol.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from PIL import Image as PILImage

from funkbox import config
from funkbox.config import funk_inputs, funk_out
from funkbox.gl.context import gl_info as _gl_info
from funkbox.gl.engine import Engine
from funkbox.gl.recipe import BLEND_MODES, LAYER_TYPES, PALETTES, Recipe2, resolve_recipe
from funkbox.gl.shader import ShaderSource, post_pass, post_pass_names
from funkbox.loops import core, presets as presets_mod
from funkbox.loops.presets import LOOKS
from funkbox.loops.styles import apply_style, list_styles, load_style
from funkbox.stills.schema import PRESETS as STILL_SIZES
from funkbox.tool_options import LookName, Recipe, StillSize, StyleName
from funkbox.mcp_util import on_gl, png as _png, safe

OUT_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,60}$")
MAX_SIDE, MAX_SECONDS, MAX_FPS, MAX_TILES = 1080, 20.0, 60, 16

_ENGINES: dict[tuple[int, int], Engine] = {}


def _engine(w: int, h: int) -> Engine:  # call only on the GL thread
    w, h = w - w % 2, h - h % 2
    eng = _ENGINES.get((w, h))
    if eng is None:
        while len(_ENGINES) >= 3:
            _ENGINES.pop(next(iter(_ENGINES))).release()
        eng = _ENGINES[(w, h)] = Engine(w, h)
    return eng


def _fmt_errors(errs: list[dict], source: str | None = None) -> str:
    lines = source.splitlines() if source else []
    out = []
    for e in errs:
        ln = e["line"]
        txt = f"  line {ln}: {e['message']}" if ln else f"  {e['message']}"
        if ln and 1 <= ln <= len(lines):
            txt += f"\n      > {lines[ln - 1].strip()}"
        out.append(txt)
    return "\n".join(out)


def _parse_recipe(recipe: dict) -> Recipe2:
    if isinstance(recipe, str):
        recipe = json.loads(recipe)
    if not isinstance(recipe, dict):
        raise ValueError("recipe must be a JSON object")
    rec = Recipe2.from_dict(copy.deepcopy(recipe))
    if not rec.layers:
        raise ValueError(
            'recipe needs at least one layer, e.g. {"layers": [{"type": "shader", "shader": "shaders/plasma.frag"}]}'
        )
    return rec


def _limits(rec: Recipe2) -> None:
    st = rec.settings
    if not (16 <= st.width <= MAX_SIDE and 16 <= st.height <= MAX_SIDE):
        raise ValueError(f"width/height must be 16..{MAX_SIDE}px (got {st.width}x{st.height})")
    if not (0 < st.seconds <= MAX_SECONDS):
        raise ValueError(f"seconds must be in (0, {MAX_SECONDS:g}]")
    if not (1 <= st.fps <= MAX_FPS):
        raise ValueError(f"fps must be 1..{MAX_FPS}")


def _fit(rec: Recipe2, size: int) -> tuple[int, int]:
    size = max(32, min(int(size), MAX_SIDE))
    return core.fit_side(rec.settings.width, rec.settings.height, size)


def _summary(rec: Recipe2) -> str:
    r = resolve_recipe(rec)
    lines = [
        f"settings: {r.settings.width}x{r.settings.height} {r.settings.fps}fps "
        f"{r.settings.seconds:g}s seed={r.settings.seed}; palette={r.palette} cycles={r.cycles}"
    ]
    for i, l in enumerate(r.layers):
        what = l.shader or l.path or l.effect or "inline"
        extra = f" params={json.dumps(l.params)}" if l.params else ""
        lines.append(f"layer {i}: {l.type} {what} blend={l.blend} opacity={l.opacity:g}{extra}")
    if r.post:
        lines.append("post: " + ", ".join(json.dumps(p.to_dict()) for p in r.post))
    if r.text and r.text.text:
        lines.append(f"text: {r.text.text!r}")
    return "\n".join(lines)


def _compact(recipe: dict) -> dict:
    """A recipe dict without the inlined shader source (long) and its hash."""
    d = copy.deepcopy(recipe)
    for lay in d.get("layers", []):
        lay.pop("source", None)
        lay.pop("source_sha256", None)
    return d


def _shaders_dir() -> Path:
    return config.get().shaders_dir


def _shader_names() -> list[str]:
    return sorted(p.stem for p in _shaders_dir().glob("*.frag"))


def _shader_path(name: str) -> Path:
    return core.shader_file(_shaders_dir(), name)


MAX_BENCH_FRAMES = 300


@safe
def loop_gl_info(bench_frames: int = 0, video_seconds: float = 20.0) -> str:
    """GPU renderer/version, bundled shader names and the output folders.

    bench_frames > 0 also times that many 1080x1920 frames on this machine (like `funkbox doctor --bench`; 30 is
    plenty) and estimates how long the frames of a video of `video_seconds` take to draw here, so you can tell the
    user before a long render. Encoding and audio add to the estimate."""
    info = on_gl(_gl_info)
    text = (
        f"GL_RENDERER: {info['GL_RENDERER']}\nGL_VERSION: {info['GL_VERSION']}\n"
        f"shaders: {', '.join(_shader_names())}\n"
        f"output dir: {funk_out()}\ninputs dir (put images here): {funk_inputs()}"
    )
    if bench_frames:
        if not 1 <= bench_frames <= MAX_BENCH_FRAMES:
            raise ValueError(f"bench_frames: give 0 (no bench) or 1-{MAX_BENCH_FRAMES}")
        if not 0 < video_seconds <= 600:
            raise ValueError("video_seconds: give a length between 0 and 600 seconds")
        from funkbox.gl import bench

        res = on_gl(lambda: bench.run(frames=bench_frames))
        text += "\n" + bench.report(res, video_seconds=video_seconds)
    return text


@safe
def loop_list() -> str:
    """Everything you can use: v2 shaders with their @param ranges, post passes, blend modes,
    layer types, plus the v1 presets/effects/palettes."""
    lines = ["== v2 SHADERS (shaders/<name>.frag; params are recipe layer `params`) =="]
    for n in _shader_names():
        try:
            s = ShaderSource.from_file(_shaders_dir() / f"{n}.frag")
        except Exception as e:  # noqa: BLE001
            lines.append(f"  {n}: unreadable ({e})")
            continue
        ps = []
        for p in s.params:
            if p.type == "color":
                ps.append(f"{p.name}=color {p.default}")
            else:
                ps.append(f"{p.name}={p.type} {p.min:g}..{p.max:g} (def {p.default:g})")
        note = " [no auto loop check]" if s.no_loopcheck else ""
        lines.append(f"  {n}{note}: " + ("; ".join(ps) if ps else "no params"))
    lines.append('== POST PASSES (recipe `post`: [{"name": ..., <param>: value}]) ==')
    for name in post_pass_names():
        s = post_pass(name)
        lines.append(
            f"  {name}: "
            + ("; ".join(f"{p.name[2:]} {p.min:g}..{p.max:g} (def {p.default:g})" for p in s.params) or "no params")
        )
    lines.append(
        "== PRESETS (named looks as ready-to-use recipe layers/post; copy one into loop_preview/loop_render) =="
    )
    for k in LOOKS:
        lines.append(f"  {k}: " + json.dumps(_compact(presets_mod.PRESETS[k]), separators=(",", ":")))
    lines.append("== STYLES (`style`: a finish over any look or recipe; replaces its palette and post) ==")
    lines.extend(f"  {k}: {load_style(k)['description']}" for k in list_styles())
    lines.append("== BLEND MODES == " + ", ".join(BLEND_MODES))
    lines.append(
        "== LAYER TYPES == "
        + ", ".join(LAYER_TYPES)
        + "  (shader: shader|source; image: path, fit cover|contain|stretch, uv_warp; "
        'v1: effect (legacy, becomes a shader layer); all: blend, opacity; shader layers may list `channels` (image paths, or typed text {"text", "font", "size", "align"} read with textAt(iChannel1, p): x coverage, y distance to the edge) -> iChannel1..3; '
        "iChannel0 = everything below)"
    )
    lines.append("== PALETTES == " + ", ".join(PALETTES))
    lines.append(
        "== SHADER CONTRACT == uniforms iResolution iLoop iPhase iTime iFrame iSeed iChannel0..3 "
        "iAudio iBeat(beat phase, bar phase, beat index, beats per loop); helpers uv() pal() palette(x) loopNoise(p,r) snoise2/3/4 rot() wrap01() src0(p); "
        "uv().y points UP; `uniform float u_x; // @param min max default` exposes a param; "
        "ints named k_* must be integer multipliers of iPhase."
    )
    lines.append(f"inputs dir (put images here): {funk_inputs()}")
    return "\n".join(lines)


def _write_shader_gl(name: str, source: str, check: bool):
    eng = _engine(384, 384)
    res = core.check_shader(source, name, eng.ctx, loop=check)
    return res, None if res.errors else eng.render_at_t(core.shader_recipe(source), 0.25)


@safe
def loop_write_shader(name: str, source: str, check: bool = True) -> list:
    """Compile a GLSL fragment shader (no #version line; define `vec4 effect(vec2 p)` or Shadertoy
    `mainImage`), report errors in YOUR line numbers, run the seamless-loop check and return a
    preview still at t=0.25. Saved to shaders/<name>.frag only if it compiles (and, with
    check=True, loops). name: a-z 0-9 _ - up to 40 chars."""
    path = _shader_path(name)
    res, frame = on_gl(_write_shader_gl, name, source, check)
    if res.errors:
        return [f"COMPILE FAILED (line numbers are in your source):\n{_fmt_errors(res.errors, source)}\nNot saved."]
    msgs = [f"compiled OK ({res.src.style} style, {len(res.src.params)} @param)"]
    if res.report is not None:
        msgs.append(core.loop_line(res.report))
    elif res.src.no_loopcheck:
        msgs.append("loop check skipped (@noloopcheck marker): it loops only if the layers below do")
    else:
        msgs.append("loop check skipped (check=false)")
    if res.static:
        msgs.append(f"WARNING: {core.STATIC_HINT}")
    if res.ok:
        msgs.append(f"{'overwrote' if core.save_shader(path, source) else 'saved'} shaders/{name}.frag")
    else:
        msgs.append(
            "NOT saved: it does not loop. Fix it (animate with iPhase * integer, or loopNoise), "
            "or call again with check=false to save anyway."
        )
    return ["\n".join(msgs), _png(PILImage.fromarray(frame), 384)]


@safe
def loop_get_shader(name: str) -> str:
    """Return the source of shaders/<name>.frag."""
    p = _shader_path(name)
    if not p.exists():
        return f"ERROR: no shader named {name!r}. Have: {', '.join(_shader_names())}"
    return p.read_text(encoding="utf-8-sig")


def _recipe_arg(recipe: dict | None, look: str | None) -> dict:
    """The recipe a loop tool renders: the one the caller gave, or a named look. Exactly one of the two."""
    if (recipe is None) == (look is None):
        raise ValueError("give exactly one of: recipe (a JSON object) or look (one of the named looks, see loop_list)")
    return recipe if recipe is not None else presets_mod.PRESETS[look]


def _preview_gl(rec: Recipe2, t: float, w: int, h: int):
    return _engine(w, h).render_at_t(rec, t)


@safe
def loop_preview(
    recipe: Recipe | None = None,
    t: float = 0.25,
    size: int = 448,
    look: LookName | None = None,
    style: StyleName | None = None,
) -> list:
    """Render one frame of a recipe at loop position t (0..1). Recipe: {"settings"?, "palette"?
    {"name","cycles"}, "layers": [...], "post"?, "text"?} - see loop_list. Give a named look instead of a recipe
    to preview one of the looks. `style` puts a style pack (palette + post passes) over it. Fast; iterate here."""
    rec = _parse_recipe(_recipe_arg(recipe, look))
    w, h = _fit(rec, size)
    if style:
        rec = apply_style(rec, style, (w, h))
    arr = on_gl(_preview_gl, rec, float(t), w, h)
    return [_summary(rec) + f"\nt={t:g}", _png(PILImage.fromarray(arr), max(w, h))]


def _sheet_gl(rec: Recipe2, w: int, h: int, seeds: list[int], palettes: list[str], **kw):
    return core.draw_sheet(_engine(w, h), rec, seeds, palettes, **kw)


@safe
def loop_sheet(
    recipe: Recipe | None = None,
    seeds: str = "1-6",
    look: LookName | None = None,
    palettes: str | None = None,
    style: StyleName | None = None,
    t: float = 0.25,
    cols: int = 3,
    keep_params: bool = False,
) -> list:
    """Grid of stills of one recipe (or named look) across seeds (e.g. "1-6" or "3,7,12"): the seed resamples every
    shader's @param values, so this is how you pick a variation. With `palettes` ("ice,gold,sunset" or "all") the grid
    is one tile per palette at a single seed (the first of `seeds`), so only the colours change: pick the colourway
    before rendering. `style` puts a style pack over every tile (`palettes` then recolours it). `t` is the loop
    position (0..1) of every tile and `cols` the tiles per row. `keep_params` keeps the recipe's explicit params instead
    of resampling them per seed. At most 16 tiles. Returns the PNG and its saved path."""
    rec = _parse_recipe(_recipe_arg(recipe, look))
    seed_list, pal_list = core.sheet_tiles(seeds, palettes)
    if not 1 <= len(seed_list) <= MAX_TILES:
        raise ValueError(f"seeds: give between 1 and {MAX_TILES} seeds, e.g. '1-6'")
    w, h = _fit(rec, 300)
    if style:
        rec = apply_style(rec, style, (w, h))
    sheet = on_gl(_sheet_gl, rec, w, h, seed_list, pal_list, t=float(t), cols=cols, keep_params=keep_params)
    ident = json.dumps(rec.to_dict(), sort_keys=True) + seeds + (palettes or "")
    if (t, cols, keep_params) != (0.25, 3, False):  # another sheet of the same recipe: do not overwrite the first
        ident += json.dumps([t, cols, keep_params])
    key = hashlib.sha1(ident.encode()).hexdigest()[:8]
    path = funk_out() / f"sheet-{key}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
    what = f"palettes: {pal_list} (seed {seed_list[0]})" if pal_list else f"seeds: {seed_list}"
    return [f"saved {path}\n{what}", _png(sheet, 900)]


def _render_gl(rec: Recipe2, out_dir: Path, name: str, **kw):
    return core.render_loop(rec, out_dir, name, engine=_engine(rec.settings.width, rec.settings.height), **kw)


@safe
def loop_render(
    recipe: Recipe | None = None,
    name: str = "",
    gif: bool = False,
    look: LookName | None = None,
    audio_loop: bool = False,
    audio_start: float | None = None,
    audio_bars: int | None = None,
    audio_meter: int = 4,
    preview: bool = False,
    webm: bool = False,
    apng: bool = False,
    blur: int = 1,
    style: StyleName | None = None,
) -> list:
    """Render a seamless loop (MP4 + PNG poster + JSON sidecar that fully reproduces it; GIF only if
    gif=True, since it is ~10x slower than the mp4 on busy loops). Give a recipe, or a named look instead.
    Limits: <=1080px per side, <=20 s, <=60 fps. Runs the loop check first and refuses a broken loop.
    With settings.audio (a whole track) the check is skipped and the result says "loop check skipped".
    audio_loop=true makes a loop that reacts to the music and still loops: it cuts a 3-8 s section of whole bars
    from settings.audio (saved as <name>.loop.wav, crossfaded where it wraps), sets the loop's length to it and
    keeps the loop check on. audio_start (seconds) starts the section at the nearest beat and audio_bars sets its
    length; without them the section whose two ends sound most alike is chosen. audio_meter is beats per bar.
    preview=true renders a moving preview instead: 2 s, short side 448 px, 12 fps, the name gets "-preview" and the
    JSON says "preview": true. The loop check still runs. It is never the final render, and needs no audio.
    webm=true also writes a VP9 .webm and apng=true a looping, silent .apng. blur=N (1-16) averages N sub-frames per
    frame for motion blur (N times slower; the loop still wraps seamlessly); 1 is off.
    style puts a style pack (see loop_list) over the recipe or look: its palette and post passes replace theirs."""
    rec = _parse_recipe(_recipe_arg(recipe, look))
    if style and not preview:
        rec = apply_style(rec, style)
    if not name:
        name = (
            "funk-" + hashlib.sha1((json.dumps(rec.to_dict(), sort_keys=True) + (style or "")).encode()).hexdigest()[:8]
        )
    if not OUT_NAME_RE.match(name):
        raise ValueError("bad name: use 1-60 chars of A-Z a-z 0-9 _ -")
    if preview:
        from funkbox.loops.preview import apply_preview, preview_name

        if audio_loop:
            raise ValueError("preview is silent and 2 s long: drop audio_loop")
        apply_preview(rec)
        if style:  # after the preview has shrunk the size, so pixel sizes follow it
            rec = apply_style(rec, style)
        name = preview_name(name)
        if not OUT_NAME_RE.match(name):
            raise ValueError("name too long for a preview: the -preview suffix must fit in 60 chars")
    section = None
    if audio_loop:
        from funkbox.loops import audioloop

        section = audioloop.apply(rec, funk_out(), name, start=audio_start, bars=audio_bars, meter=audio_meter)
    _limits(rec)
    res, rep = on_gl(
        _render_gl,
        rec,
        funk_out(),
        name,
        section=section.to_dict() if section else None,
        gif=gif,
        preview=preview,
        webm=webm,
        apng=apng,
        blur=blur,
    )
    if res is None:
        return [f"NOT RENDERED - the loop is not seamless.\n{core.loop_line(rep)}"]
    lines = [res.timing_line(), *(f"{k}: {v}" for k, v in res.paths.items())]
    if section is not None:
        lines.append(section.line())
    if rep is not None:
        lines.append(core.loop_line(rep))
    else:
        lines.append(
            "loop check skipped: audio is set, and a whole track does not loop "
            "(audio_loop=true cuts a section that does)"
        )
    return ["\n".join(lines), _png(PILImage.open(res.paths["png"]))]


@safe
def loop_still(
    recipe_or_shader: str | Recipe | None = None,
    t: float = 0.25,
    preset: StillSize = "square",
    name: str = "",
    look: LookName | None = None,
    style: StyleName | None = None,
) -> list:
    """One frame of a recipe (JSON object or .json path), a named look, or a shader (.frag path or GLSL source with
    `vec4 effect(vec2 p)`) at time t (0..1 of the loop), as a PNG poster background in <out>/stills/.
    ``preset`` is the canvas size (square, story, landscape ...), not the look. ``style`` puts a style pack over a
    look or a recipe object."""
    from funkbox.stills import api

    if look is not None and recipe_or_shader is not None:
        raise ValueError("give exactly one of: recipe_or_shader or look")
    if look is None and recipe_or_shader is None:
        raise ValueError("give a recipe, a shader, or a look")
    source = _recipe_arg(None, look) if look is not None else recipe_or_shader
    if style:
        if not isinstance(source, dict):
            raise ValueError("style needs a look or a recipe object, not a path or shader source")
        source = apply_style(_parse_recipe(source), style, STILL_SIZES[preset]).to_dict()
    paths, r = on_gl(api.funk_still, source, t, preset, name)
    lines = [api.describe(r)] + [f"{k}: {v}" for k, v in paths.items()]
    return ["\n".join(lines), _png(r.pil, 1000)]


TOOLS = [loop_gl_info, loop_list, loop_write_shader, loop_get_shader, loop_preview, loop_sheet, loop_render, loop_still]


def register(server) -> None:
    for fn in TOOLS:
        server.tool(name=fn.__name__)(fn)
