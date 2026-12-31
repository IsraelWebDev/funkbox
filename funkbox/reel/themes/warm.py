"""The "warm" theme, for food and drink: each photo whole, as a print laid on a rich colour, a scalloped awning under
it, and its name in a serif on the deep colour below. Without a photo, and on the closing page, the words stand in an
arched window."""

from __future__ import annotations

import math

from PIL import Image

from .base import PAGE, SERIF, Page, Theme, arch, block, closing_words, opened, paint, resized, rounded, shadow

CREAM = (252, 242, 224)
# Colours that take turns from video to video: (warm, deep, accent). Words are cream on either; the price is the accent.
TONES = (
    ((174, 78, 47), (33, 54, 39), (246, 190, 108)),  # terracotta over olive
    ((181, 80, 63), (82, 26, 40), (248, 194, 142)),  # coral over wine
    ((148, 90, 24), (56, 33, 24), (242, 184, 88)),
)  # honey over cocoa
SPLIT, SCALLOPS = 1100, 12  # where the awning's edge is, and how many bites it has across the page
PHOTO_WIDTH, PHOTO_TOP, PHOTO_BOTTOM = 940, 180, 1060
MAT = 14  # the cream edge of a print


def _sprig(made, draw, middle: float, y: float, colour, width: float = 150) -> None:
    """A small olive twig: what heads an arch and stands between a name and its price."""
    y += 28  # clear of the letters that hang under the line above
    half, rise = width / 2, width * 0.06

    def stem(t: float) -> tuple:
        return middle - half + width * t, y + rise * (1 - 2 * t) - rise * math.sin(math.pi * t)

    def leaf(pen, p, at: tuple, angle: float, long: float) -> None:
        along = (math.cos(angle), math.sin(angle))
        points = []
        for side in (1, -1):
            for n in range(17):
                t = n / 16 if side == 1 else 1 - n / 16
                out = side * math.sin(math.pi * t) * long * 0.19
                points += p(at[0] + along[0] * long * t - along[1] * out, at[1] + along[1] * long * t + along[0] * out)
        pen.polygon(points, fill=255)

    def shape(pen, p) -> None:
        line = []
        for n in range(33):
            line += p(*stem(n / 32 * 0.86))
        pen.line(line, fill=255, width=7, joint="curve")
        for t, side in ((0.1, -1), (0.2, 1), (0.34, -1), (0.45, 1), (0.59, -1), (0.69, 1)):
            leaf(pen, p, stem(t), side * 0.66 - 0.1, width * 0.2)
        leaf(pen, p, stem(0.84), -0.2, width * 0.2)

    paint(made, (middle - half - 12, y - width * 0.2 - 12, middle + half + 24, y + width * 0.2 + 12), colour, shape)


def _awning(made, warm, deep) -> None:
    """The warm colour down to SPLIT, its edge in scallops, and a fine line that follows them."""
    bite = PAGE[0] / SCALLOPS

    def scallops(out: float):
        def shape(pen, p) -> None:
            pen.rectangle(p(0, 0, PAGE[0], SPLIT + out), fill=255)
            for n in range(SCALLOPS):
                pen.ellipse(
                    p(n * bite - out, SPLIT - bite / 2 - out, (n + 1) * bite + out, SPLIT + bite / 2 + out), fill=255
                )

        return shape

    box = (0, 0, PAGE[0], SPLIT + round(bite / 2) + 24)
    paint(made, box, tuple((a + b) // 2 for a, b in zip(CREAM, warm)), scallops(19))
    paint(made, box, deep, scallops(16))
    paint(made, box, warm, scallops(0))


def _window(made, box: tuple, warm) -> None:
    """An arched window with a fine cream line inside its edge, headed by the twig."""
    arch(made, box, warm)
    arch(made, box, CREAM, 26)
    arch(made, box, warm, 29)
    _sprig(made, None, PAGE[0] / 2, 410, CREAM, 190)


def _print(made, photo) -> None:
    """The whole photo with a cream edge and a soft shadow, as large as its room allows."""
    front = resized(photo, PHOTO_WIDTH - 2 * MAT, PHOTO_BOTTOM - PHOTO_TOP - 2 * MAT)
    size = (front.width + 2 * MAT, front.height + 2 * MAT)
    at = ((PAGE[0] - size[0]) // 2, PHOTO_TOP + (PHOTO_BOTTOM - PHOTO_TOP - size[1]) // 2)
    box = (at[0], at[1], at[0] + size[0], at[1] + size[1])
    shadow(made, box, 26)
    paint(made, box, CREAM, lambda pen, p: pen.rounded_rectangle(p(*box), 26 * 3, fill=255))
    rounded(made, front, (at[0] + MAT, at[1] + MAT), 16)


def page(pg: Page) -> None:
    warm, deep, accent = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, deep)
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        92 if photo else 108,
        price_font=SERIF,
        price_size=68,
        under=164,
        foot=80,
        rows=3 if photo else 4,
        widest=900 if photo else 740,
        spacing=1,
        tall=320 if photo else 800,
    )
    if photo is None:
        _window(made, (90, 230, 990, 1520), warm)
        put(made, 960 - height / 2, CREAM, CREAM, _sprig)
    else:
        _awning(made, warm, deep)
        _print(made, opened(photo, CREAM))
        put(made, 1190 + max(0, 270 - height) * 0.4, CREAM, accent, _sprig)


def closing(pg: Page) -> None:
    warm, deep, accent = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, deep)
    _window(made, (90, 230, 990, 1370), warm)
    closing_words(
        pg,
        made,
        CREAM,
        CREAM,
        size=120,
        middle=900,
        widest=740,
        mark=lambda *_: None,
        address_at=1486,
        address_ink=accent,
    )


THEME = Theme(
    "warm",
    page,
    closing,
    songs=("warm-bossa", "warm-cafe", "warm-kitchen"),
    zoom=(1.0, 1.04),
    description="food and drink: cafés, bakeries, restaurants, home cooking",
)
