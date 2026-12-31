"""Frame composition and encoding: shot -> source+motion -> product -> caption -> transition."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator

import numpy as np
from PIL import Image

from funkbox.config import funk_out, resolve_path
from funkbox.media import encode_video, mux_audio

from . import annotate
from . import callouts as callouts_mod
from . import captions as captions_mod
from . import collision
from . import endcard as endcard_mod
from . import product as product_mod
from . import textaudit
from . import themes
from . import timeline as timeline_mod
from .copydeck import CopyDeck
from .drawon import draw_on
from .schema import CaptionSpec, Reel, hex_rgb
from .shotsource import ShotSources
from .timeline import ShotSpan, resolve_transitions

DRAFT_WIDTH, DRAFT_FPS = 540, 24
TRANSITION_SECONDS = {"flash": 0.0, "push": 0.25, "crossfade": 0.3, "zoom-punch": 0.2, "draw": 0.8}
FLASH_FRAMES = 3
_UNSET = object()  # "not computed yet" (None is a real beat-period result: no beat grid)


def _log(*a) -> None:
    print(*a, file=sys.stderr)


class Renderer:
    """Composes frames of a reel. Holds one GL context's worth of state; release() when done."""

    def __init__(
        self,
        reel: Reel,
        deck: CopyDeck,
        spans: list[ShotSpan],
        *,
        width: int | None = None,
        height: int | None = None,
        fps: int | None = None,
        depth_mode: str = "auto",
    ):
        st = reel.settings
        self.reel, self.deck, self.spans = reel, deck, spans
        self.src_fps = st.fps
        self.fps = int(fps or st.fps)
        self.w = int(width or st.width)
        self.h = int(height or st.height)
        self.w -= self.w % 2
        self.h -= self.h % 2
        self._transitions = resolve_transitions(reel.shots)  # "auto" resolved once, here, for every shot
        self._cache: dict[tuple, object] = {}  # (shot index, what) -> a layout or product, made on first use
        self._vo_timings: dict[int, list | None] = {}  # shot index -> word timings of its caption, or None
        self._last_frames: dict[int, np.ndarray] = {}
        self.audit: dict | None = None  # set to {} to record every drawn string
        self._fonts: captions_mod.Fonts | None = None
        self._endcard: endcard_mod.EndCardRenderer | None = None
        self._beat_period_cache: object = _UNSET  # beat period for grid staggers, computed on first use
        if self.fps != self.src_fps:  # rescale the timeline to the render fps
            sc = self.fps / self.src_fps
            self.spans = [
                replace(s, start_frame=round(s.start_frame * sc), end_frame=round(s.end_frame * sc)) for s in spans
            ]
        self.total_frames = self.spans[-1].end_frame
        self.sources = ShotSources(
            reel,
            deck,
            self.w,
            self.h,
            self.fps,
            depth_mode,
            fonts=self.fonts,
            beat_period=self._beat_period,
            note=self._note,
            note_mask=self._note_source_mask,
        )

    # ---------------------------------------------------------------- lookup
    def span_at(self, frame: int) -> ShotSpan:
        for s in self.spans:
            if s.start_frame <= frame < s.end_frame:
                return s
        return self.spans[-1]

    def span_for_shot(self, shot_id: str) -> ShotSpan:
        for s in self.spans:
            if s.id == shot_id:
                return s
        raise KeyError(f"no shot {shot_id!r}; have {[s.id for s in self.spans if s.kind == 'shot']}")

    def _res(self, p: str) -> Path:
        return resolve_path(p, self.reel.base_dir)

    def _beat_period(self) -> float | None:
        if not (self.reel.audio.bpm or self.reel.audio.music):
            return None
        if self._beat_period_cache is not _UNSET:  # music is analysed once per render, not once per grid shot
            return self._beat_period_cache
        from . import audio

        beats = audio.beat_grid_for(self.reel)  # a broken beat grid is an error here too, as in validate
        self._beat_period_cache = timeline_mod.beat_period(beats) if beats and len(beats) >= 2 else None
        return self._beat_period_cache

    # ---------------------------------------------------------------- composition
    def shot_frame(self, span: ShotSpan, local: int) -> np.ndarray:
        """Composed frame of a shot (source + product + caption), without its transition."""
        if span.kind == "end":
            return self._end_frame(span, local)
        if themes.themed(self.reel, self.reel.shots[span.index]):
            fr = self._theme_frame(span, local)
        else:
            fr = self.sources.frame(span, local, note=True)
            fr = self._overlay_product(fr, span, local)
            fr = self._overlay_caption(fr, span, local)
        fr = self._overlay_countdown(fr, span, local)
        fr = self._overlay_callouts(fr, span, local)
        fr = self._overlay_annotations(fr, span, local)
        return fr

    def _theme_frame(self, span: ShotSpan, local: int) -> np.ndarray:
        """A themed shot: its page, moved in and out by turns, with its words noted for the audit."""
        hit = self._cache.get((span.index, "theme"))
        if hit is None:
            page = themes.shot_page(
                self.reel,
                self.reel.shots[span.index],
                self.deck,
                self.fonts(),
                self._res,
                themes.page_size(self.w, self.h),
            )
            hit = self._cache[(span.index, "theme")] = (_page_array(page, self.w, self.h), page.words)
        frame, words = hit
        for slot, said in words:
            self._note("caption", span, slot, "main", said.copy_id, local, said, _Shown(said))
        a, b = themes.THEMES[self.reel.theme].zoom
        if span.index % 2:
            a, b = b, a
        s = a + (b - a) * local / max(1, span.end_frame - span.start_frame - 1)
        return frame if s <= 1.0 else _zoom_about_center(frame, s)

    def product(self, span: ShotSpan) -> product_mod.ProductCompositor | None:
        sh = self.reel.shots[span.index]
        if sh.product is None:
            return None
        pc = self._cache.get((span.index, "product"))
        if pc is None:
            pc = self._cache[(span.index, "product")] = product_mod.ProductCompositor(
                self._res(sh.product.image), sh.product, self.w, self.h
            )
            if sh.product.match_color > 0:
                bg0 = self.sources.frame(span, 0)
                pc.fit_transform(bg0, self.sources.camera_for(span, 0))
        return pc

    def _overlay_product(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        pc = self.product(span)
        if pc is None:
            return fr
        return pc.draw(fr, self.sources.camera_for(span, local))

    def fonts(self) -> captions_mod.Fonts:
        if self._fonts is None:
            self._fonts = captions_mod.fonts_for(self.reel.brand, self.reel.base_dir)
        return self._fonts

    def _layout(self, copy_id: str, text: str, style: captions_mod.Style, anchor: str) -> captions_mod.Layout:
        """``text`` laid out on this reel's frame, in its brand's fonts and inside its safe area."""
        return captions_mod.layout_block(
            copy_id,
            text,
            style,
            self.fonts(),
            self.reel.brand,
            self.w,
            self.h,
            anchor=anchor,
            safe_area=self.reel.settings.safe_area,
        )

    @staticmethod
    def _caption_style(c: CaptionSpec) -> captions_mod.Style:
        """The caption's style; its own highlight overrides the style's."""
        style = captions_mod.load_style(c.style)
        return style if c.highlight is None else replace(style, highlight=c.highlight)

    def _caption_free_mid_frame(self, span: ShotSpan) -> np.ndarray:
        """The shot's frame at its middle, WITHOUT the caption (same composition as shot_frame minus
        _overlay_caption), so auto box colour / auto anchor can follow the shot itself."""
        mid = (span.end_frame - span.start_frame) // 2
        return self._overlay_product(self.sources.frame(span, mid), span, mid)

    def caption_layout(self, span: ShotSpan) -> captions_mod.Layout | None:
        sh = self.reel.shots[span.index]
        if sh.caption is None:
            return None
        lay = self._cache.get((span.index, "caption"))
        if lay is None:
            c = sh.caption
            style = self._caption_style(c)
            fr = None
            if style.box == "auto" or c.anchor == "auto":
                fr = self._caption_free_mid_frame(span)
            if style.box == "auto":
                text_c = captions_mod.colour(style.color, self.reel.brand) or (255, 255, 255)
                box_rgb, text_rgb = captions_mod.auto_box(fr, self.reel.brand, text_c)
                style = replace(
                    style, box="#{:02x}{:02x}{:02x}".format(*box_rgb), color="#{:02x}{:02x}{:02x}".format(*text_rgb)
                )
            anchor = c.anchor
            if anchor == "auto":

                def lay_for(a: str, _w: int, _h: int, _safe: str) -> captions_mod.Layout:
                    return self._layout(c.copy_id, self.deck.text(c.copy_id), style, a)

                prod = self.reel.shots[span.index].product
                blocked = None
                if prod is not None:  # the collision rule: never pick a spot that overlaps the product
                    pb = collision.product_box(
                        prod.x, prod.y, prod.height, collision.image_aspect(self._res(prod.image)), self.w, self.h
                    )

                    def blocked(lay, _pb=pb) -> bool:
                        return (
                            collision.overlap_fraction(collision.caption_box(lay), _pb) > collision.MAX_OVERLAP + 1e-9
                        )

                anchor = captions_mod.pick_anchor(
                    fr, lay_for, self.w, self.h, self.reel.settings.safe_area, blocked=blocked
                )
            lay = self._cache[(span.index, "caption")] = self._layout(
                c.copy_id, self.deck.text(c.copy_id), style, anchor
            )
        return lay

    def caption_sprite(self, span: ShotSpan, local: int) -> captions_mod.Sprite | None:
        lay = self.caption_layout(span)
        if lay is None:
            return None
        c = self.reel.shots[span.index].caption
        assert c is not None
        hold = captions_mod.HOOK_SECONDS if span.index == 0 and self.hook_layout() is not None else 0.0
        t = local / self.fps - captions_mod.CAPTION_DELAY - hold  # shot 1's caption starts after the hook title
        timings = self.voice_timings(span, hold) if c.reveal == "words" else None
        spr = captions_mod.render_caption(lay, c.reveal, t, span.vo_dur, span.duration, timings)
        if spr is not None and c.fly != "none":  # slides in from an edge; the text itself is unchanged
            spr = captions_mod.flown(spr, c.fly, t, c.fly_seconds, self.w, self.h)
        return spr

    def voice_timings(self, span: ShotSpan, hold: float) -> list[tuple[float, float]] | None:
        """Word timings of a voiced shot's caption, from the transcript of its voice-over (see voice_timing). None
        when the shot has no voice-over, or the voice cannot be transcribed: the caption then keeps its estimate."""
        if span.index in self._vo_timings:
            return self._vo_timings[span.index]
        out = None
        c = self.reel.shots[span.index].caption
        a = self.reel.audio
        if a.voiceover and c is not None and span.vo_id and span.vo_start is not None:
            from . import audio, voice_timing

            wav = audio.synthesize(self.deck, span.vo_id, a.voice, a.voice_speed)
            out = voice_timing.caption_timings(
                self.deck.text(c.copy_id),
                wav,
                self.deck.say(span.vo_id),
                span.vo_start,
                span.start,
                captions_mod.CAPTION_DELAY + hold,
            )
        self._vo_timings[span.index] = out
        return out

    def hook_layout(self) -> captions_mod.Layout | None:
        """The hook title over shot 1 (reel ``hook``): shot 1's caption text, in the display font, large and boxed."""
        if not self.reel.hook or self.reel.shots[0].caption is None:
            return None
        lay = self._cache.get((0, "hook"))
        if lay is None:
            c = self.reel.shots[0].caption
            style = captions_mod.hook_style(self._caption_style(c))
            lay = self._cache[(0, "hook")] = self._layout(c.copy_id, self.deck.text(c.copy_id), style, "center")
        return lay

    def callout_layout(self, span: ShotSpan, i: int) -> tuple:
        """The label of callout ``i`` on this shot, centred on its anchor and pulled into the safe area, and its colour."""
        co = self.reel.shots[span.index].callouts[i]
        got = self._cache.get((span.index, "callout", i))
        if got is None:
            style = captions_mod.load_style(co.style)
            base = self._layout(co.copy_id, self.deck.text(co.copy_id), style, "center")
            lay, _ = captions_mod.place_callout(base, co.at, self.w, self.h, self.reel.settings.safe_area)
            rgb = captions_mod.colour(style.box, self.reel.brand) or (255, 255, 255)
            got = self._cache[(span.index, "callout", i)] = (lay, rgb)
        return got

    def _overlay_annotations(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """Annotation shapes on screen at this frame, each at its draw-on progress. They carry no text, so the audit skips them."""
        sh = self.reel.shots[span.index]
        if not sh.annotations:
            return fr
        rgb = hex_rgb(self.reel.brand.primary)
        return annotate.draw_due(fr, sh.annotations, local / self.fps, span.duration, rgb, self.w, self.h)

    def _overlay_countdown(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """The countdown number due at this frame. The last one holds until the shot ends."""
        cd = self.reel.shots[span.index].countdown
        if cd is None:
            return fr
        step = timeline_mod.countdown_step(cd, self._beat_period())
        values = cd.values
        # half a source frame of slack: a beat that falls between two frames belongs to the nearer one
        i = min(len(values) - 1, int((local / self.fps + 0.5 / self.fps) / step))
        lay = self._cache.get((span.index, "countdown", i))
        if lay is None:
            base = self._layout("countdown", str(values[i]), captions_mod.load_style(cd.style), "center")
            lay, _ = captions_mod.place_callout(base, cd.at, self.w, self.h, self.reel.settings.safe_area)
            self._cache[(span.index, "countdown", i)] = lay
        spr = captions_mod.render_caption(lay, "none", 0.0)
        if spr is None:
            return fr
        self._note("countdown", span, "countdown", str(i), None, local, lay, spr)
        return spr.over(fr)

    def _overlay_callouts(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """Callout labels (and their leader lines) that are on screen at this frame: start <= t < end."""
        sh = self.reel.shots[span.index]
        t = local / self.fps
        for i, co in enumerate(sh.callouts):
            if not callouts_mod.on_screen(co, t, span.duration):
                continue
            lay, rgb = self.callout_layout(span, i)
            spr = captions_mod.render_caption(lay, "none", 0.0)  # the whole label at once
            if spr is None:
                continue
            if co.line_to is not None:
                every = callouts_mod.repeat_seconds(co, self._beat_period() if co.line_every else None)
                fr = annotate.leader(fr, co.at, callouts_mod.line_end(co, t, every), rgb, self.w, self.h)
            self._note("callout", span, "callout", str(i), co.copy_id, local, lay, spr)
            fr = spr.over(fr)
        return fr

    def _overlay_caption(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        # during the hook window, shot 1's caption is the hook title; the caption starts after it
        hook = self.hook_layout() if span.index == 0 and local / self.fps < captions_mod.HOOK_SECONDS else None
        if hook is not None:
            lay, slot = hook, "hook"
            spr = captions_mod.render_caption(hook, "none", local / self.fps)
        else:
            lay, slot = self.caption_layout(span), "caption"
            spr = self.caption_sprite(span, local)
        if spr is None:
            return fr
        copy_id = self.reel.shots[span.index].caption.copy_id
        self._note("caption", span, slot, "main", copy_id, local, lay, spr)
        return spr.over(fr)

    def endcard(self) -> endcard_mod.EndCardRenderer | _ThemeEndCard:
        if self._endcard is None and self.reel.theme:
            page = themes.closing_page(self.reel, self.deck, self.fonts(), themes.page_size(self.w, self.h))
            self._endcard = _ThemeEndCard(page, self.w, self.h)
        if self._endcard is None:
            self._endcard = endcard_mod.EndCardRenderer(self.reel, self.deck, self.w, self.h, self.fonts(), self._res)
        return self._endcard

    def _end_frame(self, span: ShotSpan, local: int) -> np.ndarray:
        def note(it, spr):
            self._note("end_card", span, it.slot, it.instance, it.copy_id, local, it.lay, spr)

        return self.endcard().frame(local / self.fps, note)

    # ---------------------------------------------------------------- exactness audit
    def _source_frame_at(self, span: ShotSpan, local: int) -> int:
        """Frame ``local`` of the shot as a frame of the whole reel at the reel's own fps."""
        return int(round((span.start_frame + local) * (self.src_fps / self.fps)))

    def _note(self, kind, span: ShotSpan, slot: str, instance: str, copy_id, local: int, lay, spr, alpha=None) -> None:
        """Audit a string drawn at frame ``local`` of the shot (see textaudit.note)."""
        if self.audit is not None:
            frame = self._source_frame_at(span, local)
            textaudit.note(self.audit, kind, span.id, slot, instance, copy_id, frame, lay, spr, alpha)

    def _note_source_mask(self, span: ShotSpan, copy_id: str, local: int) -> None:
        if self.audit is not None:
            frame = self._source_frame_at(span, local)
            textaudit.note_source_mask(self.audit, span.id, copy_id, self.deck.text(copy_id), frame)

    def audit_report(self) -> list[dict]:
        """Entries for every string drawn so far: copy id, the exact text drawn, frame range."""
        return textaudit.report(self.audit or {}, self.reel, self.deck)

    # ---------------------------------------------------------------- frames
    def frame(self, f: int) -> np.ndarray:
        """Final frame ``f`` (transition applied)."""
        span = self.span_at(f)
        local = f - span.start_frame
        cur = self.shot_frame(span, local)
        self._last_frames[span.index] = cur
        if span.kind == "shot" and span.index > 0:
            cur = self._transition(self._transitions[span.index], span, local, cur)
        return cur

    def _prev_last(self, span: ShotSpan) -> np.ndarray:
        prev = self.spans[span.index - 1]
        hit = self._last_frames.get(prev.index)
        if hit is not None:
            return hit
        hit = self.shot_frame(prev, prev.end_frame - prev.start_frame - 1)
        self._last_frames[prev.index] = hit
        return hit

    def _transition(self, kind: str, span: ShotSpan, local: int, cur: np.ndarray) -> np.ndarray:
        if kind == "cut":
            return cur
        if kind == "flash":
            if local >= FLASH_FRAMES:
                return cur
            a = 1.0 - local / FLASH_FRAMES
            return np.clip(cur * (1 - a) + 255.0 * a + 0.5, 0, 255).astype(np.uint8)
        n = max(1, round(TRANSITION_SECONDS[kind] * self.fps))
        n = min(n, span.end_frame - span.start_frame)
        if local >= n:
            return cur
        p = (local + 1) / n
        if kind == "zoom-punch":
            s = 1.08 - 0.08 * p
            return _zoom_about_center(cur, s)
        if kind == "draw":  # over paper, not the outgoing shot
            return draw_on(cur, p)
        prev = self._prev_last(span)
        if kind == "crossfade":
            return np.clip(prev * (1 - p) + cur * p + 0.5, 0, 255).astype(np.uint8)
        # push: the incoming shot slides up over the outgoing one (which moves up with it)
        off = int(round((1 - p) * self.h))
        if off <= 0:
            return cur
        out = np.empty_like(cur)
        out[:off] = prev[self.h - off :]
        out[off:] = cur[: self.h - off]
        return out

    # ---------------------------------------------------------------- API
    def still(self, shot_id: str, t: float) -> np.ndarray:
        """Frame of ``shot_id`` at ``t`` seconds into it (transition included)."""
        span = self.span_for_shot(shot_id)
        local = int(round(t * self.fps))
        local = max(0, min(local, span.end_frame - span.start_frame - 1))
        return self.frame(span.start_frame + local)

    def still_layers(self, shot_id: str, t: float) -> list[tuple[str, np.ndarray]]:
        """The elements visible in ``shot_id`` at ``t`` seconds, bottom first, as (name, HxWx4 uint8 RGBA).

        Built from the same overlay passes as ``shot_frame``. The transition into the shot is not applied.
        An overlay's alpha is recovered by drawing it over black and over white, so a layer is exact to about
        one level per channel. Elements with nothing on screen are left out.
        """
        span = self.span_for_shot(shot_id)
        local = int(round(t * self.fps))
        local = max(0, min(local, span.end_frame - span.start_frame - 1))
        opaque = lambda fr: np.dstack([fr, np.full(fr.shape[:2], 255, np.uint8)])  # noqa: E731
        if span.kind == "end":
            return [("end_card", opaque(self._end_frame(span, local)))]
        if themes.themed(self.reel, self.reel.shots[span.index]):  # a theme page is one picture
            return [("theme", opaque(self.shot_frame(span, local)))]
        src = self.sources.frame(span, local, note=True)
        out = [("source", opaque(src))]
        passes = (
            ("product", self._overlay_product),
            ("caption", self._overlay_caption),
            ("countdown", self._overlay_countdown),
            ("callouts", self._overlay_callouts),
            ("annotations", self._overlay_annotations),
        )
        for name, fn in passes:
            black = fn(np.zeros_like(src), span, local).astype(np.float64)
            white = fn(np.full_like(src, 255), span, local).astype(np.float64)
            a = np.clip(1.0 - (white - black).mean(axis=2) / 255.0, 0.0, 1.0)
            if not (a > 0.002).any():
                continue
            rgb = np.where(a[..., None] > 0, black / np.maximum(a, 1e-6)[..., None], 0.0)
            out.append((name, np.dstack([np.clip(rgb + 0.5, 0, 255), a * 255.0 + 0.5]).astype(np.uint8)))
        return out

    def still_ora(self, shot_id: str, t: float, path) -> Path:
        """Write ``still_layers`` as an OpenRaster file: one layer per visible element, no transition."""
        from types import SimpleNamespace

        from funkbox.stills.ora import write_ora

        layers = [
            SimpleNamespace(id=n, opacity=1.0, blend="normal", rgba=px) for n, px in self.still_layers(shot_id, t)
        ]
        flat = np.zeros((self.h, self.w, 3), np.float64)
        for lay in layers:  # bottom first; the first layer is opaque
            a = lay.rgba[..., 3:4] / 255.0
            flat = lay.rgba[..., :3] * a + flat * (1 - a)
        flat8 = np.clip(flat + 0.5, 0, 255).astype(np.uint8)
        full = np.full((self.h, self.w), 255, np.uint8)
        r = SimpleNamespace(
            width=self.w,
            height=self.h,
            layers=layers,
            alpha=full,  # opaque canvas without a background layer: the first layer already covers it
            background=(0, 0, 0),
            flat_pil=Image.fromarray(np.dstack([flat8, full]), "RGBA"),
        )
        return write_ora(r, path)

    def frames(self) -> Iterator[np.ndarray]:
        for f in range(self.total_frames):
            yield self.frame(f)

    def release(self) -> None:
        self._cache.clear()
        self.sources.release()


def _page_array(page: themes.Page, width: int, height: int) -> np.ndarray:
    """A composed theme page, words on, as a frame of ``width`` x ``height``."""
    made = page.art.convert("RGB")
    made.paste(page.ink, (0, 0), page.ink)
    if made.size != (width, height):
        made = made.resize((width, height), Image.LANCZOS)
    return np.array(made)


class _Shown:
    """What the text audit reads of a sprite, for words that are part of a page."""

    def __init__(self, said) -> None:
        self.drawn = said.drawn
        self.n = len(said.text)


class _ThemeEndCard:
    """A themed closing page, answering as endcard.EndCardRenderer does: ``items`` and ``frame(t, note)``."""

    def __init__(self, page: themes.Page, width: int, height: int) -> None:
        self.still = _page_array(page, width, height)
        self.items = [endcard_mod.Item(slot, "main", said.copy_id, said, "none", 0.0) for slot, said in page.words]

    def frame(self, t: float, note=None) -> np.ndarray:
        if note is not None:
            for item in self.items:
                note(item, _Shown(item.lay))
        return self.still.copy()


def _zoom_about_center(fr: np.ndarray, s: float) -> np.ndarray:
    h, w = fr.shape[:2]
    cw, ch = w / s, h / s
    x0, y0 = (w - cw) / 2, (h - ch) / 2
    im = Image.fromarray(fr).transform((w, h), Image.AFFINE, (cw / w, 0, x0, 0, ch / h, y0), Image.BILINEAR)
    return np.asarray(im)


# --------------------------------------------------------------------------- #
@dataclass
class Plan:
    reel: Reel
    deck: CopyDeck
    spans: list[ShotSpan]
    report: "object"


def prepare(src, base_dir=None, fmt: str | None = None) -> Plan:
    """Validate a reel (dict / path / Reel) and build its timeline. ``fmt`` picks one of the reel's formats.
    Raises ReelError listing problems."""
    from .schema import ReelError
    from .validate import validate

    rep = validate(src, base_dir, fmt=fmt)
    if not rep.ok or rep.reel is None or rep.deck is None:
        raise ReelError(rep.errors or ["invalid reel"])
    return Plan(rep.reel, rep.deck, rep.spans, rep)


# --------------------------------------------------------------------------- #
# Full render
# --------------------------------------------------------------------------- #
@dataclass
class RenderOutput:
    paths: dict[str, str]
    frames: int
    width: int
    height: int
    fps: int
    seconds: float  # wall time
    duration: float  # reel length in seconds
    shots: int
    audit_ok: bool | None = None
    warnings: list[str] = field(default_factory=list)
    end_card: bool = True
    beat_ok: bool | None = None  # the beat audit's verdict; None when none was written

    def report_line(self) -> str:
        return (
            f"{self.duration:.2f}s, {self.shots} shots{' + end card' if self.end_card else ''}, "
            f"{self.width}x{self.height} @ {self.fps} fps, "
            f"{self.frames} frames rendered in {self.seconds:.1f}s"
        )


def draft_size(reel: Reel) -> tuple[int, int]:
    w = DRAFT_WIDTH
    return w, round(w * reel.settings.height / reel.settings.width) // 2 * 2


def render_reel(
    src,
    name: str,
    *,
    base_dir=None,
    out_dir: str | Path | None = None,
    draft: bool = False,
    audit: bool = False,
    depth_mode: str | None = None,
    with_audio: bool = True,
    gif: bool = False,
    progress: bool = False,
    plan: Plan | None = None,
) -> RenderOutput:
    """Render a reel to ``<out_dir>/<name>.mp4`` (+ poster PNG, optional text audit JSON; with ``audit``, a reel
    that snaps its cuts to beats also gets ``<name>.beat_audit.json``, and every reel gets ``<name>.sources.json``,
    what each shot was made from).

    ``draft``: 540 px wide, 24 fps, no depth model (parallax degrades to Ken Burns).
    """
    plan = plan or prepare(src, base_dir)
    reel, deck, spans = plan.reel, plan.deck, plan.spans
    out_dir = Path(out_dir) if out_dir else funk_out()
    out_dir.mkdir(parents=True, exist_ok=True)
    if draft:
        w, h = draft_size(reel)
        fps, dm = DRAFT_FPS, (depth_mode or "off")
    else:
        w, h, fps, dm = reel.settings.width, reel.settings.height, reel.settings.fps, (depth_mode or "auto")
    t0 = time.perf_counter()
    r = Renderer(reel, deck, spans, width=w, height=h, fps=fps, depth_mode=dm)
    if audit:
        r.audit = {}
    paths: dict[str, str] = {}
    try:

        def gen() -> Iterator[np.ndarray]:
            n = r.total_frames
            for f in range(n):
                if progress and f % 24 == 0:
                    _log(f"  frame {f}/{n}")
                yield r.frame(f)

        silent = out_dir / f"{name}.video.mp4" if with_audio else out_dir / f"{name}.mp4"
        paths = encode_video(gen(), r.w, r.h, fps, silent, poster=out_dir / f"{name}.png", gif=gif)
        final = out_dir / f"{name}.mp4"
        audio_path = None
        if with_audio:
            audio_path = _build_audio(plan, out_dir, name)
            if audio_path is not None:
                mux_audio(silent, audio_path, final)
                silent.unlink(missing_ok=True)
                paths["audio"] = str(audio_path)
            else:
                silent.replace(final)
            paths["mp4"] = str(final)
        paths.pop("video", None)
        audit_ok = beat_ok = None
        if audit:
            rep = textaudit.write(r, plan, name, out_dir)
            paths["text_audit"] = rep["path"]
            paths["captions"] = rep["srt"]
            audit_ok = rep["ok"]
            from .beataudit import write_beat_audit

            brep = write_beat_audit(reel, r.spans, fps, name, out_dir)  # r.spans: the cuts as rendered
            if brep is not None:
                paths["beat_audit"] = brep["path"]
                beat_ok = brep["ok"]
            from .sources import write_sources

            paths["sources"] = write_sources(reel, r.spans, fps, name, out_dir)["path"]
        frames, W, Hh = r.total_frames, r.w, r.h
    finally:
        r.release()
    return RenderOutput(
        paths,
        frames,
        W,
        Hh,
        fps,
        time.perf_counter() - t0,
        frames / fps,
        len(reel.shots),
        audit_ok,
        plan.report.warnings if plan.report is not None else [],
        reel.end_card is not None,
        beat_ok,
    )


def _build_audio(plan: Plan, out_dir: Path, name: str) -> Path | None:
    try:
        from . import audio
    except ImportError:
        return None
    return audio.build_mix(plan, out_dir, name)


def render_formats(src, name: str, *, base_dir=None, fmt: str | None = None, **kw) -> list[RenderOutput]:
    """Render ``fmt``, or every format the reel declares (``<name>-<format>.mp4``), or just the reel's own size
    when it declares none. ``kw`` goes to render_reel (draft, audit, out_dir, ...)."""
    from .validate import formats_of

    ids: list[str | None] = [fmt] if fmt else (formats_of(src, base_dir) or [None])
    outs = []
    for f in ids:
        plan = prepare(src, base_dir, f)
        outs.append(render_reel(None, f"{name}-{f}" if f else name, plan=plan, **kw))
    return outs
