"""What the video themes share. A theme draws the page under the words (ground, photo, ornaments) and says where each
copy line goes; the words themselves are drawn here, row by row, so that the text audit sees every string.

A page is composed with its short side at SHORT and scaled to the render, so type sizes mean the same at every shape.
Tall and square pages put the photo over the words, wide ones beside them. Nothing changes the case or the characters of a line.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

from funkbox.bidi import shown

from .. import captions as C

SHORT = 1080  # the short side a page is composed at
PAGE = (SHORT, 1920)  # the default page: 9:16
NARROWEST, WIDEST_PAGE = 9 / 16, 16 / 9  # the shapes (width over height) a page is drawn for
SERIF, SANS = "DMSerifDisplay-Regular.ttf", "Inter-SemiBold.ttf"
WIDEST = 900  # the widest a row of words may be
THIN = 6  # a photo longer than this many times its width is given a margin of its own edge colour
STUDIO = 225  # a border at least this light is a white background
# A price at the end of a line, after plain space, with a word or two after it ("each", "per kg"): set apart, under the
# name. Only space may part them: a dash or colon left undrawn would no longer be the approved line.
_AMOUNT = r"(?:[\u20aa\u20ac\u00a3$]\s?\d[\d,.]*|\d[\d,.]*\s?[\u20aa\u20ac\u00a3$])"
_PRICE = re.compile(rf"^(?P<name>.*?\S)\s+(?P<price>{_AMOUNT}(?:\s+[A-Za-z]{{1,6}}){{0,2}})$")
# Words that lead into a price, or a price before it: the two belong on one row ("from 900", "900 - 1,200").
_LEADS = re.compile(
    rf"(?:\b(?:from|to|at|for|under|over|only|just|now|save|off|and|or|was)|{_AMOUNT}|[-:\u2013\u2014,;])$",
    re.IGNORECASE,
)


def page_size(width: int, height: int) -> tuple[int, int]:
    """The size a page is composed at for a render of ``width`` x ``height``."""
    if width <= height:
        return SHORT, round(SHORT * height / width)
    return round(SHORT * width / height), SHORT


@dataclass(frozen=True)
class Theme:
    """``page(pg)`` draws one shot's page and ``closing(pg)`` the end card (both on a :class:`Page`)."""

    name: str
    page: Callable
    closing: Callable
    songs: tuple[str, ...]  # scores in templates/themes/music
    description: str  # what the theme is for, shown to whoever picks one
    transitions: tuple[str, ...] = ("crossfade",)
    zoom: tuple[float, float] = (1.0, 1.035)  # how a page moves
    tones: int = 3  # how many colour sets take turns


@dataclass
class Words:
    """One copy line as drawn on a page: its rows as (start, end) offsets into the line. It answers for the text audit
    the way captions.Layout does."""

    copy_id: str
    text: str
    lines: list[tuple[int, int]]

    reconstruct = C.Layout.reconstruct

    @property
    def drawn(self) -> list[str]:
        return [self.text[a:b] for a, b in self.lines]


# What a reel's "theme_style" may set: three colours and a face.
STYLE_COLOURS = ("background", "ink", "accent")  # "ink": the words ("text" is a reel's own forbidden key)
STYLE_FONTS = {
    "serif": SERIF,
    "sans": SANS,
    "rounded": "Rubik-Medium.ttf",
    "friendly": "Fredoka-SemiBold.ttf",
    "condensed": "Oswald-SemiBold.ttf",
    "modern": "SpaceGrotesk-Bold.ttf",
}
READABLE, VISIBLE = 4.5, 3.0  # the least contrast of words, and of an accent, against what they stand on
NEAR_WHITE, NEAR_BLACK = (250, 249, 246), (20, 18, 20)


def rgb(colour: str) -> tuple[int, int, int]:
    """ "#rrggbb" as (r, g, b)."""
    return tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))


def mix(one: tuple, other: tuple, share: float) -> tuple:
    """``one`` moved ``share`` of the way to ``other``."""
    return tuple(round(a + (b - a) * share) for a, b in zip(one, other))


