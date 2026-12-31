"""The "listing" theme, for property, rentals, cars and other things offered with facts and a price: the photo whole
on a light ground, and under it a panel with the words set from the left and the price large."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import Page, Theme, block, closing_words, opened, rounded, shadow, whole

GROTESK = "SpaceGrotesk-Bold.ttf"
WHITE = (248, 249, 250)
# Panels that take turns from video to video: (ground, panel, accent).
TONES = (
    ((238, 240, 243), (24, 40, 66), (132, 190, 255)),  # navy
    ((240, 238, 233), (32, 52, 46), (150, 220, 180)),  # pine
    ((241, 239, 240), (44, 40, 48), (255, 194, 120)),
)  # slate


def _bar_from(left: float):
    def put(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((left, y, left + 120, y + 8), fill=colour)

    return put


def page(pg: Page) -> None:
    ground, panel, accent = TONES[pg.tone]
    panel, ink, accent = pg.colours(panel, WHITE, accent)
    photo = pg.photo
    edge = round(pg.w * 0.62) + 60 if photo and pg.wide else 90  # the words' left edge
    height, put = block(
        pg,
        "caption",
        72 if photo else 96,
        font=GROTESK,
        price_font=GROTESK,
        price_size=84,
        under=170,
        foot=60,
        rows=4 if photo else 6,
        widest=min(900, pg.w - edge - 60),
        left=edge,
        spacing=0,
        tall=pg.room if photo else None,
    )
    if photo is None:
        pg.art = Image.new("RGB", pg.size, panel)
        put(pg.art, pg.h * 0.46 - height / 2, ink, accent, _bar_from(edge))
        return
    pg.art = made = Image.new("RGB", pg.size, ground)
    draw = ImageDraw.Draw(made)
    held = opened(photo, ground)
    if pg.wide:
        split = edge - 60
        front, at = whole(held, (50, 50, split - 50, pg.h - 50))
        draw.rectangle((split, 0, pg.w, pg.h), fill=panel)
        top = (pg.h - height) / 2
    else:
        top = pg.bottom - height
        split = round(top) - 60
        front, at = whole(held, (30, pg.top, pg.w - 30, split - 40))
        draw.rectangle((0, split, pg.w, pg.h), fill=panel)
    shadow(made, (at[0], at[1], at[0] + front.width, at[1] + front.height), 28, depth=70)
    rounded(made, front, at, 28)
    put(made, top, ink, accent, _bar_from(edge))


def closing(pg: Page) -> None:
    _, panel, accent = TONES[pg.tone]
    panel, ink, accent = pg.colours(panel, WHITE, accent)
    pg.art = Image.new("RGB", pg.size, panel)
    closing_words(
        pg,
        pg.art,
        ink,
        accent,
        font=GROTESK,
        size=96,
        left=90,
        mark=_bar_from(90),
        address_ink=accent,
        widest=min(900, pg.w - 180),
    )


THEME = Theme(
    "listing",
    page,
    closing,
    songs=("listing-piano", "listing-walk"),
    transitions=("push",),
    zoom=(1.0, 1.03),
    description="property, rentals, used cars: things listed with facts and a price",
)
