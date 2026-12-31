"""The "soft" theme, for hair, nails, beauty and care: a pale ground, an arch behind the photo, round corners and
rounded type, with three small dots between a name and its price."""

from __future__ import annotations

from PIL import Image

from .base import Page, Theme, arch, block, closing_words, dots, filling, mix, opened

ROUND = "Rubik-Medium.ttf"
# Grounds that take turns from video to video: (ground, arch, ink, accent).
TONES = (
    ((249, 235, 230), (233, 199, 189), (74, 48, 44), (150, 82, 70)),  # blush
    ((236, 240, 232), (201, 214, 190), (44, 56, 42), (86, 108, 68)),  # sage
    ((244, 236, 226), (222, 204, 184), (68, 50, 38), (138, 92, 56)),
)  # oat


def _window(made, box: tuple, photo, ring) -> None:
    """``photo`` filling an arched window, a ring of ``ring`` round it."""
    out = 22
    arch(made, (box[0] - out, box[1] - out, box[2] + out, box[3] + out), ring)
    cut = filling(photo, box)
    mask = Image.new("L", cut.size, 0)
    arch(mask, (0, 0, *cut.size), 255)
    made.paste(cut, box[:2], mask)


def _colours(pg: Page) -> tuple:
    """(ground, the arch's shade, text, accent)."""
    ground, shade, ink, accent = TONES[pg.tone]
    ground, ink, accent = pg.colours(ground, ink, accent)
    if "background" in pg.style or "accent" in pg.style:
        shade = mix(ground, accent, 0.25)
    return ground, shade, ink, accent


def page(pg: Page) -> None:
    ground, shade, ink, accent = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, ground)
    left, right = pg.column(0.5)
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        70 if photo else 90,
        font=ROUND,
        price_font=ROUND,
        under=130,
        rows=3 if photo else 5,
        widest=min(860 if photo else 720, right - left),
        middle=(left + right) / 2 if photo else None,
        spacing=2,
        tall=pg.room if photo else None,
    )
    if photo is None:
        half = min(450, (pg.w - 180) // 2)
        arch(made, (pg.w // 2 - half, pg.top, pg.w // 2 + half, pg.h - pg.top), shade)
        _, ink, _ = pg.colours(shade, ink, accent, on=shade)
        put(made, pg.h * 0.52 - height / 2, ink, ink, dots)
    else:
        box, top = pg.zones(height, 0.5, gap=70)
        tall = box[3] - box[1] - 44
        half = min((box[2] - box[0] - 44) // 2, round(tall * 0.42), 440)  # an arch is taller than it is wide
        middle = (box[0] + box[2]) // 2
        _window(made, (middle - half, box[1] + 22, middle + half, box[3] - 22), opened(photo, ground), shade)
        put(made, top, ink, accent, dots)


def closing(pg: Page) -> None:
    ground, shade, ink, accent = _colours(pg)
    pg.art = made = Image.new("RGB", pg.size, ground)
    half = min(450, (pg.w - 180) // 2)
    low = pg.bottom - 80 if pg.story else pg.h - 190  # the window's foot
    arch(made, (pg.w // 2 - half, pg.top, pg.w // 2 + half, low), shade)
    closing_words(
        pg,
        made,
        ink,
        ink,
        font=ROUND,
        size=96,
        middle=0.45,
        widest=2 * half - 140,
        mark=dots,
        address_at=(low + 110) / pg.h,
    )


THEME = Theme(
    "soft",
    page,
    closing,
    songs=("soft-guitar", "soft-keys"),
    description="hair, nails, beauty, spa, massage and skincare",
)
