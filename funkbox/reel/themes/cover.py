"""The "cover" theme, a magazine cover: the photo to every edge, a large masthead across its head ("theme_tag") and the
line set from the left at its foot, over a shade that keeps both readable."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import SERIF, Page, Theme, block, closing_words, filling, fitted_rows, opened

WHITE, DARK = (252, 250, 246), (16, 14, 18)
ACCENTS = ((255, 208, 72), (255, 118, 92), (124, 214, 255))
GROUNDS = ((38, 30, 52), (20, 46, 44), (58, 24, 32))  # for a page without a photo


def _shade(made, top: int, bottom: int, rising: bool) -> None:
    """A dark fade between ``top`` and ``bottom``: deepest at the bottom when ``rising``, else at the top."""
    height = max(1, bottom - top)
    ramp = Image.linear_gradient("L").resize((made.width, height))
    if not rising:
        ramp = ramp.transpose(Image.FLIP_TOP_BOTTOM)
    made.paste(DARK, (0, top, made.width, top + height), ramp.point(lambda v: round(180 * (v / 255) ** 0.8)))


def page(pg: Page) -> None:
    on = DARK if pg.photo else None  # over a photo the words stand on the shade
    ground, ink, accent = pg.colours(GROUNDS[pg.tone], WHITE, ACCENTS[pg.tone], on=on)
    pg.art = made = Image.new("RGB", pg.size, ground)
    if pg.photo:
        made.paste(filling(opened(pg.photo), (0, 0, pg.w, pg.h)), (0, 0))
    left = 90
    widest = round(pg.w * 0.62) if pg.wide else pg.w - 180
    height, put = block(
        pg,
        "caption",
        104 if pg.photo else 120,
        widest=widest,
        left=left,
        foot=40,
        rows=4,
        tall=(pg.bottom - pg.top) * (0.6 if pg.wide else 0.36),
    )
    top = pg.bottom - height if pg.photo else (pg.h - height) / 2
    if pg.photo and height:
        _shade(made, max(0, round(top) - 170), pg.h, True)

    def bar(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((left, y, left + 160, y + 12), fill=colour)

    if "tag" in pg.lines:
        text = pg.text("tag")
        font, rows, size = fitted_rows(pg, SERIF, text, 200, 2, pg.w - 140)
        step = round(size * 1.08)
        _shade(made, 0, pg.top + size + step * (len(rows) - 1) + 110, False)
        pen = ImageDraw.Draw(pg.ink)
        for n, (a, b) in enumerate(rows):
            at = (pg.middle, pg.top + size + n * step)
            pen.text(at, pg.shown(text[a:b]), font=font, fill=(*ink, 255), anchor="ms")
        pg.wrote("tag", rows)
    ImageDraw.Draw(made).rectangle((34, 34, pg.w - 35, pg.h - 35), outline=WHITE, width=3)
    put(made, top, ink, accent, bar)


def closing(pg: Page) -> None:
    ground, ink, accent = pg.colours(GROUNDS[pg.tone], WHITE, ACCENTS[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, ground)
    ImageDraw.Draw(made).rectangle((34, 34, pg.w - 35, pg.h - 35), outline=WHITE, width=3)
    closing_words(pg, made, ink, accent, size=130, address_ink=accent)


THEME = Theme(
    "cover",
    page,
    closing,
    songs=("strings", "listing-walk"),
    zoom=(1.0, 1.06),
    description="a magazine cover: fashion, portraits, a new product or a feature story",
)