def readable(colour: tuple, surface: tuple, least: float) -> tuple:
    """``colour``, moved towards white or black (whichever stands out more on ``surface``) until its contrast is at
    least ``least``."""
    end = max(((255, 255, 255), (0, 0, 0)), key=lambda c: contrast(c, surface))
    share = 0.0
    made = colour
    while contrast(made, surface) < least and share < 1:
        share = min(1.0, share + 0.05)
        made = mix(colour, end, share)
    return made


@dataclass
class Page:
    """One page being composed: ``art`` under, ``ink`` (transparent) for the words, ``words`` what was written on it as
    (slot, Words)."""

    fonts: C.Fonts
    tone: int = 0
    photo: Path | None = None
    lines: dict[str, tuple[str, str]] = field(default_factory=dict)  # slot -> (copy id, text)
    before: Path | None = None
    more: list[Path] = field(default_factory=list)  # further photos
    art: Image.Image | None = None
    words: list[tuple[str, Words]] = field(default_factory=list)

    size: tuple[int, int] = PAGE
    style: dict = field(default_factory=dict)  # the reel's "theme_style"

    def colours(self, background: tuple, text: tuple, accent: tuple, on: tuple | None = None) -> tuple:
        """(background, ink, accent): the theme's own, or the reel's where it names them. ``on`` is what the words
        stand on when that is not the background. A colour the reel names keeps its hue, made lighter or darker only as
        far as it must be to read there; the theme's own give way the same. An ink and a background that the reel names
        together and that cannot be read one on the other are an error (ValueError)."""
        given = {key: rgb(value) for key, value in self.style.items() if key in STYLE_COLOURS}
        if not given:  # only a font, or nothing: the theme's colours stand exactly
            return background, text, accent
        if "ink" in given and "background" in given and contrast(given["ink"], given["background"]) < READABLE:
            raise ValueError(
                f"theme_style.ink {self.style['ink']} is hard to read on {self.style['background']}: "
                "choose two colours further apart"
            )
        background = given.get("background", background)
        surface = background if on is None else on
        ink = given.get("ink")
        if ink is not None:
            ink = readable(ink, surface, READABLE)
        elif contrast(text, surface) >= READABLE:
            ink = text
        else:  # the theme's own text cannot be read on the new colour: clean white or black, not a greyed shade
            ink = max((NEAR_WHITE, NEAR_BLACK), key=lambda c: contrast(c, surface))
        return background, ink, readable(given.get("accent", accent), surface, VISIBLE)

    def __post_init__(self) -> None:
        self.ink = Image.new("RGBA", self.size, (0, 0, 0, 0))

    # ---- where things go on a page of this shape ----
    @property
    def w(self) -> int:
        return self.size[0]

    @property
    def h(self) -> int:
        return self.size[1]

    @property
    def wide(self) -> bool:
        return self.w > self.h * 1.2

    @property
    def story(self) -> bool:
        """A full-height page, where apps lay their own controls over the top and bottom."""
        return self.h > self.w * 1.6

    @property
    def top(self) -> int:
        return 170 if self.story else 70

    @property
    def bottom(self) -> int:
        return self.h - (440 if self.story else 70)

    @property
    def side(self) -> int:
        return 90 if self.wide else 60

    @property
    def middle(self) -> float:
        return self.w / 2

    @property
    def min_px(self) -> int:
        """The engine's smallest readable type on this page."""
        return math.ceil(C.MIN_SIZE * self.h)

    @property
    def room(self) -> int:
        """How tall the words under or beside a photo may be before their type is made smaller."""
        tall = self.bottom - self.top
        return tall if self.wide else round(tall * 0.32)

    def column(self, share: float = 0.56, gap: int = 60) -> tuple[int, int]:
        """(left, right) of the words' column: beside the photo on a wide page (which takes ``share``), else across."""
        return (round(self.w * share) + gap if self.wide else self.side), self.w - self.side

    def zones(self, height: int, share: float = 0.56, gap: int = 50) -> tuple[tuple, int]:
        """(photo box, top of the words) for words ``height`` tall."""
        if self.wide:
            return (self.side, self.top, round(self.w * share), self.bottom), round((self.h - height) / 2)
        y = self.bottom - height
        return (self.side, self.top, self.w - self.side, y - gap), y

    def text(self, slot: str) -> str:
        return self.lines[slot][1]

    @property
    def items(self) -> list[str]:
        """The slots of the further rows, in order."""
        return sorted((s for s in self.lines if s.startswith("item")), key=lambda s: int(s[4:]))

    def face(self, name: str, size: int, text: str) -> ImageFont.FreeTypeFont:
        """The theme's font ``name`` (or the one the reel's style names), or the brand's fallback when it lacks a
        character of ``text``."""
        if "font" in self.style:
            name = STYLE_FONTS[self.style["font"]]
        fonts = C.Fonts(_font_path(name), _font_path(name), self.fonts.fallback)
        return ImageFont.truetype(str(fonts.path_for("caption", text)), size)

    shown = staticmethod(shown)  # right-to-left text in display order

    def wrote(self, slot: str, lines: list[tuple[int, int]]) -> None:
        cid, text = self.lines[slot]
        self.words.append((slot, Words(cid, text, lines)))


