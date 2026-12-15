"""Caption styles, wrapping and reveal animations.

Text is laid out ONCE from the full copy line (wrap on spaces only, never inside a word, no
hyphenation, never below 0.032 x frame height, never truncated). Reveals then show a prefix of
that fixed layout, so a typewriter frame is exactly ``text[:n]`` drawn on the final layout.
Nothing here transforms case or touches characters.
"""

from __future__ import annotations

import difflib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from funkbox.config import ROOT as FUNKBOX

from .schema import HEX_RE, Brand, parse_highlight

MIN_SIZE = 0.032  # of frame height; below this the validator errors
AUTO_SIZE_BIG, AUTO_SIZE_SMALL = 0.062, 0.046  # of frame height, at <= AUTO_N_SHORT / >= AUTO_N_LONG chars
AUTO_N_SHORT, AUTO_N_LONG = 14, 40
AUTO_CPS_SHARE = 0.55  # of the shot the "auto" typewriter reveal takes
AUTO_CPS_MIN, AUTO_CPS_MAX = 14.0, 40.0
DEFAULT_CPS = 28.0  # when cps is "auto" but no shot duration is known
SAFE_TOP, SAFE_BOTTOM = 0.14, 0.22  # reels safe area
LAND_TOP, LAND_BOTTOM = 0.07, 0.12  # landscape safe area (player controls)
CAPTION_DELAY = 0.1  # seconds after the shot starts
HOOK_SECONDS = 0.8  # the hook title shows for this long from the start of the reel
HOOK_SIZE = 1.4  # the hook title is this many times the caption's size
NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
TEMPLATES = FUNKBOX / "templates"

_STYLE_KEYS = {
    "font",
    "highlight",
    "size",
    "color",
    "box",
    "box_alpha",
    "padding",
    "max_width",
    "line_height",
    "align",
    "scale_in",
    "stroke",
    "stroke_color",
    "shadow",
    "accent",
    "cursor",
    "cps",
    "x",
    "y",
    "gap",
}


class CaptionFitError(ValueError):
    """The text cannot fit at the minimum size (carries the copy id)."""


@dataclass(frozen=True)
class Style:
    font: str = "caption"  # "caption" | "display" (brand fonts)
    size: float | str = 0.05  # font px / frame height, or "auto" (see effective_size)
    color: str = "text"  # brand key (primary|secondary|text) or #rrggbb
    box: str | None = "primary"
    box_alpha: float = 1.0
    padding: float = 0.6  # em
    max_width: float = 0.82  # of frame width
    line_height: float = 1.1
    align: str = "center"  # alignment of lines inside the block
    scale_in: float = 0.15  # seconds
    stroke: float = 0.0  # em
    stroke_color: str = "secondary"
    shadow: float = 0.0  # em offset
    accent: str | None = None  # left accent bar colour
    cursor: bool = False
    cps: float | str = 28.0  # chars/second of the typewriter, or "auto" (see effective_cps)
    x: float | None = None  # left edge (fraction of width); None = centred
    y: float | None = None  # top (fraction of height); None = anchored
    gap: float = 0.0
    highlight: tuple | None = None  # (colour, radius) of the word pill, from parse_highlight


def parse_style(d: dict, where: str = "style") -> Style:
    if not isinstance(d, dict):
        raise ValueError(f"{where}: must be an object")
    if any(k in d for k in ("text_transform", "uppercase", "lowercase", "capitalize", "case")):
        raise ValueError(f"{where}: styles may not transform case; write the copy in its final case")
    bad = [k for k in d if k not in _STYLE_KEYS]
    if bad:
        raise ValueError(f"{where}: unknown keys {bad}")
    s = Style(**d)
    s = replace(s, highlight=parse_highlight(d.get("highlight"), f"{where}.highlight"))
    if s.font not in ("caption", "display"):
        raise ValueError(f"{where}: font must be 'caption' or 'display'")
    if s.align not in ("left", "center"):
        raise ValueError(f"{where}: align must be left|center")
    for k in ("color", "stroke_color", "accent"):
        v = getattr(s, k)
        if v is not None and v not in ("primary", "secondary", "text") and not HEX_RE.match(str(v)):
            raise ValueError(f"{where}: {k}={v!r} must be primary|secondary|text or #rrggbb")
    if s.box is not None and s.box not in ("primary", "secondary", "text", "auto") and not HEX_RE.match(str(s.box)):
        raise ValueError(f"{where}: box={s.box!r} must be primary|secondary|text|auto or #rrggbb")
    for k in ("size", "cps"):
        v = getattr(s, k)
        if v != "auto" and not isinstance(v, (int, float)):
            raise ValueError(f"{where}: {k}={v!r} must be a number or 'auto'")
    return s


