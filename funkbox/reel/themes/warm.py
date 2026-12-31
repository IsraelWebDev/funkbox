"""The "warm" theme, for food and drink: each photo whole, as a print laid on a rich colour, a scalloped awning under
it, and its name in a serif on the deep colour below. Without a photo, and on the closing page, the words stand in an
arched window."""

from __future__ import annotations

import math

from PIL import Image

from .base import (
    SERIF,
    Page,
    Theme,
    arch,
    block,
    closer,
    closing_words,
    mix,
    opened,
    paint,
    rgb,
    rounded,
    shadow,
    whole,
)

CREAM = (252, 242, 224)
# Colours that take turns from video to video: (warm, deep, accent). Words are cream on either; the price is the accent.
TONES = (
    ((174, 78, 47), (33, 54, 39), (246, 190, 108)),  # terracotta over olive
    ((181, 80, 63), (82, 26, 40), (248, 194, 142)),  # coral over wine
    ((148, 90, 24), (56, 33, 24), (242, 184, 88)),
)  # honey over cocoa
BITE = 90  # how wide one scallop of the awning is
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


def _awning(made, warm, deep, split: int) -> None:
    """The warm colour down to ``split``, its edge in scallops, and a fine line that follows them."""
    count = max(1, round(made.width / BITE))
    bite = made.width / count

    def scallops(out: float):
        def shape(pen, p) -> None:
            pen.rectangle(p(0, 0, made.width, split + out), fill=255)
            for n in range(count):
                pen.ellipse(
                    p(n * bite - out, split - bite / 2 - out, (n + 1) * bite + out, split + bite / 2 + out), fill=255
                )

        return shape

    box = (0, 0, made.width, split + round(bite / 2) + 24)
    paint(made, box, tuple((a + b) // 2 for a, b in zip(CREAM, warm)), scallops(19))
    paint(made, box, deep, scallops(16))
    paint(made, box, warm, scallops(0))


def _window(made, box: tuple, warm, cream) -> None:
    """An arched window with a fine cream line inside its edge, headed by the twig."""
    arch(made, box, warm)
    arch(made, box, cream, 26)
    arch(made, box, warm, 29)
    _sprig(made, None, made.width / 2, box[1] + (box[2] - box[0]) * 0.2, cream, 190)


def _print(made, photo, box: tuple) -> None:
    """The photo with a cream edge and a soft shadow, as large as ``box`` allows."""
    front, at = whole(photo, (box[0] + MAT, box[1] + MAT, box[2] - MAT, box[3] - MAT))
    edge = (at[0] - MAT, at[1] - MAT, at[0] + front.width + MAT, at[1] + front.height + MAT)
    shadow(made, edge, 26)
    paint(made, edge, CREAM, lambda pen, p: pen.rounded_rectangle(p(*edge), 26 * 3, fill=255))
    rounded(made, front, at, 16)


def _colours(pg: Page) -> tuple:
    """(warm, deep, accent, the words' colour). A background asked for is the warm colour, and the deep one under the
    words is a darker shade of it."""
    warm, deep, accent = TONES[pg.tone]
    if "background" in pg.style:
        warm = rgb(pg.style["background"])
        deep = mix(warm, (0, 0, 0), 0.1 if sum(warm) > 480 else 0.45)  # a pale ground stays pale
    _, ink, accent = pg.colours(deep, CREAM, accent, on=deep)
    return warm, deep, accent, ink


def page(pg: Page) -> None:
    warm, deep, accent, ink = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, deep)
    photo = pg.photo
    left, right = pg.column(0.58, 110)
    height, put = block(
        pg,
        "caption",
        92 if photo else 108,
        price_font=SERIF,
        price_size=68,
        under=164,
        foot=80,
        rows=3 if photo else 4,
        widest=min(900 if photo else 700, right - left),
        middle=(left + right) / 2 if photo else None,
        spacing=1,
        tall=pg.room if photo else None,
    )
    if photo is None:
        half = min(450, (pg.w - 180) // 2)
        _window(made, (pg.w // 2 - half, pg.top, pg.w // 2 + half, pg.h - pg.top), warm, ink)
        _, within, _ = pg.colours(warm, ink, accent)
        put(made, pg.h * 0.52 - height / 2, within, within, _sprig)
        return
    box, top = pg.zones(height, 0.58, gap=130)
    if pg.wide:  # the awning stands on its side: drawn lying down, then turned
        turned = Image.new("RGB", (pg.h, pg.w), deep)
        _awning(turned, warm, deep, box[2] + 30)
        pg.art = made = turned.transpose(Image.TRANSPOSE)
    else:
        _awning(made, warm, deep, box[3] + 40)
    _print(made, closer(pg, opened(photo, CREAM), box), box)
    put(made, top, ink, accent, _sprig)


def closing(pg: Page) -> None:
    warm, deep, accent, ink = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, deep)
    half = min(450, (pg.w - 180) // 2)
    low = pg.bottom - 80 if pg.story else pg.h - 190  # the window's foot
    _window(made, (pg.w // 2 - half, pg.top, pg.w // 2 + half, low), warm, ink)
    _, within, _ = pg.colours(warm, ink, accent)
    closing_words(
        pg,
        made,
        within,
        within,
        size=110,
        middle=0.45,
        widest=2 * half - 140,
        mark=lambda *_: None,
        address_at=(low + 110) / pg.h,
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
