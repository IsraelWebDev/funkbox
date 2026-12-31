"""The "drive" theme, for gyms, sport and coaching: the photo whole over a darkened blur of itself, and large condensed
type under it. It cuts, flashes and punches in."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import Page, Theme, block, closing_words, filling, opened

CONDENSED = "Oswald-SemiBold.ttf"
BLACK, WHITE = (14, 15, 16), (246, 247, 244)
ACCENTS = ((200, 245, 60), (255, 92, 40), (60, 220, 255))  # lime, orange, ice: taking turns from video to video
SLANT = 90  # how far the slab's edge climbs across the page


def _slab(made, pg: Page, at: int, slab, accent) -> None:
    """The black slab the words stand on, its slanted edge starting at ``at`` (from the left side on a wide page)."""
    draw = ImageDraw.Draw(made)
    if pg.wide:
        draw.polygon([(at + SLANT, 0), (pg.w, 0), (pg.w, pg.h), (at, pg.h)], fill=slab)
        draw.polygon([(at + SLANT - 26, 0), (at + SLANT, 0), (at, pg.h), (at - 26, pg.h)], fill=accent)
    else:
        draw.polygon([(0, at + SLANT), (pg.w, at), (pg.w, pg.h), (0, pg.h)], fill=slab)
        draw.polygon([(0, at + SLANT - 26), (pg.w, at - 26), (pg.w, at), (0, at + SLANT)], fill=accent)


def page(pg: Page) -> None:
    slab, ink, accent = pg.colours(BLACK, WHITE, ACCENTS[pg.tone])
    photo = pg.photo
    edge = round(pg.w * 0.56) + SLANT + 40 if photo and pg.wide else 80
    height, put = block(
        pg,
        "caption",
        130 if photo else 170,
        font=CONDENSED,
        price_font=CONDENSED,
        price_size=96,
        under=150,
        foot=60,
        rows=4 if photo else 5,
        widest=min(920, pg.w - edge - 60),
        left=edge,
        spacing=2,
        tall=(pg.room + 60) if photo else None,
    )

    def bar(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((edge, y, edge + 190, y + 14), fill=colour)

    if photo is None:
        pg.art = Image.new("RGB", pg.size, slab)
        put(pg.art, pg.h * 0.47 - height / 2, ink, accent, bar)
        return
    held = opened(photo, slab)
    pg.art = made = Image.new("RGB", pg.size, slab)
    if pg.wide:
        split = round(pg.w * 0.56)
        made.paste(filling(held, (0, 0, split + SLANT, pg.h)), (0, 0))
        _slab(made, pg, split, slab, accent)
        put(made, (pg.h - height) / 2, ink, accent, bar)
    else:
        top = pg.bottom - height
        split = round(top) - 60 - SLANT
        made.paste(filling(held, (0, 0, pg.w, split + SLANT)), (0, 0))
        _slab(made, pg, split, slab, accent)
        put(made, top, ink, accent, bar)


def closing(pg: Page) -> None:
    slab, ink, accent = pg.colours(BLACK, WHITE, ACCENTS[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, slab)
    draw = ImageDraw.Draw(made)
    draw.polygon([(0, pg.h - 150), (pg.w, pg.h - 150 - SLANT), (pg.w, pg.h - 60 - SLANT), (0, pg.h - 60)], fill=accent)
    closing_words(
        pg,
        made,
        ink,
        accent,
        font=CONDENSED,
        size=170,
        left=80,
        widest=min(920, pg.w - 160),
        address_ink=accent,
        mark=lambda made, draw, middle, y, colour: draw.rectangle((80, y, 310, y + 16), fill=colour),
    )


THEME = Theme(
    "drive",
    page,
    closing,
    songs=("drive-pulse", "drive-lift"),
    transitions=("cut", "flash", "zoom-punch"),
    zoom=(1.0, 1.08),
    description="gyms, sport, fitness classes, coaching and training",
)
