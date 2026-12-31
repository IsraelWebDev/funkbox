"""The "proof" (before and after) theme, for cleaning, gardens, detailing, renovation and the like. A shot says which
photo came first with "theme_before", and the tags on the photos ("Before", "After") are approved copy lines like any
other: nothing is called a before or an after that was not written so."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .base import SANS, Page, Theme, block, closer, closing_words, contrast, opened, whole

WHITE, INK = (250, 250, 249), (30, 33, 36)
ACCENTS = ((18, 122, 96), (28, 92, 180), (172, 74, 32))  # taking turns from video to video


def _corners(made, box: tuple, colour, out: int = 16, long: int = 70, thick: int = 10) -> None:
    """Brackets round the four corners of ``box``."""
    draw = ImageDraw.Draw(made)
    left, top, right, bottom = box[0] - out, box[1] - out, box[2] + out, box[3] + out
    for x, dx in ((left, 1), (right, -1)):
        for y, dy in ((top, 1), (bottom, -1)):
            for across, down in ((long, thick), (thick, long)):
                ends = (x, x + dx * across), (y, y + dy * down)
                draw.rectangle((min(ends[0]), min(ends[1]), max(ends[0]), max(ends[1])), fill=colour)


def _shown(pg: Page, photo, box: tuple, slot: str, fill) -> None:
    """The photo in ``box`` with brackets round it, the line of ``slot`` (when there is one) as a tag on its bottom
    left. In a before and after nothing is cut off: a comparison has to show both pictures entire."""
    front, at = whole(photo if pg.before else closer(pg, photo, box), box)
    pg.art.paste(front, at)
    box = (at[0], at[1], at[0] + front.width, at[1] + front.height)
    _corners(pg.art, box, fill)
    if slot not in pg.lines:
        return
    text = pg.text(slot)
    font = pg.face(SANS, pg.min_px, text)
    wide, tall = font.getlength(text) + 64, round(pg.min_px * 1.6)
    if wide > box[2] - box[0]:
        raise ValueError(f"copy {pg.lines[slot][0]!r}: a photo tag must be short; this one is wider than its photo")
    x, y = box[0], box[3] - tall
    ImageDraw.Draw(pg.art).rectangle((x, y, x + wide, y + tall), fill=fill)
    ImageDraw.Draw(pg.ink).text(
        (x + 32, y + tall / 2),
        pg.shown(text),
        font=font,
        fill=(*max((WHITE, INK), key=lambda c: contrast(c, fill)), 255),
        anchor="lm",
    )
    pg.wrote(slot, [(0, len(text))])


def _stripe(made, accent) -> None:
    ImageDraw.Draw(made).rectangle((0, 0, made.width, 22), fill=accent)


def _bar(left: float):
    def put(made, draw, middle: float, y: float, colour) -> None:
        draw.rectangle((left, y, left + 140, y + 8), fill=colour)

    return put


def page(pg: Page) -> None:
    ground, ink, accent = pg.colours(WHITE, INK, ACCENTS[pg.tone])
    pg.art = Image.new("RGB", pg.size, ground)
    _stripe(pg.art, accent)
    photo = pg.photo
    left, right = pg.column(0.64) if photo else (90, pg.w - 90)
    left = max(left, 80)
    height, put = block(
        pg,
        "caption",
        66 if photo else 90,
        font=SANS,
        under=120,
        rows=4 if photo else 6,
        widest=min(900, right - left),
        left=left,
        tall=pg.room if photo else None,
    )
    if photo is None:
        put(pg.art, pg.h * 0.47 - height / 2, ink, accent, _bar(left))
        return
    box, top = pg.zones(height, 0.64, gap=60)
    box = (box[0] + 20, box[1] + 10, box[2] - 20, box[3])
    if pg.before:  # equal halves: side by side when there is the width, else one over the other
        gap = 44
        if box[2] - box[0] >= box[3] - box[1]:
            half = (box[2] - box[0] - gap) // 2
            first = (box[0], box[1], box[0] + half, box[3])
            second = (box[2] - half, box[1], box[2], box[3])
        else:
            half = (box[3] - box[1] - gap) // 2
            first = (box[0], box[1], box[2], box[1] + half)
            second = (box[0], box[3] - half, box[2], box[3])
        _shown(pg, opened(pg.before), first, "before_tag", INK)
        _shown(pg, opened(photo), second, "tag", accent)
    else:
        _shown(pg, opened(photo), box, "tag", accent)
    put(pg.art, top, ink, accent, _bar(left))


def closing(pg: Page) -> None:
    ground, ink, accent = pg.colours(WHITE, INK, ACCENTS[pg.tone])
    pg.art = Image.new("RGB", pg.size, ground)
    _stripe(pg.art, accent)
    closing_words(
        pg,
        pg.art,
        ink,
        accent,
        font=SANS,
        size=92,
        left=90,
        widest=min(900, pg.w - 180),
        mark=_bar(90),
        address_ink=accent,
    )


THEME = Theme(
    "proof",
    page,
    closing,
    songs=("proof-steady", "proof-bright"),
    transitions=("push",),
    zoom=(1.0, 1.02),
    description="before and after: cleaning, gardens, detailing, renovation",
)
