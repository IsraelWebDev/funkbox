"""Video themes: a designed page per shot (ground, photo, ornaments, type) in place of a full-bleed still with a boxed
caption. A reel asks for one with ``"theme": "<name>"``; see docs/themes.md.

A theme changes how a reel's image and colour shots and its end card are drawn. The words are still the approved copy
lines, drawn row by row and listed in the text audit.
"""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path
from typing import Callable

from funkbox.config import ROOT

from .. import captions as C
from . import collage, cover, drive, elegant, event, listing, menu, playful, proof, soft, warm
from .base import NARROWEST, PAGE, STYLE_COLOURS, STYLE_FONTS, WIDEST_PAGE, Page, Theme, page_size

THEMES: dict[str, Theme] = {
    m.THEME.name: m.THEME for m in (elegant, warm, soft, listing, drive, playful, proof, menu, event, cover, collage)
}
SONGS_DIR = ROOT / "templates" / "themes" / "music"
TONES = 3  # colour sets per theme, numbered 0..2


def register(theme: Theme) -> None:
    """Add a theme, or put it in the place of the one with its name. An app that embeds the engine calls this from a
    module named in FUNK_THEMES_MODULE (see load_app_themes)."""
    THEMES[theme.name] = theme


def load_app_themes() -> None:
    """Import the module FUNK_THEMES_MODULE names, so that it can register its themes. The variable is the operator's
    setting, never a reel's or a visitor's."""
    name = os.environ.get("FUNK_THEMES_MODULE")
    if name:
        importlib.import_module(name)


def style_errors(style) -> list[str]:
    """What is wrong with a "theme_style", before any page is drawn (readability is checked as pages are)."""
    if not isinstance(style, dict):
        return ["theme_style: give an object with background, ink, accent or font"]
    errs = []
    for key, value in style.items():
        if key in STYLE_COLOURS:
            if not (isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value)):
                errs.append(f"theme_style.{key}: give a colour as #rrggbb")
        elif key == "font":
            if value not in STYLE_FONTS:
                errs.append(f"theme_style.font: choose one of {', '.join(STYLE_FONTS)}")
        else:
            errs.append(f"theme_style.{key}: unknown; have background, ink, accent, font")
    return errs


def song(theme: str, turn: int = 0) -> Path:
    """The score of ``theme`` whose turn it is."""
    songs = THEMES[theme].songs
    return SONGS_DIR / f"{songs[turn % len(songs)]}.music.json"


def describe() -> list[str]:
    return [f"theme {t.name!r}: {t.description}" for t in THEMES.values()]


def themed(reel, shot) -> bool:
    """Whether ``shot`` is drawn as a theme page: the reel has a theme and the shot shows a still or a colour."""
    return bool(reel.theme) and shot.source.kind in ("image", "color")


def _composed(page: Page, draw: Callable) -> Page:
    draw(page)
    return page


def shot_page(reel, shot, deck, fonts: C.Fonts, resolve: Callable[[str], Path], size: tuple = PAGE) -> Page:
    """The page of a themed shot, composed at ``size`` (see page_size)."""
    lines = {}
    if shot.caption:
        lines["caption"] = shot.caption.copy_id
    if shot.tag:
        lines["tag"] = shot.tag
    if shot.before:
        lines["before_tag"] = shot.before.tag
    lines.update({f"item{n}": cid for n, cid in enumerate(shot.items)})
    page = Page(
        fonts,
        tone=reel.theme_tone,
        photo=resolve(shot.source.value) if shot.source.kind == "image" else None,
        before=resolve(shot.before.image) if shot.before else None,
        more=[resolve(image) for image in shot.more],
        lines={slot: (cid, deck.text(cid)) for slot, cid in lines.items()},
        size=size,
        style=reel.theme_style,
    )
    return _composed(page, THEMES[reel.theme].page)


def closing_page(reel, deck, fonts: C.Fonts, size: tuple = PAGE) -> Page:
    """The themed end card: its "headline" line, and "sub" and "url" when the reel gives them."""
    page = Page(
        fonts,
        tone=reel.theme_tone,
        lines={slot: (cid, deck.text(cid)) for slot, cid in reel.end_card.copy.items()},
        size=size,
        style=reel.theme_style,
    )
    return _composed(page, THEMES[reel.theme].closing)


__all__ = [
    "NARROWEST",
    "PAGE",
    "SONGS_DIR",
    "THEMES",
    "TONES",
    "WIDEST_PAGE",
    "Page",
    "Theme",
    "closing_page",
    "describe",
    "page_size",
    "shot_page",
    "song",
    "themed",
]


load_app_themes()
