"""The "event" theme, an invitation: a ticket on a strong ground, the photo at its head, a tear line, the name of the
occasion and up to three rows of details (date, time, place)."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .. import captions as C
from .base import SANS, Page, Theme, block, closing_words, filling, fitted_rows, opened, rounded

HEAD = "Rubik-Medium.ttf"
TICKET, INK = (253, 250, 244), (34, 28, 44)
# Grounds that take turns: (ground, accent).
TONES = (((92, 50, 140), (222, 84, 60)), ((16, 98, 96), (206, 104, 26)), ((168, 40, 72), (40, 96, 160)))


def _set_detail(pg: Page, slot: str, size: int, width: float, ink: tuple):
    text = pg.text(slot)
    font, rows, size = fitted_rows(pg, SANS, text, size, 2, width - 50)
    step = round(size * 1.2)
    height = size + step * (len(rows) - 1) + 20

    def put(made, left: float, top: float, accent) -> None:
        pen, art = ImageDraw.Draw(pg.ink), ImageDraw.Draw(made)
        rtl = C._has_rtl(text)
        x = left + width if rtl else left
        mark = x - 18 if rtl else x
        art.rectangle((mark, top + size - 24, mark + 18, top + size - 6), fill=accent)
        for n, (a, b) in enumerate(rows):
            at = (x - 46 if rtl else x + 46, top + size + n * step)
            pen.text(at, pg.shown(text[a:b]), font=font, fill=(*ink, 255), anchor="rs" if rtl else "ls")
        pg.wrote(slot, rows)

    return height, put


def _tear(made, card: tuple, at: int, ground, vertical: bool) -> None:
    """Two notches and a dashed line across the ticket at ``at``."""
    draw = ImageDraw.Draw(made)
    left, top, right, bottom = card
    if vertical:
        for y in (top, bottom):
            draw.ellipse((at - 28, y - 28, at + 28, y + 28), fill=ground)
        for y in range(top + 50, bottom - 50, 34):
            draw.rectangle((at - 2, y, at + 2, y + 18), fill=(190, 182, 170))
        return
    for x in (left, right):
        draw.ellipse((x - 28, at - 28, x + 28, at + 28), fill=ground)
    for x in range(left + 50, right - 50, 34):
        draw.rectangle((x, at - 2, x + 18, at + 2), fill=(190, 182, 170))


def _colours(pg: Page) -> tuple:
    """(ground round the ticket, text, accent): the words stand on the ticket, whatever the ground."""
    ground, accent = TONES[pg.tone]
    return pg.colours(ground, INK, accent, on=TICKET)


def page(pg: Page) -> None:
    ground, ink, accent = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, ground)
    card = (50, pg.top - 30, pg.w - 50, pg.bottom + 30) if pg.story else (50, 50, pg.w - 50, pg.h - 50)
    ImageDraw.Draw(made).rounded_rectangle(card, 36, fill=TICKET)
    photo = pg.photo
    split = card[0] + round((card[2] - card[0]) * 0.5)
    left = split + 60 if photo and pg.wide else card[0] + 60
    width = card[2] - 60 - left
    room = card[3] - card[1] - 100
    under_photo = photo and not pg.wide
    most = room * (0.52 if under_photo else 1.0)  # a photo above keeps a fair share; type shrinks first
    hard = room * (0.72 if under_photo else 1.0)
    size = 52
    while True:
        head, put_head = block(
            pg,
            "caption",
            size + 34,
            font=HEAD,
            price_font=HEAD,
            widest=width,
            left=left,
            foot=40,
            rows=3,
            tall=room * 0.3,
        )
        rows = [_set_detail(pg, slot, size, width, ink) for slot in pg.items]
        total = head + 36 + sum(h + 18 for h, _ in rows)
        if total <= most or (size <= pg.min_px and total <= hard):
            break
        if size <= pg.min_px:
            raise C.CaptionFitError("the details do not fit the ticket: shorten the lines")
        size = max(pg.min_px, size - 4)

    def bar(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((left, y, left + 130, y + 10), fill=colour)

    if under_photo:
        top = card[3] - 50 - total
        tear = round(top - 55)
        box = (card[0] + 30, card[1] + 30, card[2] - 30, tear - 50)
        rounded(made, filling(opened(photo), box), box[:2], 22)
        _tear(made, card, tear, ground, False)
    else:
        top = (card[1] + card[3] - total) / 2
        if photo:
            box = (card[0] + 30, card[1] + 30, split - 40, card[3] - 30)
            rounded(made, filling(opened(photo), box), box[:2], 22)
            _tear(made, card, split, ground, True)
    put_head(made, top, ink, accent, bar)
    y = top + head + 36
    for height, put in rows:
        put(made, left, y, accent)
        y += height + 18


def closing(pg: Page) -> None:
    ground, ink, accent = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, ground)
    card = (50, pg.top - 30, pg.w - 50, pg.bottom + 30) if pg.story else (50, 50, pg.w - 50, pg.h - 50)
    ImageDraw.Draw(made).rounded_rectangle(card, 36, fill=TICKET)
    closing_words(pg, made, ink, accent, font=HEAD, size=96, widest=min(820, pg.w - 220), address_ink=accent)


THEME = Theme(
    "event",
    page,
    closing,
    songs=("play-bells", "drive-lift"),
    transitions=("push",),
    zoom=(1.0, 1.03),
    description="an invitation: opening, class, workshop, holiday sale, with date, time and place",
)
