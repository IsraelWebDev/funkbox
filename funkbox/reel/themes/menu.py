"""The "menu" theme, a price list: a heading, then up to six rows, each a name at one side, its price at the other and a
dotted leader between. A photo, when there is one, takes what room the list leaves."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .. import captions as C
from .base import SANS, SERIF, Page, Theme, block, closing_words, filling, fitted_rows, opened, rule, split_price

# Card colours that take turns: (card, ink, accent).
TONES = (
    ((250, 246, 236), (38, 34, 28), (168, 62, 40)),  # paper
    ((28, 36, 33), (240, 236, 224), (232, 188, 104)),  # chalkboard
    ((236, 241, 244), (26, 40, 58), (30, 104, 138)),  # porcelain
)


def _set_row(pg: Page, slot: str, size: int, width: float):
    """One row of the list laid out at ``size``: (height, put)."""
    text = pg.text(slot)
    cut = split_price(text)
    name = text[:cut].rstrip() if cut is not None else text
    price = text[cut:].rstrip() if cut is not None else ""
    price_font = pg.face(SANS, size, price or " ")
    taken = price_font.getlength(price) + 70 if price else 0
    font, rows, size = fitted_rows(pg, SANS, name, size, 2, width - taken)
    step = round(size * 1.2)
    height = size + step * (len(rows) - 1) + round(size * 0.55)

    def put(made, left: float, right: float, top: float, ink, accent) -> None:
        pen = ImageDraw.Draw(pg.ink)
        rtl = C._has_rtl(name)
        for n, (a, b) in enumerate(rows):
            x, anchor = (right, "rs") if rtl else (left, "ls")
            pen.text((x, top + size + n * step), pg.shown(text[a:b]), font=font, fill=(*ink, 255), anchor=anchor)
        base = top + size + step * (len(rows) - 1)
        if price:
            x, anchor = (left, "ls") if rtl else (right, "rs")
            pen.text((x, base), pg.shown(price), font=price_font, fill=(*accent, 255), anchor=anchor)
            last = font.getlength(pg.shown(text[rows[-1][0] : rows[-1][1]]))
            room = price_font.getlength(price)
            start, end = (left + room + 20, right - last - 20) if rtl else (left + last + 20, right - room - 20)
            dots = ImageDraw.Draw(made)
            for x in range(int(start), int(end), 18):
                dots.ellipse((x, base - 8, x + 4, base - 4), fill=accent)
        pg.wrote(slot, rows + ([(cut, cut + len(price))] if price else []))

    return height, put


def page(pg: Page) -> None:
    card, ink, accent = pg.colours(*TONES[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, card)
    photo = pg.photo
    if photo and pg.wide:
        split = round(pg.w * 0.44)
        made.paste(filling(opened(photo, card), (0, 0, split, pg.h)), (0, 0))
        left, right = split + 70, pg.w - 90
    else:
        left, right = 90, pg.w - 90
    width, middle = right - left, (left + right) / 2
    room = pg.bottom - pg.top
    under_photo = photo and not pg.wide
    most = room * (0.62 if under_photo else 1.0)  # a photo above keeps a fair share; type shrinks first
    hard = room * (0.84 if under_photo else 1.0)  # at the smallest type the list may push the photo down to a band
    size = 58
    while True:
        head, put_head = block(
            pg, "caption", size + 26, font=SERIF, widest=width, middle=middle, foot=56, rows=3, tall=room * 0.2
        )
        rows = [_set_row(pg, slot, size, width) for slot in pg.items]
        total = head + 30 + sum(h + 22 for h, _ in rows)
        if total <= most or (size <= pg.min_px and total <= hard):
            break
        if size <= pg.min_px:
            raise C.CaptionFitError("the list does not fit the page: fewer or shorter theme_items")
        size = max(pg.min_px, size - 4)
    if under_photo:
        top = pg.bottom - total
        foot = round(top - 50)
        made.paste(filling(opened(photo, card), (0, 0, pg.w, foot)), (0, 0))
        ImageDraw.Draw(made).rectangle((0, foot, pg.w, foot + 10), fill=accent)
    else:
        top = (pg.h - total) / 2
        ImageDraw.Draw(made).rectangle((left, top - 40, right, top - 34), fill=accent)
    put_head(made, top, ink, accent, rule(60, 5))
    y = top + head + 30
    for height, put in rows:
        put(made, left, right, y, ink, accent)
        y += height + 22


def closing(pg: Page) -> None:
    card, ink, accent = pg.colours(*TONES[pg.tone])
    pg.art = made = Image.new("RGB", pg.size, card)
    draw = ImageDraw.Draw(made)
    for y in (pg.top - 20, pg.h - pg.top + 14):
        draw.rectangle((90, y, pg.w - 90, y + 6), fill=accent)
    closing_words(pg, made, ink, accent, address_ink=accent)


THEME = Theme(
    "menu",
    page,
    closing,
    songs=("warm-cafe", "soft-keys"),
    zoom=(1.0, 1.02),
    description="a price list: menu, treatments, classes and what each costs",
)