def effective_size(style: Style, text: str) -> float:
    """The numeric size of ``style`` for a line of ``text``. ``"auto"`` scales with the line's length:
    linear between 0.062 of frame height at 14 characters or fewer and 0.046 at 40 or more, clamped to
    that range (the caller still never goes below MIN_SIZE)."""
    if style.size == "auto":
        n = len(text)
        if n <= AUTO_N_SHORT:
            return AUTO_SIZE_BIG
        if n >= AUTO_N_LONG:
            return AUTO_SIZE_SMALL
        f = (n - AUTO_N_SHORT) / (AUTO_N_LONG - AUTO_N_SHORT)
        return AUTO_SIZE_BIG - (AUTO_SIZE_BIG - AUTO_SIZE_SMALL) * f
    return float(style.size)


def effective_cps(style: Style, text: str, span: float | None = None) -> float:
    """The numeric cps of ``style`` for a line of ``text``. ``"auto"`` finishes the typewriter reveal in
    about 55% of the shot: cps = characters / (0.55 * span), clamped to 14..40. Without a shot duration
    (span None) it falls back to the fixed 28."""
    if style.cps == "auto":
        if span is None or span <= 0:
            return DEFAULT_CPS
        return min(AUTO_CPS_MAX, max(AUTO_CPS_MIN, len(text) / (AUTO_CPS_SHARE * span)))
    return float(style.cps)


def list_styles() -> list[str]:
    return sorted(p.stem for p in (TEMPLATES / "captions").glob("*.json"))


def load_style(name: str) -> Style:
    if not NAME_RE.match(name or ""):
        raise ValueError(f"bad caption style name {name!r}")
    p = TEMPLATES / "captions" / f"{name}.json"
    if not p.exists():
        raise ValueError(f"unknown caption style {name!r}; have {list_styles()}")
    return parse_style(json.loads(p.read_text(encoding="utf-8")), f"templates/captions/{name}.json")


# --------------------------------------------------------------------------- #
class GlyphError(ValueError):
    """The text has characters neither the chosen font nor the fallback can draw."""


@dataclass
class Fonts:
    caption: Path
    display: Path
    fallback: Path | None = None

    def path_for(self, which: str, text: str | None = None) -> Path:
        """The font that draws ``text`` in slot ``which``: the slot's font if it has every glyph, else the fallback
        if IT has every glyph. Anything else raises GlyphError naming the characters, so text is never drawn as
        empty boxes. (The choice is per text block: a block is drawn in one font.)"""
        from .. import fonts as fontsmod

        main = self.caption if which == "caption" else self.display
        if text is None:
            return main
        miss = fontsmod.missing(main, text)
        if not miss:
            return main
        if self.fallback is not None:
            if not fontsmod.missing(self.fallback, text):
                return self.fallback
            miss = [c for c in miss if c in fontsmod.missing(self.fallback, text)]
            raise GlyphError(
                f"neither the {which} font ({main.name}) nor the fallback ({self.fallback.name}) has "
                f"{fontsmod.describe(miss)}; pick a font that covers them"
            )
        raise GlyphError(
            f"the {which} font ({main.name}) has no glyph for {fontsmod.describe(miss)}; set "
            f"brand.font_fallback (e.g. 'Rubik:700' for Hebrew) or use a font that covers them"
        )

    def get(self, which: str, px: int, text: str | None = None) -> ImageFont.FreeTypeFont:
        return _font(str(self.path_for(which, text)), px)


DEFAULT_FALLBACK = "fonts/Rubik-Bold.ttf"  # bundled: Latin, Hebrew, Cyrillic


def fallback_chars(fonts: Fonts, which: str, text: str) -> list[str]:
    """The characters of ``text`` that the slot's font lacks and the fallback draws. Empty when the slot's font
    draws all of it or there is no fallback. validate reports them, so a fallback never happens silently."""
    from .. import fonts as fontsmod

    main = fonts.caption if which == "caption" else fonts.display
    if fonts.fallback is None:
        return []
    fb_miss = set(fontsmod.missing(fonts.fallback, text))
    return [c for c in fontsmod.missing(main, text) if c not in fb_miss]


def fonts_for(brand, base_dir) -> Fonts:
    """A brand's fonts: paths or names (funkbox.fonts), plus the optional fallback."""
    from .. import fonts as fontsmod

    fb = (
        getattr(brand, "font_fallback", DEFAULT_FALLBACK)
        if not isinstance(brand, dict)
        else brand.get("font_fallback", DEFAULT_FALLBACK)
    )
    get = (lambda k: brand[k]) if isinstance(brand, dict) else (lambda k: getattr(brand, k))
    return Fonts(
        fontsmod.resolve(get("font_caption"), base_dir),
        fontsmod.resolve(get("font_display"), base_dir),
        fontsmod.resolve(fb, base_dir) if fb else None,
    )


