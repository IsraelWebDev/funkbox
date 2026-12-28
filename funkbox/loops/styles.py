"""Style packs: a named finish (palette + post passes) that goes over any look, shader or recipe.

A pack is ``templates/styles/<name>.json``: ``{"description", "palette", "post": [{"name", <param>: value}]}``,
and optionally ``"draw_fps"`` (hold each drawing, see Settings2). Applying one replaces the recipe's palette and post
passes and leaves its layers, text, length and motion alone, so the same picture can be restyled without editing it. The result is an ordinary recipe: the sidecar of a styled render holds
the resolved passes and reproduces it without the pack.

Pixel sizes in a pack are written for a 540 px short side and scaled to the size being rendered, so a small preview
looks like the full render.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the CLI lists the styles while it builds its parser: do not load OpenGL for that
    from funkbox.gl.recipe import Recipe2
    from funkbox.gl.shader import Param

ROOT = Path(__file__).resolve().parents[2]
STYLES_DIR = ROOT / "templates" / "styles"
REFERENCE_SIDE = 540
#: params measured in pixels (papercut and sketch scale their own distances inside the shader)
PIXEL_PARAMS = {"chroma": ("px",), "halftone": ("cell",), "relief": ("px",), "vhs": ("jitter", "bleed")}
KEYS = {"description", "palette", "post", "draw_fps"}


def list_styles() -> list[str]:
    return sorted(p.stem for p in STYLES_DIR.glob("*.json"))


@lru_cache(maxsize=None)
def _pass_params(name: str) -> dict[str, Param]:
    """A post pass's params, keyed by the name a recipe uses (uniform name without its ``u_``)."""
    from funkbox.gl.shader import post_pass

    return {p.name.removeprefix("u_"): p for p in post_pass(name).params}


def load_style(name: str) -> dict:
    """The pack ``name``, checked: known keys, palette, passes, and params inside each pass's range."""
    from funkbox.gl.recipe import PALETTES

    have = list_styles()
    if name not in have:
        raise ValueError(f"unknown style {name!r}; have {have}")
    pack = json.loads((STYLES_DIR / f"{name}.json").read_text(encoding="utf-8"))
    where = f"templates/styles/{name}.json"
    if bad := sorted(set(pack) - KEYS):
        raise ValueError(f"{where}: unknown key(s) {bad}; a style may set {sorted(KEYS)}")
    if pack.get("palette") not in PALETTES:
        raise ValueError(f"{where}: unknown palette {pack.get('palette')!r}; have {sorted(PALETTES)}")
    if not 0 <= pack.get("draw_fps", 0) <= 60:
        raise ValueError(f"{where}: draw_fps={pack['draw_fps']} is outside 0..60")
    for entry in pack.get("post", []):
        known = _pass_params(entry["name"])
        for key, value in entry.items():
            if key == "name":
                continue
            p = known.get(key)
            if p is None:
                raise ValueError(f"{where}: {entry['name']} has no param {key!r}; have {sorted(known)}")
            if not p.min <= value <= p.max:
                raise ValueError(f"{where}: {entry['name']}.{key}={value} is outside {p.min}..{p.max}")
    return pack


def _scaled(entry: dict, factor: float) -> dict:
    """Pass params with the pixel ones scaled (defaults included) and clamped to the shader's range."""
    out = {k: v for k, v in entry.items() if k != "name"}
    known = _pass_params(entry["name"])
    for key in PIXEL_PARAMS.get(entry["name"], ()):
        p = known[key]
        out[key] = round(min(max(out.get(key, p.default) * factor, p.min), p.max), 2)
    return out


def apply_style(recipe: Recipe2, name: str, size: tuple[int, int] | None = None) -> Recipe2:
    """A copy of ``recipe`` wearing the style. ``size`` is what will be rendered (default: the recipe's size)."""
    from funkbox.gl.recipe import PostPass

    pack = load_style(name)
    factor = min(size or (recipe.settings.width, recipe.settings.height)) / REFERENCE_SIDE
    out = copy.deepcopy(recipe)
    out.palette = pack["palette"]
    out.settings.draw_fps = pack.get("draw_fps", out.settings.draw_fps)
    out.post = [PostPass(e["name"], _scaled(e, factor)) for e in pack.get("post", [])]
    return out
