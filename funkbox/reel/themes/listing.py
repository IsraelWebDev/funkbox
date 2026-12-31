"""The "listing" theme, for property, rentals, cars and other things offered with facts and a price: the photo whole
on a light ground, and under it a panel with the words set from the left and the price large."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import PAGE, Page, Theme, block, closing_words, opened, resized, rounded, shadow

GROTESK = "SpaceGrotesk-Bold.ttf"
WHITE = (248, 249, 250)
# Panels that take turns from video to video: (ground, panel, accent).
TONES = (
    ((238, 240, 243), (24, 40, 66), (132, 190, 255)),  # navy
    ((240, 238, 233), (32, 52, 46), (150, 220, 180)),  # pine
    ((241, 239, 240), (44, 40, 48), (255, 194, 120)),
)  # slate
PANEL, EDGE = 1060, 90  # where the panel starts, and its words' left edge
PHOTO_TOP = 180


def _bar(made, draw, middle: float, y: float, colour) -> None:
    draw.rectangle((EDGE, y, EDGE + 120, y + 8), fill=colour)


def page(pg: Page) -> None:
    ground, panel, accent = TONES[pg.tone]
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        72 if photo else 96,
        font=GROTESK,
        price_font=GROTESK,
        price_size=84,
        under=170,
        foot=60,
        rows=3 if photo else 6,
        widest=900,
        left=EDGE,
        spacing=0,
        tall=390 if photo else 1100,
    )
    if photo is None:
        pg.art = Image.new("RGB", PAGE, panel)
        put(pg.art, 880 - height / 2, WHITE, accent, _bar)
    else:
        pg.art = made = Image.new("RGB", PAGE, ground)
        front = resized(opened(photo, ground), 1020, PANEL - PHOTO_TOP - 40)
        at = ((PAGE[0] - front.width) // 2, PHOTO_TOP + (PANEL - 40 - PHOTO_TOP - front.height) // 2)
        shadow(made, (at[0], at[1], at[0] + front.width, at[1] + front.height), 28, depth=70)
        rounded(made, front, at, 28)
        ImageDraw.Draw(made).rectangle((0, PANEL, PAGE[0], PAGE[1]), fill=panel)
        put(made, PANEL + 60, WHITE, accent, _bar)


def closing(pg: Page) -> None:
    _, panel, accent = TONES[pg.tone]
    pg.art = Image.new("RGB", PAGE, panel)
    closing_words(pg, pg.art, WHITE, accent, font=GROTESK, size=96, address_ink=accent)


THEME = Theme(
    "listing",
    page,
    closing,
    songs=("listing-piano", "listing-walk"),
    transitions=("push",),
    zoom=(1.0, 1.03),
    description="property, rentals, used cars: things listed with facts and a price",
)