@lru_cache(maxsize=64)
def _font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


def hex_rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def colour(key: str | None, brand: Brand) -> tuple[int, int, int] | None:
    if key is None:
        return None
    if key == "auto":
        return hex_rgb(brand.primary)  # paths without a frame (validate, subtitles) use the primary
    if key in ("primary", "secondary", "text"):
        return hex_rgb(getattr(brand, key))
    return hex_rgb(key)


def auto_box(frame: np.ndarray, brand: Brand, text_rgb) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Pick a caption box colour from the shot's own frame.

    Downsamples ``frame`` (HxWx3 uint8) to at most 64 px on the long side, drops near-black (value < 0.15),
    near-white (value > 0.95 with saturation < 0.15) and greyish (saturation < 0.25) pixels, quantises hue into
    24 bins and takes the bin with the highest sum of saturation*value (ties: the lower hue bin); the box colour
    is the mean RGB of that bin's pixels. Fewer than 2% qualifying pixels -> brand primary. The box is then
    kept vivid: if ``text_rgb`` does not reach contrast 4.5 on it, the text becomes #111111 or white (whichever
    reads), and only if neither does is the box darkened/lightened in small Lab steps. Returns (box, text).
    Deterministic.
    """
    from .brand import contrast, hex_to_rgb, luminance
    from .product import lab_to_srgb, srgb_to_lab

    primary = hex_to_rgb(brand.primary)
    text_rgb = tuple(int(c) for c in text_rgb)
    h, w = frame.shape[:2]
    scale = min(1.0, 64.0 / max(h, w))
    if scale < 1.0:
        small = np.asarray(
            Image.fromarray(frame).resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.BILINEAR)
        )
    else:
        small = frame
    a = small.astype(np.float32) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    diff = mx - mn
    val = mx
    sat = np.where(mx > 1e-9, diff / np.maximum(mx, 1e-9), 0.0)
    hue = np.zeros_like(mx)
    m = diff > 1e-9
    i = m & (mx == r)
    hue[i] = ((g - b)[i] / diff[i]) % 6.0
    i = m & (mx == g)
    hue[i] = (b - r)[i] / diff[i] + 2.0
    i = m & (mx == b)
    hue[i] = (r - g)[i] / diff[i] + 4.0
    hue /= 6.0
    keep = (val >= 0.15) & ~((val > 0.95) & (sat < 0.15)) & (sat >= 0.25)
    if keep.sum() < 0.02 * keep.size:
        return primary, text_rgb
    bins = np.minimum((hue[keep] * 24).astype(np.int64), 23)
    sums = np.bincount(bins, weights=(sat * val)[keep], minlength=24)
    best = int(np.argmax(sums))  # first maximum: the lowest hue bin on ties
    mean = np.mean(small[keep][bins == best].astype(np.float64), axis=0)
    box_rgb = tuple(int(min(255, max(0, round(float(c))))) for c in mean)
    if contrast(box_rgb, text_rgb) >= 4.5:
        return box_rgb, text_rgb
    for alt in ((17, 17, 17), (255, 255, 255)):  # keep a vivid box: switch the text before touching the box
        if alt != text_rgb and contrast(box_rgb, alt) >= 4.5:
            return box_rgb, alt
    lab = srgb_to_lab(np.array(box_rgb, np.float32)).astype(np.float64)
    step = -1.5 if luminance(text_rgb) >= 0.5 else 1.5  # light text: darken the box; dark text: lighten it
    for _ in range(100):
        lab[0] = float(np.clip(lab[0] + step, 0, 100))
        cand = tuple(int(min(255, max(0, round(float(c))))) for c in lab_to_srgb(lab.astype(np.float32)))
        box_rgb = cand
        if contrast(box_rgb, text_rgb) >= 4.5 or lab[0] in (0.0, 100.0):
            break
    return box_rgb, text_rgb


def pick_anchor(frame: np.ndarray, lay_for, W: int, H: int, safe_area: str = "reels", blocked=None) -> str:
    """Pick "top" | "center" | "bottom" for a caption from the frame itself.

    ``lay_for(anchor, W, H, safe_area)`` must return the caption's Layout for that anchor (layout_block), so
    safe areas and the real text size are respected. The frame is downsampled to at most 270 px wide and
    made greyscale; for each anchor the busyness under that anchor's caption box is the mean absolute
    gradient of the greyscale frame inside the box. The least busy anchor wins; ties go bottom, then
    center, then top. Deterministic.

    ``blocked(layout) -> bool`` (optional) rules an anchor out, e.g. when its box would collide with the shot's
    product; if every anchor is blocked the pick falls back to "bottom" (the anchor validate checks).
    """
    h, w = frame.shape[:2]
    scale = min(1.0, 270.0 / max(1, w))
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    grey = np.asarray(Image.fromarray(frame[..., :3]).convert("L").resize((nw, nh), Image.BILINEAR), np.float32)
    best, best_busy = "bottom", None
    for anchor in ("bottom", "center", "top"):  # strict < keeps the earlier one on ties: bottom first
        lay = lay_for(anchor, W, H, safe_area)
        if blocked is not None and blocked(lay):
            continue
        x0 = max(0, min(nw - 1, int(round(lay.x0 * scale))))
        x1 = max(x0 + 1, min(nw, int(round((lay.x0 + lay.box_w) * scale))))
        y0 = max(0, min(nh - 1, int(round(lay.y0 * scale))))
        y1 = max(y0 + 1, min(nh, int(round((lay.y0 + lay.box_h) * scale))))
        box = grey[y0:y1, x0:x1]
        gx, gy = np.abs(np.diff(box, axis=1)), np.abs(np.diff(box, axis=0))
        grads = np.concatenate([gx.ravel(), gy.ravel()])
        busy = float(np.mean(grads)) if grads.size else 0.0
        if best_busy is None or busy < best_busy:
            best, best_busy = anchor, busy
    return best


@dataclass
class Layout:
    copy_id: str
    text: str
    style: Style
    fonts: Fonts
    brand: Brand
    px: int
    pad: int
    line_h: int
    lines: list[tuple[int, int]]  # (start, end) offsets into text; end excludes the wrap space
    widths: list[float]  # full width of each line
    x0: int
    y0: int
    box_w: int
    box_h: int
    cap_h: int
    frame: tuple[int, int]

    @property
    def font(self) -> ImageFont.FreeTypeFont:
        return self.fonts.get(self.style.font, self.px, self.text)

    @property
    def text_w(self) -> float:
        return max(self.widths) if self.widths else 0.0

    def line_x(self, i: int) -> float:
        """Left edge of line i relative to the block (centre alignment uses the FULL widths)."""
        if self.style.align == "center":
            return self.pad + (self.text_w - self.widths[i]) / 2
        return float(self.pad)

    def reconstruct(self, drawn: list[str | None]) -> str:
        """Rebuild the copy text from the drawn line strings plus the invisible separators."""
        out = [self.text[: self.lines[0][0]]]
        last = max((i for i, s in enumerate(drawn) if s is not None), default=-1)
        for i, s in enumerate(drawn):
            if s is None:
                break
            out.append(s)
            if i < last:
                out.append(self.text[self.lines[i][1] : self.lines[i + 1][0]])
        if last == len(self.lines) - 1:
            out.append(self.text[self.lines[-1][1] :])
        return "".join(out)


def wrap(text: str, font: ImageFont.FreeTypeFont, avail: float) -> tuple[list[tuple[int, int]], bool]:
    """Greedy wrap on spaces only. Hard breaks at \\n. Returns (lines, every_word_fits)."""
    lines: list[tuple[int, int]] = []
    ok = True
    pos = 0
    for para in text.split("\n"):
        words = [(pos + m.start(), pos + m.end()) for m in re.finditer(r"[^\s]+", para)]
        if not words:
            lines.append((pos, pos))
        cur: tuple[int, int] | None = None
        for ws, we in words:
            if font.getlength(text[ws:we]) > avail:
                ok = False
            if cur is None:
                cur = (ws, we)
            elif font.getlength(text[cur[0] : we]) <= avail:
                cur = (cur[0], we)
            else:
                lines.append(cur)
                cur = (ws, we)
        if cur is not None:
            lines.append(cur)
        pos += len(para) + 1
    return lines, ok


def hook_style(style: Style) -> Style:
    """The hook title: the caption's text in the display font, HOOK_SIZE times larger, always boxed, centred."""
    size = style.size if style.size == "auto" else style.size * HOOK_SIZE
    box = style.box if style.box not in (None, "auto") else "primary"
    return replace(style, font="display", size=size, box=box, x=None, y=None)


