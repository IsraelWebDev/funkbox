"""Still pictures from a themed reel: every themed page, the end card included, at the shapes asked for. The pages are
composed afresh for each shape, so a square is laid out as a square and not cut from the tall video."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PIL import Image

from . import render, themes

SIZES = {"story": (1080, 1920), "portrait": (1080, 1350), "square": (1080, 1080), "landscape": (1920, 1080)}
MOST, LEAST = 4096, 360  # pixels on a side


def parse_sizes(text: str) -> list[tuple[int, int]]:
    """``"square,1200x1500"`` -> [(1080, 1080), (1200, 1500)]; empty means every named size."""
    out = []
    for word in [w.strip().lower() for w in (text or "").split(",") if w.strip()] or list(SIZES):
        if word in SIZES:
            size = SIZES[word]
        else:
            w, _, h = word.partition("x")
            if not (w.isdigit() and h.isdigit()):
                raise ValueError(f"size {word!r}: give WIDTHxHEIGHT or one of {', '.join(SIZES)}")
            size = int(w), int(h)
        if not (LEAST <= min(size) and max(size) <= MOST):
            raise ValueError(f"size {word!r}: sides run from {LEAST} to {MOST} pixels")
        if not themes.NARROWEST - 0.001 <= size[0] / size[1] <= themes.WIDEST_PAGE + 0.001:
            raise ValueError(f"size {word!r}: themes are drawn for shapes from 9:16 to 16:9")
        out.append(size)
    return list(dict.fromkeys(out))


def export(plan: render.Plan, out_dir: Path, sizes: str = "") -> list[Path]:
    """Write ``<shot>-<w>x<h>.png`` for each themed shot and ``end_card-<w>x<h>.png`` into ``out_dir``. Nothing is
    written unless every page composes."""
    reel, deck = plan.reel, plan.deck
    if not reel.theme:
        raise ValueError('pictures are made from themed reels: add "theme" to the reel')
    wanted = parse_sizes(sizes)
    renderer = render.Renderer(reel, deck, plan.spans, width=270, height=480)
    try:
        fonts = renderer.fonts()
        composed = []
        for w, h in wanted:
            size = themes.page_size(w, h)
            todo = [
                (sh.id, lambda sh=sh: themes.shot_page(reel, sh, deck, fonts, renderer._res, size))
                for sh in reel.shots
                if themes.themed(reel, sh)
            ]
            if reel.end_card:
                todo.append(("end_card", lambda: themes.closing_page(reel, deck, fonts, size)))
            for name, make in todo:
                try:
                    page = make()
                except (ValueError, OSError) as e:  # CaptionFitError is a ValueError
                    raise ValueError(f"{name} at {w}x{h}: {e}") from None
                composed.append((out_dir / f"{name}-{w}x{h}.png", render._page_array(page, w, h)))
    finally:
        renderer.release()
    out_dir.mkdir(parents=True, exist_ok=True)
    for path, pixels in composed:
        Image.fromarray(pixels).save(path)
    return [path for path, _ in composed]


def parse_themes(text: str) -> list[str]:
    """``"menu,event"`` -> those two; ``"all"`` -> every theme, in the order they are listed."""
    words = list(dict.fromkeys(w.strip().lower() for w in (text or "").split(",") if w.strip()))
    if words == ["all"]:
        return list(themes.THEMES)
    unknown = [w for w in words if w not in themes.THEMES]
    if unknown or not words:
        got = f" (got {unknown[0]!r})" if unknown else ""
        raise ValueError(f"themes: give all, or some of {', '.join(themes.THEMES)}{got}")
    return words


def _in_theme(reel, shot, theme: str):
    """``reel`` and ``shot`` as ``theme`` would have them: what belongs to another theme's pages is left off."""
    photo = shot.source.kind == "image"
    rows = {"menu": 6, "event": 3}.get(theme, 0)
    return replace(reel, theme=theme), replace(
        shot,
        tag=shot.tag if photo and theme in ("proof", "cover") else None,
        before=shot.before if photo and theme == "proof" else None,
        items=shot.items[:rows],
        more=shot.more if photo and theme == "collage" else (),
    )


def theme_sheet(plan: render.Plan, out: Path, names: str = "all", sizes: str = "") -> tuple[Path, list[str]]:
    """One picture to choose a theme from: the reel's first still or colour shot drawn in each theme, with the theme's
    name under it. The reel itself needs no theme. Returns the file and a line for each theme that cannot draw the
    page (its words do not fit, say), which is then left off the sheet."""
    from funkbox.stills.sheet import contact_sheet

    reel, deck = plan.reel, plan.deck
    wanted = parse_themes(names)
    sizes_wanted = parse_sizes(sizes or "story")
    if len(sizes_wanted) != 1:
        raise ValueError("a sheet of themes takes one size")
    w, h = sizes_wanted[0]
    shot = next((sh for sh in reel.shots if sh.source.kind in ("image", "color") and sh.caption), None)
    if shot is None:
        raise ValueError("a theme draws still and colour shots that have a caption, and this reel has none")
    renderer = render.Renderer(reel, deck, plan.spans, width=270, height=480)
    made, labels, left_off = [], [], []
    try:
        for name in wanted:
            try:
                page = themes.shot_page(
                    *_in_theme(reel, shot, name), deck, renderer.fonts(), renderer._res, themes.page_size(w, h)
                )
            except (ValueError, OSError) as e:  # CaptionFitError is a ValueError
                left_off.append(f"{name}: {e}")
                continue
            made.append(Image.fromarray(render._page_array(page, w, h)))
            labels.append(name)
    finally:
        renderer.release()
    if not made:
        raise ValueError("no theme can draw this page: " + "; ".join(left_off))
    out.parent.mkdir(parents=True, exist_ok=True)
    contact_sheet(made, labels, tile=480).save(out)
    return out, left_off
