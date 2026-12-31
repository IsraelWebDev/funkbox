"""The "proof" (before and after) theme, for cleaning, gardens, detailing, renovation and the like. A shot says which
photo came first with "theme_before", and the tags on the photos ("Before", "After") are approved copy lines like any
other: nothing is called a before or an after that was not written so."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import MIN_PX, PAGE, SANS, Page, Theme, block, closing_words, opened, resized, rounded, rule

WHITE, INK = (250, 250, 249), (30, 33, 36)
ACCENTS = ((18, 122, 96), (28, 92, 180), (172, 74, 32))  # taking turns from video to video


def _shown(pg: Page, photo, box: tuple, slot: str, fill) -> None:
    """The photo whole within ``box``, the line of ``slot`` (when there is one) as a tag on its top left corner."""
    left, top, right, bottom = box
    front = resized(photo, right - left, bottom - top)
    at = ((left + right - front.width) // 2, (top + bottom - front.height) // 2)
    rounded(pg.art, front, at, 24)
    if slot not in pg.lines:
        return
    text = pg.text(slot)
    font = pg.face(SANS, MIN_PX, text)
    x, y, wide = max(left, at[0]) + 20, at[1] + 20, font.getlength(text) + 64
    if x + wide > PAGE[0] - 20:
        x = max(20, PAGE[0] - 20 - wide)
    if wide > PAGE[0] - 40:
        raise ValueError(f"copy {pg.lines[slot][0]!r}: a photo tag must be short; this one is wider than the page")
    ImageDraw.Draw(pg.art).rounded_rectangle((x, y, x + wide, y + 96), 48, fill=fill)
    ImageDraw.Draw(pg.ink).text((x + 32, y + 48), pg.shown(text), font=font, fill=(255, 255, 255, 255), anchor="lm")
    pg.wrote(slot, [(0, len(text))])


def page(pg: Page) -> None:
    accent = ACCENTS[pg.tone]
    pg.art = Image.new("RGB", PAGE, WHITE)
    height, put = block(pg, "caption", 66 if pg.photo else 90, font=SANS, under=120, rows=3 if pg.photo else 5)
    if pg.photo is None:
        put(pg.art, 920 - height / 2, INK, accent, rule(70, 8))
        return
    bottom = int(1480 - height - 50) if height else 1420
    if pg.before:
        middle = 170 + (bottom - 170) * 0.42  # the after is the larger of the two
        _shown(pg, opened(pg.before), (60, 170, 1020, int(middle) - 10), "before_tag", INK)
        _shown(pg, opened(pg.photo), (40, int(middle) + 10, 1040, bottom), "tag", accent)
    else:
        _shown(pg, opened(pg.photo), (40, 170, 1040, bottom), "tag", accent)
    put(pg.art, 1480 - height, INK, accent, rule(70, 8))


def closing(pg: Page) -> None:
    accent = ACCENTS[pg.tone]
    pg.art = Image.new("RGB", PAGE, WHITE)
    closing_words(pg, pg.art, INK, accent, font=SANS, size=92, mark=rule(70, 8), address_ink=accent)


THEME = Theme(
    "proof",
    page,
    closing,
    songs=("proof-steady", "proof-bright"),
    transitions=("push",),
    zoom=(1.0, 1.02),
    description="before and after: cleaning, gardens, detailing, renovation",
)