def _font_path(name: str) -> Path:
    from funkbox import fonts as fontsmod

    return fontsmod.resolve(f"fonts/{name}", None)


def split_price(text: str) -> int | None:
    """Where the price of ``text`` starts, or None when it does not end on one plain price."""
    found = _PRICE.match(text.strip())
    if not found or "\n" in text or _LEADS.search(found["name"]):
        return None
    return text.index(found["price"], len(found["name"]))


# ---- words ----------------------------------------------------------------------------------------------------------


def _rows(text: str, font, widest: float) -> tuple[list[tuple[int, int]], bool]:
    """Rows of ``text`` no wider than ``widest``, their lengths evened out so that no word is left alone under a long
    row. The bool says whether every word fits a row."""
    rows, ok = C.wrap(text, font, widest)
    measure = widest
    while len(rows) > 1:
        measure -= 30
        narrower, _ = C.wrap(text, font, measure)
        if len(narrower) > len(rows) or measure < 200:
            break
        rows = narrower
    return rows, ok


def fitted_rows(pg: Page, name: str, text: str, size: int, most_rows: int = 4, widest: float = WIDEST):
    """(font, rows, size) that hold ``text``: smaller until no row is too wide and there are not too many."""
    size = max(size, pg.min_px)
    while True:
        font = pg.face(name, size, text)
        rows, ok = _rows(text, font, widest)
        if ok and (len(rows) <= most_rows or size <= pg.min_px):
            return font, rows, size
        if size <= pg.min_px:
            raise C.CaptionFitError(f"text {text!r}: a word is wider than the page at the minimum size")
        size = max(pg.min_px, size - 4)


def _draw(draw, x: float, y: float, text: str, font, colour, anchor: str) -> None:
    draw.text((x, y), shown(text), font=font, fill=(*colour[:3], 255), anchor=anchor)


def spaced(
    pg: Page,
    text: str,
    size: int,
    y: float,
    colour,
    *,
    name: str = SANS,
    spacing: int = 4,
    middle: float | None = None,
    left: float | None = None,
    widest: float | None = None,
) -> None:
    """One row on the baseline ``y``, its letters set apart (right-to-left text is left unspaced); smaller until it
    fits. Centred, or from ``left``."""
    if C._has_rtl(text):
        spacing = 0
    size = max(size, pg.min_px)
    middle = pg.middle if middle is None else middle
    widest = min(WIDEST, pg.w - 2 * pg.side) if widest is None else widest
    while True:
        font = pg.face(name, size, text)
        width = font.getlength(text) + spacing * (len(text) - 1)
        if width <= widest:
            break
        if size <= pg.min_px:
            raise C.CaptionFitError(f"text {text!r} does not fit one row at the minimum size")
        size = max(pg.min_px, size - 2)
    draw = ImageDraw.Draw(pg.ink)
    x = middle - width / 2 if left is None else left
    if not spacing:
        _draw(draw, x, y, text, font, colour, "ls")
        return
    for sign in text:
        _draw(draw, x, y, sign, font, colour, "ls")
        x += font.getlength(sign) + spacing


