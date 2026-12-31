"""The "playful" theme, for pets, toys, parties and children's classes: flat bright grounds, the photo tilted like a
snapshot, a few stickers round it and round type."""

from __future__ import annotations

import math

from PIL import Image

from .base import Page, Theme, block, closer, closing_words, dots, opened, paint, placed, whole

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


def _stickers(made, first, second, above: float | None = None) -> None:
    """In the four corners, clear of the photo's middle and of the words: ``above`` lifts the lower pair over words that
    reach the foot of the page."""
    w, h = made.size
    deep = 210 if h > w * 1.6 else 100
    _star(made, (130, deep), 74, first, -1.4)
    _blob(made, (w - 115, deep - 20), 46, second)
    low = h - deep - 60 if above is None else above - 80
    _star(made, (w - 100, low), 80, second, -1.8)
    _blob(made, (100, low + 20), 54, first)


def page(pg: Page) -> None:
    ground, first, second = TONES[pg.tone]
    ground, ink, first = pg.colours(ground, INK, first)
    pg.art = made = Image.new("RGB", pg.size, ground)
    photo = pg.photo
    left, right = pg.column(0.55)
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
        widest=min(860, right - left),
        middle=(left + right) / 2 if photo else None,
        tall=pg.room if photo else None,
    )
    if photo is None:
        _stickers(made, first, second)
        put(made, pg.h * 0.48 - height / 2, ink, ink, dots)
        return
    box, top = pg.zones(height, 0.55, gap=50)
    inner = (box[0] + 100, box[1] + 50, box[2] - 100, box[3] - 40)
    front, _ = whole(closer(pg, opened(photo), inner), inner)
    card = Image.new("RGBA", (front.width + 44, front.height + 44), (*WHITE, 255))
    card.paste(front, (22, 22))
    # it leans one way or the other with the words, so that pages in a row do not all lean alike
    lean = 4 if len(pg.lines.get("caption", ("", ""))[1]) % 2 else -4
    turned = card.rotate(lean, resample=Image.BICUBIC, expand=True)
    at = placed(turned, box)
    made.paste(tuple(int(band * 0.7) for band in ground), (at[0] + 14, at[1] + 20), turned.getchannel("A"))
    made.paste(turned, at, turned)
    _stickers(made, first, second, None if pg.wide or pg.story else top)
    put(made, top, ink, ink, dots)


def closing(pg: Page) -> None:
    ground, first, second = TONES[pg.tone]
    ground, ink, first = pg.colours(ground, INK, first)
    pg.art = made = Image.new("RGB", pg.size, ground)
    _stickers(made, first, second)
    closing_words(pg, made, ink, ink, font=FREDOKA, size=130, mark=dots)


THEME = Theme(
    "playful",
    page,
    closing,
    songs=("play-marimba", "play-bells"),
    transitions=("zoom-punch", "push"),
    zoom=(1.0, 1.05),
    description="pets, toys, parties, classes and treats for children",
)