def _safe_band(H: int, safe_area: str) -> tuple:
    """Top and bottom of the caption safe band, in pixels."""
    if safe_area == "reels":
        return SAFE_TOP * H, H - SAFE_BOTTOM * H
    if safe_area == "landscape":  # 16:9 / square players: title-safe margins, controls at the bottom
        return LAND_TOP * H, H - LAND_BOTTOM * H
    return 0.04 * H, H - 0.04 * H


def safe_box(W: int, H: int, safe_area: str) -> tuple:
    """The rectangle (left, top, right, bottom) a callout label must stay inside: the caption safe band, 4% side margins."""
    top, bot = _safe_band(H, safe_area)
    return 0.04 * W, top, 0.96 * W, bot


def place_callout(lay: Layout, at: tuple, W: int, H: int, safe_area: str) -> tuple:
    """Centre a laid-out label on the anchor ``at`` (fractions of the frame). Returns (layout, inside): the layout is
    pulled into the safe box if the anchor would put it outside, and ``inside`` is True when no pull was needed."""
    left, top, right, bottom = safe_box(W, H, safe_area)
    x0 = at[0] * W - lay.box_w / 2
    y0 = at[1] * H - lay.box_h / 2
    inside = left <= x0 and top <= y0 and x0 + lay.box_w <= right and y0 + lay.box_h <= bottom
    x0 = min(max(x0, left), max(left, right - lay.box_w))
    y0 = min(max(y0, top), max(top, bottom - lay.box_h))
    return replace(lay, x0=int(round(x0)), y0=int(round(y0))), inside


