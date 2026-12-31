"""The "playful" theme, for pets, toys, parties and children's classes: flat bright grounds, the photo tilted like a
snapshot, a few stickers round it and round type."""

from __future__ import annotations

import math

from PIL import Image

from .base import PAGE, Page, Theme, block, closing_words, dots, opened, paint, resized

FREDOKA = "Fredoka-SemiBold.ttf"
INK, WHITE = (48, 24, 64), (255, 253, 248)
# Grounds that take turns from video to video: (ground, first sticker, second sticker).
TONES = (
    ((255, 204, 77), (255, 110, 122), (74, 186, 222)),  # sun
    ((142, 214, 240), (255, 196, 61), (255, 110, 122)),  # sky
    ((255, 164, 172), (255, 214, 90), (96, 200, 180)),
)  # candy


def _star(made, middle: tuple, radius: float, colour, lean: float = 0.0) -> None:
    x, y = middle
    points = [
        (
            x + math.cos(lean + n * math.pi / 5) * radius * (1 if n % 2 == 0 else 0.46),
            y + math.sin(lean + n * math.pi / 5) * radius * (1 if n % 2 == 0 else 0.46),
        )
        for n in range(10)
    ]
    paint(
        made,
        (x - radius - 4, y - radius - 4, x + radius + 4, y + radius + 4),
        colour,
        lambda pen, p: pen.polygon([value for point in points for value in p(*point)], fill=255),
    )


def _blob(made, middle: tuple, radius: float, colour) -> None:
    x, y = middle
    box = (x - radius, y - radius, x + radius, y + radius)
    paint(made, box, colour, lambda pen, p: pen.ellipse(p(*box), fill=255))


def _stickers(made, first, second) -> None:
    """Round the top and bottom, clear of the photo's middle and of the words."""
    _star(made, (130, 210), 74, first, -1.4)
    _blob(made, (965, 190), 46, second)
    _star(made, (940, 1640), 90, second, -1.8)
    _blob(made, (140, 1660), 60, first)


def page(pg: Page) -> None:
    ground, first, second = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, ground)
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        84 if photo else 120,
        font=FREDOKA,
        price_font=FREDOKA,
        price_size=72,
        under=150,
        foot=60,
        rows=3 if photo else 5,
        spacing=2,
        tall=370 if photo else 900,
    )
    _stickers(made, first, second)
    if photo is None:
        put(made, 920 - height / 2, INK, INK, dots)
    else:
        front = resized(opened(photo), 780, 760)
        card = Image.new("RGBA", (front.width + 44, front.height + 44), (*WHITE, 255))
        card.paste(front, (22, 22))
        # it leans one way or the other with the words, so that pages in a row do not all lean alike
        lean = 3 if len(pg.lines.get("caption", ("", ""))[1]) % 2 else -3
        turned = card.rotate(lean, resample=Image.BICUBIC, expand=True)
        at = ((PAGE[0] - turned.width) // 2, 240 + (820 - turned.height) // 2)
        made.paste(tuple(int(band * 0.7) for band in ground), (at[0] + 14, at[1] + 20), turned.getchannel("A"))
        made.paste(turned, at, turned)
        put(made, 1140, INK, INK, dots)


def closing(pg: Page) -> None:
    ground, first, second = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, ground)
    _stickers(made, first, second)
    closing_words(pg, made, INK, INK, font=FREDOKA, size=130, mark=dots)


THEME = Theme(
    "playful",
    page,
    closing,
    songs=("play-marimba", "play-bells"),
    transitions=("zoom-punch", "push"),
    zoom=(1.0, 1.05),
    description="pets, toys, parties, classes and treats for children",
)
