"""The "soft" theme, for hair, nails, beauty and care: a pale ground, an arch behind the photo, round corners and
rounded type, with three small dots between a name and its price."""

from __future__ import annotations

from PIL import Image

from .base import PAGE, Page, Theme, arch, block, closing_words, dots, opened, resized, rounded, shadow

ROUND = "Rubik-Medium.ttf"
# Grounds that take turns from video to video: (ground, arch, ink, accent).
TONES = (
    ((249, 235, 230), (233, 199, 189), (74, 48, 44), (150, 82, 70)),  # blush
    ((236, 240, 232), (201, 214, 190), (44, 56, 42), (86, 108, 68)),  # sage
    ((244, 236, 226), (222, 204, 184), (68, 50, 38), (138, 92, 56)),
)  # oat
PHOTO_WIDTH, PHOTO_TOP, PHOTO_BOTTOM = 860, 260, 1070


def page(pg: Page) -> None:
    ground, shade, ink, accent = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, ground)
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        70 if photo else 90,
        font=ROUND,
        price_font=ROUND,
        under=130,
        rows=3 if photo else 5,
        widest=860 if photo else 740,
        spacing=2,
        tall=370 if photo else 900,
    )
    if photo is None:
        arch(made, (90, 250, 990, 1540), shade)
        put(made, 990 - height / 2, ink, ink, dots)
    else:
        arch(made, (80, 130, 1000, 1100), shade)
        front = resized(opened(photo, ground), PHOTO_WIDTH, PHOTO_BOTTOM - PHOTO_TOP)
        at = ((PAGE[0] - front.width) // 2, PHOTO_TOP + (PHOTO_BOTTOM - PHOTO_TOP - front.height) // 2)
        shadow(made, (at[0], at[1], at[0] + front.width, at[1] + front.height), 56, depth=60)
        rounded(made, front, at, 56)
        put(made, 1140, ink, accent, dots)


def closing(pg: Page) -> None:
    ground, shade, ink, accent = TONES[pg.tone]
    pg.art = made = Image.new("RGB", PAGE, ground)
    arch(made, (90, 250, 990, 1400), shade)
    closing_words(pg, made, ink, ink, font=ROUND, size=96, middle=940, widest=740, mark=dots, address_at=1500)


THEME = Theme(
    "soft",
    page,
    closing,
    songs=("soft-guitar", "soft-keys"),
    description="hair, nails, beauty, spa, massage and skincare",
)
