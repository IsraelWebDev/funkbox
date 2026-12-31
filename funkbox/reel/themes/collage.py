"""The "collage" theme, several photos on one page: up to four tiles with paper between them ("theme_images" adds to the
shot's own photo), the line beneath or beside them."""

from __future__ import annotations

from PIL import Image

from .base import Page, Theme, block, closing_words, filling, opened, rounded, rule

ROUND = "Rubik-Medium.ttf"
# Papers that take turns: (paper, ink, accent).
TONES = (
    ((252, 250, 246), (34, 32, 30), (204, 88, 52)),
    ((32, 34, 40), (244, 242, 236), (240, 190, 80)),
    ((230, 238, 232), (28, 50, 40), (60, 126, 88)),
)
GAP = 18


def _tiles(box: tuple, count: int) -> list[tuple]:
    """``box`` divided among ``count`` photos, the first the largest."""
    left, top, right, bottom = box
    wide = right - left >= bottom - top
    if count == 1:
        return [box]
    if count == 4:
        x, y = (left + right) // 2, (top + bottom) // 2
        h = GAP // 2
        return [
            (left, top, x - h, y - h),
            (x + h, top, right, y - h),
            (left, y + h, x - h, bottom),
            (x + h, y + h, right, bottom),
        ]
    share = 0.5 if count == 2 else 0.62
    if wide:
        x = left + round((right - left) * share)
        first, rest = (left, top, x - GAP // 2, bottom), (x + GAP // 2, top, right, bottom)
    else:
        y = top + round((bottom - top) * share)
        first, rest = (left, top, right, y - GAP // 2), (left, y + GAP // 2, right, bottom)
    if count == 2:
        return [first, rest]
    a, b, c, d = rest
    if wide:
        mid = (b + d) // 2
        return [first, (a, b, c, mid - GAP // 2), (a, mid + GAP // 2, c, d)]
    mid = (a + c) // 2
    return [first, (a, b, mid - GAP // 2, d), (mid + GAP // 2, b, c, d)]


def page(pg: Page) -> None:
    paper, ink, accent = pg.colours(*TONES[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, paper)
    left, right = pg.column(0.64)
    height, put = block(
        pg,
        "caption",
        72 if pg.photo else 100,
        font=ROUND,
        price_font=ROUND,
        rows=3 if pg.photo else 5,
        widest=min(900, right - left),
        middle=(left + right) / 2 if pg.photo else None,
        tall=pg.room if pg.photo else None,
    )
    if pg.photo is None:
        put(made, pg.h * 0.47 - height / 2, ink, accent, rule(60, 8))
        return
    box, top = pg.zones(height, 0.64, gap=50)
    box = (36, box[1] - 30 if not pg.story else box[1], box[2] + (0 if pg.wide else 24), box[3])
    photos = [pg.photo, *pg.more]
    for photo, tile in zip(photos, _tiles(box, len(photos))):
        rounded(made, filling(opened(photo), tile), tile[:2], 20)
    put(made, top, ink, accent, rule(60, 8))


def closing(pg: Page) -> None:
    paper, ink, accent = pg.colours(*TONES[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, paper)
    closing_words(pg, made, ink, accent, font=ROUND, size=96, mark=rule(60, 8), address_ink=accent)


THEME = Theme(
    "collage",
    page,
    closing,
    songs=("listing-piano", "proof-bright"),
    transitions=("push",),
    description="several photos a page: portfolio, a week's work, a collection",
)