def layout_block(
    copy_id: str,
    text: str,
    style: Style,
    fonts: Fonts,
    brand: Brand,
    W: int,
    H: int,
    *,
    anchor: str = "bottom",
    safe_area: str = "reels",
) -> Layout:
    """Lay out a copy line. Raises CaptionFitError (naming the copy id) if it cannot fit."""
    min_px = max(8, math.ceil(MIN_SIZE * H))
    px = max(min_px, int(round(effective_size(style, text) * H)))
    top, bot = _safe_band(H, safe_area)
    while True:
        font = fonts.get(style.font, px, text)
        pad = int(round(style.padding * px))
        avail = style.max_width * W - 2 * pad
        lines, fits = wrap(text, font, avail)
        line_h = int(round(px * style.line_height))
        box_h = len(lines) * line_h + 2 * pad
        tall = style.y is None and box_h > (bot - top)
        if fits and not tall:
            break
        if px <= min_px:
            why = "a word is wider than the line" if not fits else "the block is taller than the safe area"
            raise CaptionFitError(
                f"copy {copy_id!r}: text does not fit at the minimum size "
                f"({MIN_SIZE} x frame height = {min_px}px): {why}"
            )
        px = max(min_px, int(px * 0.94))
    widths = [font.getlength(text[s:e]) for s, e in lines]
    tw = max(widths) if widths else 0.0
    box_w = int(math.ceil(tw + 2 * pad))
    bb = font.getbbox("H", anchor="ls")
    cap_h = -bb[1]
    if style.x is not None:
        x0 = int(round(style.x * W))
    else:
        x0 = int(round((W - box_w) / 2))
    if style.y is not None:
        y0 = int(round(style.y * H))
    elif anchor == "top":
        y0 = int(round(top))
    elif anchor == "center":
        y0 = int(round((top + bot - box_h) / 2))
    else:  # "bottom"; "auto" also lands here (only a render frame can resolve it)
        y0 = int(round(bot - box_h))
    return Layout(
        copy_id, text, style, fonts, brand, px, pad, line_h, lines, widths, x0, y0, box_w, box_h, cap_h, (W, H)
    )


# --------------------------------------------------------------------------- #
# Reveals
# --------------------------------------------------------------------------- #
def reveal_count(
    lay: Layout,
    reveal: str,
    t: float,
    vo_dur: float | None = None,
    span: float | None = None,
    timings: list[tuple[float, float]] | None = None,
) -> int:
    """Number of characters of the copy text visible ``t`` seconds after the caption starts.
    ``span`` is the shot's duration in seconds (resolves a cps of "auto"; None = the old fixed cps).
    ``timings`` (from word_timings) puts each word on screen at its real start time for "words"."""
    n_total = len(lay.text)
    if t < 0:
        return 0
    if reveal in ("none", "pop"):
        return n_total
    if reveal == "typewriter":
        return min(n_total, int(math.floor(t * effective_cps(lay.style, lay.text, span))))
    if reveal == "words":
        words = [m.end() for m in re.finditer(r"[^\s]+", lay.text)]
        if not words:
            return n_total
        if timings is not None:
            k = words_visible(timings, t)
            return words[k - 1] if k else 0
        dur = vo_dur if vo_dur else 0.3 * len(words)
        k = min(len(words), int(math.floor(t / (dur / len(words)))) + 1)
        return words[k - 1]
    raise ValueError(f"unknown reveal {reveal!r}")