def rule(half: int = 44, thick: int = 2) -> Callable:
    """A short line between a name and its price."""

    def put(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((middle - half, y, middle + half, y + thick), fill=colour)

    return put


def block(
    pg: Page,
    slot: str,
    size: int,
    *,
    font: str = SERIF,
    price_font: str = SANS,
    price_size: int = 62,
    under: int = 128,
    foot: int = 44,
    rows: int = 4,
    widest: float | None = None,
    spacing: int = 4,
    left: float | None = None,
    middle: float | None = None,
    tall: float | None = None,
):
    """(height, put) for the copy line of ``slot``. ``put(made, top, ink, accent, mark)`` draws it from ``top``: the
    rows, then ``mark`` (see rule) and the price ``under`` the last row; without a price the mark ends ``foot`` under it.
    The type is made smaller until the whole is no higher than ``tall`` or reaches the engine's minimum."""
    if slot not in pg.lines:  # a shot without a line: the page is its picture alone
        return 0, lambda *_: None
    text = pg.text(slot)
    middle = pg.middle if middle is None else middle
    widest = min(WIDEST, pg.w - 2 * pg.side) if widest is None else widest
    cut = split_price(text)
    name = text[:cut].rstrip() if cut is not None else text
    while True:
        chosen_font, lines, size = fitted_rows(pg, font, name, size, rows, widest)
        step = round(size * 1.18)
        last = size + step * (len(lines) - 1)  # the last row's baseline, from the top
        height = last + (under if cut is not None else foot)
        if not tall or height <= tall or size <= pg.min_px:
            break
        size = max(pg.min_px, size - 4)
    if height > pg.bottom - pg.top:
        raise C.CaptionFitError(f"copy {pg.lines[slot][0]!r}: the text is taller than the page; shorten the line")

    def put(made, top: float, ink, accent, mark: Callable | None = None) -> None:
        pen = ImageDraw.Draw(pg.ink)
        for number, (a, b) in enumerate(lines):
            x = left if left is not None else middle
            _draw(pen, x, top + size + number * step, text[a:b], chosen_font, ink, "ls" if left is not None else "ms")
        if mark:
            mark(made, ImageDraw.Draw(made), middle, top + last + 42, accent)
        if cut is not None:
            price = text[cut:].rstrip()
            spaced(
                pg,
                price,
                price_size,
                top + last + under,
                accent,
                name=price_font,
                spacing=spacing,
                middle=middle,
                left=left,
                widest=widest,
            )
            pg.wrote(slot, lines + [(cut, cut + len(price))])
        else:
            pg.wrote(slot, lines)

    return height, put


def one_row(pg: Page, slot: str, size: int, y: float, colour, *, name: str = SANS, spacing: int = 2) -> None:
    """The line of ``slot`` (the address, a tag) as one row on the baseline ``y``."""
    text = pg.text(slot)
    spaced(pg, text, size, y, colour, name=name, spacing=spacing)
    pg.wrote(slot, [(0, len(text))])


# ---- photos ---------------------------------------------------------------------------------------------------------


def contrast(one, other) -> float:
    """How far apart two colours are to the eye, 1 to 21 (WCAG)."""

    def light(colour) -> float:
        parts = [value / 255 for value in colour]
        parts = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def border(photo) -> tuple:
    """The colour round the photo's edge."""

    width, height = photo.size
    edge = max(2, width // 40)
    strips = [
        photo.crop(box)
        for box in (
            (0, 0, width, edge),
            (0, height - edge, width, height),
            (0, 0, edge, height),
            (width - edge, 0, width, height),
        )
    ]
    medians = [ImageStat.Stat(strip).median for strip in strips]
    return tuple(int(sum(median[band] for median in medians) / len(medians)) for band in range(3))


def trimmed(photo):
    """Without the flat black bars some shop photos carry."""

    corner = photo.getpixel((2, 2))
    if max(corner) > 24:
        return photo
    flat = Image.new("RGB", photo.size, corner)
    box = ImageChops.difference(photo, flat).convert("L").point(lambda value: 255 if value > 30 else 0).getbbox()
    inset = 6  # the bar's soft edge would show as a hairline
    if not box or box[2] - box[0] <= 4 * inset or box[3] - box[1] <= 4 * inset:
        return photo
    cut = photo.crop((box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset))
    return cut if min(border(cut)) >= STUDIO else photo  # only bars round a white photo: a dark photo is left whole


def opened(source: Path, behind: tuple = (255, 255, 255)):
    """The photo upright, what is see-through in it made ``behind`` (dark where the artwork is itself white), without
    black bars, and neither so small that its border cannot be read nor so thin that it cannot be framed."""

    most = 4000  # no side needs more, and a thin one enlarged to fill would otherwise take gigabytes
    with Image.open(source) as held:
        photo = ImageOps.exif_transpose(held)
        if photo.mode in ("RGBA", "LA", "PA") or "transparency" in photo.info:
            photo = photo.convert("RGBA")
            solid = photo.getchannel("A").point(lambda value: 255 if value > 127 else 0)
            white = (
                solid.getbbox()
                and border(solid.convert("RGB"))[0] == 0  # artwork on nothing, not a card
                and ImageStat.Stat(photo.convert("L"), solid).mean[0] > 225
            )
            under = Image.new("RGBA", photo.size, (44, 37, 28, 255) if white else (*behind, 255))
            photo = Image.alpha_composite(under, photo)
        photo = photo.convert("RGB")
    if max(photo.size) > most:
        photo.thumbnail((most, most))
    if min(photo.size) < 8:
        photo = photo.resize((max(8, photo.width), max(8, photo.height)))
    photo = trimmed(photo)
    wide, high = max(photo.width, -(-photo.height // THIN)), max(photo.height, -(-photo.width // THIN))
    if (wide, high) != photo.size:
        framed = Image.new("RGB", (wide, high), border(photo))
        framed.paste(photo, ((wide - photo.width) // 2, (high - photo.height) // 2))
        photo = framed
    return photo


def resized(photo, width: float, height: float, most: float = 2.6):
    """The whole photo as large as ``width`` by ``height`` holds it, a small one not blown up further than ``most``."""

    scale = min(width / photo.width, height / photo.height, most)
    return photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.LANCZOS)


def placed(front, box: tuple) -> tuple[int, int]:
    """Where ``front`` goes to stand in the middle of ``box``."""
    return (box[0] + box[2] - front.width) // 2, (box[1] + box[3] - front.height) // 2


def whole(photo, box: tuple, most: float = 2.6):
    """(front, at): the whole photo as large as ``box`` holds it, in its middle."""
    front = resized(photo, box[2] - box[0], box[3] - box[1], most)
    return front, placed(front, box)


KEPT = 0.65  # the least of a wide photo's width that a tall page keeps


def closer(pg: Page, photo, box: tuple):
    """On a tall page, ``photo`` with its sides trimmed so that it stands larger in ``box``: towards the box's shape, but
    never keeping less than KEPT of the width, and keeping the stretch with the most detail in it, colourful detail
    counting for more. Elsewhere, and when
    the photo is not much wider than the box, the photo as it is."""
    if pg.h < pg.w * 1.2:
        return photo
    shape = photo.width / photo.height
    want = max((box[2] - box[0]) / (box[3] - box[1]), shape * KEPT)
    if want >= shape * 0.98:
        return photo
    wide = round(photo.height * want)
    across = 200
    small = photo.convert("RGB").resize((across, max(8, round(across / shape))))
    inside = (1, 1, across - 1, small.height - 1)  # the rim is not detail
    edges = small.convert("L").filter(ImageFilter.FIND_EDGES).crop(inside)
    _, saturation, value = small.convert("HSV").crop(inside).split()
    vivid = ImageChops.multiply(saturation, value).point(lambda v: min(255, v + 40))  # grey detail still counts
    detail = list(ImageChops.multiply(edges, vivid).convert("F").resize((across - 2, 1), Image.BOX).getdata())
    span = max(1, round((across - 2) * wide / photo.width))
    starts = range(across - 2 - span + 1)
    middle = (across - 2 - span) / 2
    best = max(starts, key=lambda at: (sum(detail[at : at + span]), -abs(at - middle)))
    left = min(photo.width - wide, round(best * photo.width / (across - 2)))
    return photo.crop((left, 0, left + wide, photo.height))


def filling(photo, box: tuple):
    """The photo cut to fill ``box``, its middle kept."""
    return ImageOps.fit(photo, (box[2] - box[0], box[3] - box[1]), Image.LANCZOS)


def rounded(made, front, at: tuple, radius: int) -> None:
    """``front`` pasted at ``at`` with smooth round corners."""

    mask = Image.new("L", (front.width * 3, front.height * 3), 0)
    radius = min(radius, min(front.size) // 2)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius * 3, fill=255)
    made.paste(front, at, mask.resize(front.size, Image.LANCZOS))


def shadow(made, box: tuple, radius: int, *, drop: int = 24, soft: int = 24, depth: int = 110) -> None:
    """A soft shadow under what will be drawn at ``box``."""

    shade = Image.new("L", made.size, 0)
    ImageDraw.Draw(shade).rounded_rectangle(
        (box[0] + 6, box[1] + drop, box[2] - 6, box[3] + drop - 4), radius, fill=depth
    )
    made.paste((20, 12, 8), (0, 0), shade.filter(ImageFilter.GaussianBlur(soft)))


# ---- drawn shapes ---------------------------------------------------------------------------------------------------


def paint(made, box: tuple, colour, shape: Callable) -> None:
    """``colour`` through a shape drawn three times too large, so that its curves are smooth. ``shape(draw, p)`` draws on
    a mask of ``box``; ``p`` turns page points into the mask's."""

    left, top, right, bottom = (round(value) for value in box)
    large = Image.new("L", ((right - left) * 3, (bottom - top) * 3), 0)
    shape(ImageDraw.Draw(large), lambda *points: [(value - (left, top)[at % 2]) * 3 for at, value in enumerate(points)])
    made.paste(colour, (left, top), large.resize((right - left, bottom - top), Image.LANCZOS))


def arch(made, box: tuple, colour, inset: float = 0) -> None:
    """An arched window: half a circle on a rectangle."""
    left, top, right, bottom = box
    low, high, radius = left + inset, right - inset, (right - left) / 2 - inset

    def shape(draw, p) -> None:
        draw.pieslice(p(low, top + inset, high, top + inset + 2 * radius), 180, 360, fill=255)
        draw.rectangle(p(low, top + inset + radius - 1, high, bottom - inset), fill=255)

    paint(made, box, colour, shape)


def dots(made, draw, middle: float, y: float, colour) -> None:
    """Three small dots between a name and its price."""
    for step in (-30, 0, 30):
        paint(
            made,
            (middle + step - 7, y - 4, middle + step + 7, y + 10),
            colour,
            lambda pen, p, x=middle + step: pen.ellipse(p(x - 6, y - 3, x + 6, y + 9), fill=255),
        )


def closing_words(
    pg: Page,
    made,
    ink,
    accent,
    *,
    font: str = SERIF,
    size: int = 112,
    middle: float = 0.45,
    widest: float | None = None,
    mark: Callable | None = None,
    left: float | None = None,
    address_at: float | None = None,
    address_ink=None,
) -> None:
    """The closing line, a second line ("sub") and the address ("url") under it when there are, the three together about
    ``middle`` of the page's height. ``address_at`` is a fixed baseline for the address, as a share of the height."""
    widest = min(WIDEST, pg.w - 2 * pg.side - 60) if widest is None else widest
    each = round((pg.bottom - pg.top) * 0.55)
    set_ = {"font": font, "widest": widest, "left": left}
    height, put = block(pg, "headline", size, foot=70, tall=each, **set_)
    more, put_sub = block(pg, "sub", pg.min_px + 10, foot=20, rows=3, tall=each // 2, **set_)
    address = 110 if "url" in pg.lines and not address_at else 0
    total = height + (30 + more if more else 0) + address
    top = max(pg.top, min(pg.h * middle - total / 2, pg.bottom - total))
    put(made, top, ink, accent, mark or rule(60))
    under = top + height
    if more:
        put_sub(made, under + 30, ink, accent)
        under += 30 + more
    if "url" in pg.lines:
        y = pg.h * address_at if address_at else under + address
        text = pg.text("url")
        spaced(pg, text, pg.min_px, y, address_ink or ink, spacing=2, left=left, widest=widest)
        pg.wrote("url", [(0, len(text))])
