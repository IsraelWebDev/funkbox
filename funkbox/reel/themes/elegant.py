"""The "elegant" theme, for something fine or personal: each photo on its own quiet page, a serif name, a gold rule and
a spaced price, with no boxes. It moves slowly and fades from one page to the next."""

from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import STUDIO, Page, Theme, block, border, closer, closing_words, contrast, opened, rule, whole

# Page tones that take turns from video to video: (paper, ink, gold).
TONES = (
    ((245, 240, 231), (44, 37, 28), (146, 112, 50)),
    ((240, 240, 237), (36, 38, 40), (132, 108, 62)),
    ((243, 234, 221), (58, 40, 26), (150, 104, 48)),
)
LIGHT, PALE_GOLD = (242, 235, 222), (205, 176, 118)  # on a page taken from a dark photo
PALE = 150  # a border lighter than this on average becomes the page's own colour; a darker one, a deeper page
FRAME = 34  # the gold keyline's distance from the page's edge


def _placed(pg: Page, photo, paper, box: tuple):
    """(page, the colour the words stand on, whether that is light) with the photo in ``box`` of a page of ``size``. A
    white background disappears into the paper, the piece shown at a like size whatever room its photo left round it; any
    other photo fades, whole, into the colour of its own edges, deepened where that is dark."""
    size = pg.size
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
    front, at = whole(photo if studio else closer(pg, photo, box), box, 2.6 if studio else 100)
    if studio:
        layer = Image.new("RGB", size, (255, 255, 255))
        layer.paste(front, at)
        return ImageChops.multiply(Image.new("RGB", size, paper), layer), paper, True
    pale = sum(edge) / 3 > PALE
    tone = edge if pale else tuple(int(band * 0.42) for band in edge)
    made = Image.new("RGB", size, tone)
    soft = max(2, min(front.size) // 24)
    mask = Image.new("L", front.size, 0)
    ImageDraw.Draw(mask).rectangle((soft, soft, front.width - soft, front.height - soft), fill=255)
    made.paste(front, at, mask.filter(ImageFilter.GaussianBlur(soft / 2)))
    return made, tone, pale


def _frame(pg: Page, gold) -> None:
    draw = ImageDraw.Draw(pg.art)
    for inset, thick in ((FRAME, 3), (FRAME + 12, 1)):
        draw.rectangle((inset, inset, pg.w - inset - 1, pg.h - inset - 1), outline=gold, width=thick)


def page(pg: Page) -> None:
    paper, ink, gold = pg.colours(*TONES[pg.tone])
    left, right = pg.column()
    height, put = block(
        pg,
        "caption",
        72 if pg.photo else 96,
        widest=min(900, right - left - 40),
        middle=(left + right) / 2 if pg.photo else None,
        tall=pg.room if pg.photo else None,
    )
    if pg.photo is None:
        pg.art = Image.new("RGB", pg.size, paper)
        put(pg.art, pg.h * 0.48 - height / 2, ink, gold, rule())
    else:
        box, top = pg.zones(height, gap=60)
        box = (box[0] + 30, box[1], box[2] - 30, box[3])  # the mount: room between the picture and the frame
        if "background" in pg.style:  # the colour asked for, not one taken from the photo
            front, at = whole(closer(pg, opened(pg.photo), box), box, 100)
            pg.art, tone, light = Image.new("RGB", pg.size, paper), paper, True
            pg.art.paste(front, at)
        else:
            pg.art, tone, light = _placed(pg, opened(pg.photo), paper, box)
        # the gold is made for the paper: on a backdrop it would fade into, the price is in ink
        if pg.style:
            _, ink, gold = pg.colours(tone, ink if light else LIGHT, gold if light else PALE_GOLD)
        else:
            ink, gold = (ink, gold if contrast(gold, tone) >= 3 else ink) if light else (LIGHT, PALE_GOLD)
        put(pg.art, top, ink, gold, rule())
    _frame(pg, gold)


def closing(pg: Page) -> None:
    paper, ink, gold = pg.colours(*TONES[pg.tone])
    pg.art = Image.new("RGB", pg.size, paper)
    _frame(pg, gold)
    closing_words(pg, pg.art, ink, gold, address_ink=ink)


THEME = Theme(
    "elegant",
    page,
    closing,
    songs=("harp", "soft-piano", "strings"),
    description="something fine, quiet or personal: jewellery, a wedding, fine dining",
)