def reveal_seconds(
    lay: Layout,
    reveal: str,
    vo_dur: float | None = None,
    span: float | None = None,
    timings: list[tuple[float, float]] | None = None,
) -> float:
    """Time until the caption is fully visible. ``span`` is the shot's duration in seconds (resolves a
    cps of "auto"; None = the old fixed cps). With ``timings`` the last word's start is the end."""
    if reveal == "typewriter":
        return len(lay.text) / effective_cps(lay.style, lay.text, span)
    if reveal == "words":
        if timings:
            return timings[-1][0]
        n = len(re.findall(r"[^\s]+", lay.text))
        return (vo_dur if vo_dur else 0.3 * n) * (n - 1) / max(1, n)
    return 0.0


# --------------------------------------------------------------------------- #
# Word timings from a transcript
# --------------------------------------------------------------------------- #
_TOKEN = re.compile(r"\S+")


def _key(token: str) -> str:
    """A word for matching: letters and digits only, lower case (Hebrew and other scripts included)."""
    return re.sub(r"[^\w]", "", token).lower()


def word_timings(text: str, words: list[dict]) -> list[tuple[float, float]] | None:
    """(start, end) in seconds for each word of ``text``, from a transcript's ``words`` (dicts with text, start, end).

    Only the times come from the transcript: the words drawn are always the approved ``text``. Words are matched
    in order; a word the transcript did not hear, or heard differently, takes the time between its matched
    neighbours. Returns None when no word matches at all, so the caller can fall back to an untimed caption."""
    caption = [m.group() for m in _TOKEN.finditer(text)]
    heard = [(_key(x["text"]), float(x["start"]), float(x["end"])) for x in words]
    ours = [_key(t) for t in caption]
    out: list[tuple[float, float] | None] = [None] * len(caption)
    matched = False
    sm = difflib.SequenceMatcher(None, ours, [h[0] for h in heard], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            matched = True
            for k in range(i2 - i1):
                _, s, e = heard[j1 + k]
                out[i1 + k] = (s, e)
        elif tag == "replace" and i2 - i1 == j2 - j1:  # same count heard: a substitution, the same slot
            matched = True
            for k in range(i2 - i1):
                _, s, e = heard[j1 + k]
                out[i1 + k] = (s, e)
    if not matched:
        return None
    # the unmatched words sit between their nearest timed neighbours, evenly spaced
    last_end = 0.0
    i = 0
    while i < len(out):
        if out[i] is not None:
            last_end = out[i][1]
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is None:
            j += 1
        nxt = out[j][0] if j < len(out) else last_end + 0.3 * (j - i)
        gap = (nxt - last_end) / (j - i)
        for k in range(i, j):
            s = last_end + gap * (k - i)
            out[k] = (s, s + gap)
        last_end = out[j - 1][1]
        i = j
    res = []
    prev = 0.0
    for s, e in out:
        s = max(s, prev)
        e = max(e, s)
        res.append((s, e))
        prev = s
    return res


def words_visible(timings: list[tuple[float, float]], t: float) -> int:
    """How many words are on screen ``t`` seconds into the caption: a word shows from its start."""
    return sum(1 for s, _ in timings if s <= t + 1e-9)


def revealed_lines(lay: Layout, n: int) -> list[str | None]:
    """The strings to draw per line when ``n`` characters are visible (None = not yet visible)."""
    return [lay.text[s : min(e, n)].rstrip() if n > s else None for s, e in lay.lines]


# --------------------------------------------------------------------------- #
# Drawing
# --------------------------------------------------------------------------- #
@dataclass
class Sprite:
    rgba: np.ndarray  # HxWx4 uint8
    x: int
    y: int
    drawn: list[str | None] = field(default_factory=list)
    n: int = 0

    def over(self, frame: np.ndarray) -> np.ndarray:
        """Composite onto an HxWx3 uint8 frame; returns a new array."""
        out = frame.copy()
        h, w = self.rgba.shape[:2]
        X0, Y0, X1, Y1 = (
            max(0, self.x),
            max(0, self.y),
            min(frame.shape[1], self.x + w),
            min(frame.shape[0], self.y + h),
        )
        if X1 <= X0 or Y1 <= Y0:
            return out
        sub = self.rgba[Y0 - self.y : Y1 - self.y, X0 - self.x : X1 - self.x].astype(np.float32)
        a = sub[..., 3:4] / 255.0
        out[Y0:Y1, X0:X1] = np.clip(out[Y0:Y1, X0:X1] * (1 - a) + sub[..., :3] * a + 0.5, 0, 255).astype(np.uint8)
        return out

    def layer(self, W: int, H: int) -> np.ndarray:
        """Full-frame RGBA layer (for pixel comparisons)."""
        out = np.zeros((H, W, 4), np.uint8)
        h, w = self.rgba.shape[:2]
        X0, Y0, X1, Y1 = max(0, self.x), max(0, self.y), min(W, self.x + w), min(H, self.y + h)
        if X1 > X0 and Y1 > Y0:
            out[Y0:Y1, X0:X1] = self.rgba[Y0 - self.y : Y1 - self.y, X0 - self.x : X1 - self.x]
        return out


def _has_rtl(s: str) -> bool:
    """True if the text has a right-to-left character (Hebrew, Arabic and similar)."""
    return any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in s)


