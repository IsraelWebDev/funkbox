"""Video themes: a designed page per shot (ground, photo, ornaments, type) in place of a full-bleed still with a boxed
caption. A reel asks for one with ``"theme": "<name>"``; see docs/themes.md.

A theme changes how a reel's image and colour shots and its end card are drawn. The words are still the approved copy
lines, drawn row by row and listed in the text audit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from funkbox.config import ROOT

from .. import captions as C
from . import collage, cover, drive, elegant, event, listing, menu, playful, proof, soft, warm
from .base import NARROWEST, PAGE, WIDEST_PAGE, Page, Theme, page_size

THEMES: dict[str, Theme] = {
    m.THEME.name: m.THEME for m in (elegant, warm, soft, listing, drive, playful, proof, menu, event, cover, collage)
}
SONGS_DIR = ROOT / "templates" / "themes" / "music"
TONES = 3  # colour sets per theme, numbered 0..2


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
    )
    return _composed(page, THEMES[reel.theme].page)


def closing_page(reel, deck, fonts: C.Fonts, size: tuple = PAGE) -> Page:
    """The themed end card: its "headline" line, and "sub" and "url" when the reel gives them."""
    page = Page(
        fonts,
        tone=reel.theme_tone,
        lines={slot: (cid, deck.text(cid)) for slot, cid in reel.end_card.copy.items()},
        size=size,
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
