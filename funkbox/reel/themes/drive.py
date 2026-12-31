"""The "drive" theme, for gyms, sport and coaching: the photo whole over a darkened blur of itself, and large condensed
type under it. It cuts, flashes and punches in."""

from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter

from .base import PAGE, Page, Theme, block, closing_words, opened, resized, rule

CONDENSED = "Oswald-SemiBold.ttf"
BLACK, WHITE = (14, 15, 16), (246, 247, 244)
ACCENTS = ((200, 245, 60), (255, 92, 40), (60, 220, 255))  # lime, orange, ice: taking turns from video to video
PHOTO_TOP, PHOTO_BOTTOM = 180, 1090


def _behind(photo):
    """The photo filling the page, blurred and dark: a ground for the whole of it."""
    scale = max(PAGE[0] / photo.width, PAGE[1] / photo.height)
    wide = photo.resize(
        (max(PAGE[0], round(photo.width * scale)), max(PAGE[1], round(photo.height * scale))), Image.BILINEAR
    )
    left, top = (wide.width - PAGE[0]) // 2, (wide.height - PAGE[1]) // 2
    cut = wide.crop((left, top, left + PAGE[0], top + PAGE[1])).filter(ImageFilter.GaussianBlur(40))
    return ImageEnhance.Brightness(cut).enhance(0.25)


def page(pg: Page) -> None:
    accent = ACCENTS[pg.tone]
    photo = pg.photo
    height, put = block(
        pg,
        "caption",
        110 if photo else 170,
        font=CONDENSED,
        price_font=CONDENSED,
        price_size=80,
        under=150,
        foot=60,
        rows=3 if photo else 5,
        spacing=2,
    )
    if photo is None:
        pg.art = Image.new("RGB", PAGE, BLACK)
        put(pg.art, 920 - height / 2, WHITE, accent, rule(120, 12))
    else:
        held = opened(photo, BLACK)
        pg.art = made = _behind(held)
        bottom = min(PHOTO_BOTTOM, int(1480 - height) - 70)  # clear of the words
        front = resized(held, 1040, bottom - PHOTO_TOP)
        made.paste(front, ((PAGE[0] - front.width) // 2, PHOTO_TOP + (bottom - PHOTO_TOP - front.height) // 2))
        put(made, 1480 - height, WHITE, accent, rule(120, 12))


def closing(pg: Page) -> None:
    accent = ACCENTS[pg.tone]
    pg.art = Image.new("RGB", PAGE, BLACK)
    closing_words(pg, pg.art, WHITE, accent, font=CONDENSED, size=170, mark=rule(150, 16), address_ink=accent)


THEME = Theme(
    "drive",
    page,
    closing,
    songs=("drive-pulse", "drive-lift"),
    transitions=("cut", "flash", "zoom-punch"),
    zoom=(1.0, 1.08),
    description="gyms, sport, fitness classes, coaching and training",
)