def highlight_box(lay: Layout, strings: list[str | None]) -> tuple[int, int, int, int] | None:
    """The word pill of a revealed caption: (x0, y0, x1, y1) in the text box, or None.

    It covers the last word typed so far, the word the typewriter has reached; spaces around it are not covered.
    A blank line (a paragraph break) carries no word, so the pill stays on the last word before it.
    A line with right-to-left text gets no pill: its words are reordered on screen, so their place is not computed here.
    The check reads the characters, not the Pillow build, so the answer is the same with or without raqm.
    """
    typed = [i for i, s in enumerate(strings) if s is not None and s.strip()]
    if not typed:
        return None
    last = typed[-1]
    s = strings[last]
    a, b = lay.lines[last]
    if _has_rtl(lay.text[a:b]):  # the whole line, not the typed prefix, so the pill does not flicker while typing
        return None
    w = list(re.finditer(r"\S+", s))[-1]
    font = lay.font  # the pill is the word's own advance: no padding into the spaces either side
    x0 = lay.line_x(last) + font.getlength(s[: w.start()])
    x1 = lay.line_x(last) + font.getlength(s[: w.end()])
    x0, x1 = max(0, int(math.floor(x0))), min(lay.box_w, int(math.ceil(x1)))
    if x1 <= x0:
        return None
    y0 = last * lay.line_h + lay.pad
    return x0, y0, x1, y0 + lay.line_h


