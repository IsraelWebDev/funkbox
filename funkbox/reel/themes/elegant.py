"""The "elegant" theme, for something fine or personal: each photo on its own quiet page, a serif name, a gold rule and
a spaced price, with no boxes. It moves slowly and fades from one page to the next."""

from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import PAGE, STUDIO, TOP, Page, Theme, block, border, closing_words, contrast, opened, resized, rule

# Page tones that take turns from video to video: (paper, ink, gold).
TONES = (
    ((245, 240, 231), (44, 37, 28), (146, 112, 50)),
    ((240, 240, 237), (36, 38, 40), (132, 108, 62)),
    ((243, 234, 221), (58, 40, 26), (150, 104, 48)),
)
LIGHT, PALE_GOLD = (242, 235, 222), (205, 176, 118)  # on a page taken from a dark photo
PALE = 150  # a border lighter than this on average becomes the page's own colour; a darker one, a deeper page
PHOTO_WIDTH, WORDS_GAP = 1000, 60


def _placed(photo, paper, height: int):
    """(page, the colour the words stand on, whether that is light) with the photo in the ``height`` above its words. A
    white background disappears into the paper, the piece shown at a like size whatever room its photo left round it; any
    other photo fades, whole, into the colour of its own edges, deepened where that is dark."""
    edge = border(photo)
    studio = min(edge) >= STUDIO
    if studio:
        lightest = min(edge) - 6
        photo = photo.point(lambda value: min(255, round(value * 255 / lightest)))
        piece = (
            photo.convert("L")
            .point(lambda value: 255 if value < 238 else 0)
            .filter(ImageFilter.MedianFilter(5))
            .getbbox()
        )
        if piece:
            room = int(max(piece[2] - piece[0], piece[3] - piece[1]) * 0.12)
            photo = photo.crop(
                (
                    max(0, piece[0] - room),
                    max(0, piece[1] - room),
                    min(photo.width, piece[2] + room),
                    min(photo.height, piece[3] + room),
                )
            )
    front = resized(photo, PHOTO_WIDTH, height, 2.6 if studio else 100)
    at = ((PAGE[0] - front.width) // 2, TOP + (height - front.height) // 2)
    if studio:
        layer = Image.new("RGB", PAGE, (255, 255, 255))
        layer.paste(front, at)
        return ImageChops.multiply(Image.new("RGB", PAGE, paper), layer), paper, True
    pale = sum(edge) / 3 > PALE
    tone = edge if pale else tuple(int(band * 0.42) for band in edge)
    made = Image.new("RGB", PAGE, tone)
    soft = max(2, min(front.size) // 24)
    mask = Image.new("L", front.size, 0)
    ImageDraw.Draw(mask).rectangle((soft, soft, front.width - soft, front.height - soft), fill=255)
    made.paste(front, at, mask.filter(ImageFilter.GaussianBlur(soft / 2)))
    return made, tone, pale


def page(pg: Page) -> None:
    paper, ink, gold = TONES[pg.tone]
    height, put = block(pg, "caption", 72 if pg.photo else 96)
    if pg.photo is None:
        pg.art = Image.new("RGB", PAGE, paper)
        put(pg.art, 920 - height / 2, ink, gold, rule())
    else:
        top = 1480 - height
        pg.art, tone, light = _placed(opened(pg.photo), paper, int(top) - WORDS_GAP - TOP)
        # the gold is made for the paper: on a backdrop it would fade into, the price is in ink
        ink, gold = (ink, gold if contrast(gold, tone) >= 3 else ink) if light else (LIGHT, PALE_GOLD)
        put(pg.art, top, ink, gold, rule())


def closing(pg: Page) -> None:
    paper, ink, gold = TONES[pg.tone]
    pg.art = Image.new("RGB", PAGE, paper)
    closing_words(pg, pg.art, ink, gold, address_ink=ink)


THEME = Theme(
    "elegant",
    page,
    closing,
    songs=("harp", "soft-piano", "strings"),
    description="something fine, quiet or personal: jewellery, a wedding, fine dining",
)