def draw_block(
    lay: Layout, strings: list[str | None], t: float = 1e9, anim: str = "none", cursor_on: bool = False
) -> Sprite | None:
    """Draw the revealed ``strings`` (one per layout line) at the layout's fixed geometry.

    ``anim``: "none" | "scale-in" | "pop" with ``t`` seconds since the caption started.
    Returns None when nothing is visible.
    """
    if all(s is None for s in strings):
        return None
    st, br = lay.style, lay.brand
    font = lay.font
    nvis = max(i for i, s in enumerate(strings) if s is not None) + 1
    wid = [font.getlength(s) if s is not None else 0.0 for s in strings]
    # revealed box: grows right/down from the fixed top-left
    right = max((lay.line_x(i) + wid[i]) for i in range(nvis) if strings[i] is not None)
    bw = int(math.ceil(right + lay.pad))
    bh = nvis * lay.line_h + 2 * lay.pad
    m = int(math.ceil(max(st.stroke, st.shadow) * lay.px)) + 4
    cw, ch = bw + 2 * m, bh + 2 * m
    text_c = colour(st.color, br) or (255, 255, 255)
    layer = Image.new("RGBA", (cw, ch), (*text_c, 0))
    d = ImageDraw.Draw(layer)
    box_c = colour(st.box, br)
    if box_c is not None:
        d.rectangle((m, m, m + bw - 1, m + bh - 1), fill=(*box_c, int(round(255 * st.box_alpha))))
    acc = colour(st.accent, br)
    if acc is not None:
        d.rectangle((m, m, m + max(4, lay.px // 8) - 1, m + bh - 1), fill=(*acc, 255))
    stroke = int(round(st.stroke * lay.px))
    sc = colour(st.stroke_color, br) or (0, 0, 0)
    if st.highlight is not None:  # the word pill goes behind the text
        box = highlight_box(lay, strings)
        if box is not None:
            x0, y0, x1, y1 = box
            hc = colour(st.highlight[0], br) or text_c
            d.rounded_rectangle(
                (m + x0, m + y0, m + min(x1, bw) - 1, m + y1 - 1),
                radius=int(round(st.highlight[1] * (y1 - y0))),
                fill=(*hc, 255),
            )
    from funkbox.bidi import shown

    for i, s in enumerate(strings):
        if s is None:
            continue
        base = m + lay.pad + i * lay.line_h + (lay.line_h + lay.cap_h) / 2
        x = m + lay.line_x(i)
        s = shown(s)  # right-to-left lines in display order without libraqm
        if st.shadow > 0:
            off = max(1, int(round(st.shadow * lay.px)))
            d.text(
                (x + off, base + off),
                s,
                font=font,
                fill=(0, 0, 0, 120),
                anchor="ls",
                stroke_width=stroke,
                stroke_fill=(0, 0, 0, 120),
            )
        d.text((x, base), s, font=font, fill=(*text_c, 255), anchor="ls", stroke_width=stroke, stroke_fill=(*sc, 255))
    if cursor_on and st.cursor:
        li = nvis - 1
        cx = int(m + lay.line_x(li) + wid[li]) + max(2, lay.px // 10)
        cy = m + lay.pad + li * lay.line_h + int(lay.line_h * 0.1)
        d.rectangle((cx, cy, cx + max(2, lay.px // 10) - 1, cy + int(lay.line_h * 0.8)), fill=(*text_c, 255))
    arr = np.asarray(layer)
    x, y = lay.x0 - m, lay.y0 - m
    if anim != "none":
        arr, x, y = _animate(arr, x, y, lay, bw, bh, m, t, anim)
    return Sprite(np.ascontiguousarray(arr), x, y, list(strings), 0)


def _animate(arr, x, y, lay: Layout, bw: int, bh: int, m: int, t: float, anim: str):
    st = lay.style
    if anim == "scale-in":
        dur = st.scale_in
        if dur <= 0 or t >= dur:
            return arr, x, y
        p = t / dur
        s = 0.9 + 0.1 * (p * p * (3 - 2 * p))
        alpha = 1.0
    else:  # pop: ease-out-back over 0.22 s
        dur = 0.22
        if t >= dur:
            return arr, x, y
        p = t / dur
        c1, c3 = 1.70158, 2.70158
        s = 0.55 + 0.45 * (1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2)
        alpha = min(1.0, p / 0.4)
    h, w = arr.shape[:2]
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    im = Image.fromarray(arr).resize((nw, nh), Image.BICUBIC)
    a = np.asarray(im).copy()
    if alpha < 1.0:
        a[..., 3] = (a[..., 3] * alpha).astype(np.uint8)
    # scale about the centre of the box
    cx, cy = x + m + bw / 2, y + m + bh / 2
    return a, int(round(cx - (m + bw / 2) * s)), int(round(cy - (m + bh / 2) * s))


def flown(spr: Sprite, direction: str, t: float, seconds: float, W: int, H: int) -> Sprite:
    """``spr`` slid in from a frame edge: at ``t`` seconds after the caption starts it is ``direction`` off-frame,
    and it reaches its place at ``seconds`` with an ease-out. Only the position moves; the pixels (the typed text)
    are the same sprite, so the text audit and the copy lock see exactly what they saw before."""
    if direction == "none" or spr is None:
        return spr
    p = min(1.0, max(0.0, t) / seconds)
    e = 1.0 - (1.0 - p) ** 3  # ease-out cubic
    h, w = spr.rgba.shape[:2]
    x0, y0 = {"left": (-w, spr.y), "right": (W, spr.y), "up": (spr.x, -h), "down": (spr.x, H)}[direction]
    return replace(spr, x=int(round(x0 + (spr.x - x0) * e)), y=int(round(y0 + (spr.y - y0) * e)))


def render_caption(
    lay: Layout,
    reveal: str,
    t: float,
    vo_dur: float | None = None,
    span: float | None = None,
    timings: list[tuple[float, float]] | None = None,
) -> Sprite | None:
    """Sprite for a caption ``t`` seconds after it started (t < 0: not yet visible).
    ``span`` is the shot's duration in seconds (resolves a cps of "auto"; None = the old fixed cps).
    ``timings`` puts the words of a "words" reveal on screen at their real times (see word_timings)."""
    n = reveal_count(lay, reveal, t, vo_dur, span, timings)
    strings = revealed_lines(lay, n)
    if reveal == "none" and t < 0:
        return None
    cursor_on = reveal == "typewriter" and n < len(lay.text) and int(t * 2.5 * 2) % 2 == 0
    anim = "pop" if reveal == "pop" else ("scale-in" if lay.style.scale_in > 0 else "none")
    spr = draw_block(lay, strings, t, anim, cursor_on)
    if spr is not None:
        spr.n = n
    return spr


# --------------------------------------------------------------------------- #
def check_caption(
    copy_id: str, text: str, style_name: str, anchor: str, fonts: Fonts, brand: Brand, W: int, H: int, safe_area: str
) -> str | None:
    """Validator hook: returns an error string (naming the copy id) or None."""
    try:
        layout_block(copy_id, text, load_style(style_name), fonts, brand, W, H, anchor=anchor, safe_area=safe_area)
    except (CaptionFitError, ValueError) as e:  # GlyphError is a ValueError
        return f"copy {copy_id!r}: {e}" if isinstance(e, GlyphError) else str(e)
    return None
