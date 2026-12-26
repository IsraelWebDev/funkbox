"""Frame composition and encoding: shot -> source+motion -> product -> caption -> transition."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator

import numpy as np
from PIL import Image

from funkbox.config import funk_out, resolve_path
from funkbox.gl.recipe import Recipe2, load_recipe
from funkbox.media import encode_video, mux_audio, require_ffmpeg

from . import depth as depthmod
from . import callouts as callouts_mod
from . import captions as captions_mod
from . import collision
from . import endcard as endcard_mod
from . import framing
from . import grid as grid_mod
from . import motion as motionmod
from . import product as product_mod
from . import timeline as timeline_mod
from .copydeck import CopyDeck
from .schema import Reel, Shot
from .timeline import ShotSpan, resolve_transitions

DRAFT_WIDTH, DRAFT_FPS = 540, 24
TRANSITION_SECONDS = {"flash": 0.0, "push": 0.25, "crossfade": 0.3, "zoom-punch": 0.2}
FLASH_FRAMES = 3
_UNSET = object()  # "not computed yet" (None is a real beat-period result: no beat grid)


def _log(*a) -> None:
    print(*a, file=sys.stderr)


def hex_rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _camera_mode(motion_type: str, parallax_ok: bool) -> str:
    """The camera mode of a still: parallax when it has depth, Ken Burns for kenburns (and parallax without depth)."""
    if motion_type == "parallax" and parallax_ok:
        return "parallax"
    if motion_type in ("kenburns", "parallax"):
        return "kenburns"
    return "none"


ANNOTATION_DRAW_S = 0.4  # seconds for a shape to draw on, when its ``draw`` is true


def _progress(t: float, start: float, draw: bool) -> float:
    """How much of an annotation is drawn at time ``t``: 0 to 1, never falling as ``t`` rises."""
    if not draw:
        return 1.0 if t >= start else 0.0
    return min(1.0, max(0.0, (t - start) / ANNOTATION_DRAW_S))


def _partial(poly: list, p: float) -> list:
    """The first ``p`` (0 to 1) of a polyline, measured by length."""
    if p >= 1.0 or len(poly) < 2:
        return poly
    seg = [float(np.hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(poly, poly[1:])]
    left = p * sum(seg)
    out = [poly[0]]
    for (a, b), n in zip(zip(poly, poly[1:]), seg):
        if left >= n:
            out.append(b)
            left -= n
            continue
        if n > 0 and left > 0:
            f = left / n
            out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        break
    return out


def _dash_pieces(poly: list, W: int, p: float) -> list:
    """Dash segments along a polyline, drawn over its first ``p`` (0 to 1). The sample grid follows the whole line, so a
    dash stays put as ``p`` rises: on for 4% of the frame width, then off for 3%."""
    dash, period = 0.04 * W, 0.07 * W
    lengths = [float(np.hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(poly, poly[1:])]
    limit = p * sum(lengths)
    samples, s = [], 0.0  # (x, y, on), about one per pixel of the whole line
    for (a, b), n in zip(zip(poly, poly[1:]), lengths):
        steps = max(1, int(n))
        for k in range(steps):
            f = k / steps
            pos = s + f * n
            if pos > limit:
                break
            samples.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, pos % period < dash))
        s += n
    if poly and p >= 1.0:
        samples.append((poly[-1][0], poly[-1][1], s % period < dash))
    return [((x0, y0), (x1, y1)) for (x0, y0, o0), (x1, y1, o1) in zip(samples, samples[1:]) if o0 and o1]


def _draw_annotation(fr: np.ndarray, an, p: float, rgb: tuple, W: int, H: int) -> np.ndarray:
    """An annotation drawn at progress ``p`` over the frame, in frame pixels."""
    from PIL import ImageDraw

    if p <= 0 or not an.points:
        return fr
    px = [(x * W, y * H) for x, y in an.points]
    lines = []  # pixel polylines to stroke
    if an.type == "arrow":
        a, b = px[0], px[1]
        lines.append(_partial([a, b], p))
        if p >= 1.0:  # the head appears once the shaft is drawn
            ux, uy = b[0] - a[0], b[1] - a[1]
            n = float(np.hypot(ux, uy)) or 1.0
            back = (-ux / n, -uy / n)
            head = max(8.0, 0.035 * W)
            for ang in (0.45, -0.45):
                cs, sn = float(np.cos(ang)), float(np.sin(ang))
                wx = back[0] * cs - back[1] * sn
                wy = back[0] * sn + back[1] * cs
                lines.append([b, (b[0] + head * wx, b[1] + head * wy)])
    elif an.type == "dashed":
        lines.extend(list(piece) for piece in _dash_pieces(px, W, p))
    elif an.type == "x":  # two strokes: the first, then the second
        c, S = px[0], 0.06 * W
        lines.append(_partial([(c[0] - S, c[1] - S), (c[0] + S, c[1] + S)], min(1.0, 2 * p)))
        lines.append(_partial([(c[0] + S, c[1] - S), (c[0] - S, c[1] + S)], min(1.0, max(0.0, 2 * p - 1))))
    elif an.type == "check":
        c, S = px[0], 0.12 * W
        lines.append(
            _partial([(c[0] - 0.5 * S, c[1]), (c[0] - 0.15 * S, c[1] + 0.35 * S), (c[0] + 0.5 * S, c[1] - 0.35 * S)], p)
        )
    img = Image.fromarray(fr)
    d = ImageDraw.Draw(img)
    w = max(2, round(0.008 * W))
    for ln in lines:
        if len(ln) >= 2:
            d.line([(float(x), float(y)) for x, y in ln], fill=tuple(rgb), width=w, joint="curve")
    return np.array(img)


def _leader(fr: np.ndarray, a: tuple, b: tuple, rgb: tuple, W: int, H: int) -> np.ndarray:
    """A straight leader line from the fraction point ``a`` to ``b`` (a dot at ``b``), drawn over the frame."""
    from PIL import ImageDraw

    img = Image.fromarray(fr)
    d = ImageDraw.Draw(img)
    p, q = (a[0] * W, a[1] * H), (b[0] * W, b[1] * H)
    w = max(2, round(0.006 * W))
    d.line([p, q], fill=tuple(rgb), width=w)
    d.ellipse([q[0] - w, q[1] - w, q[0] + w, q[1] + w], fill=tuple(rgb))
    return np.array(img)


# --------------------------------------------------------------------------- #
# Video source: stream-decoded through ffmpeg (never loads a whole clip into RAM)
# --------------------------------------------------------------------------- #
class VideoStream:
    def __init__(
        self, path: Path, w: int, h: int, fps: int, trim: tuple[float, float] | None, loop: bool, fit: str = "cover"
    ):
        self.path, self.w, self.h, self.fps, self.trim, self.loop, self.fit = path, w, h, fps, trim, loop, fit
        self.proc: subprocess.Popen | None = None
        self.pos = 0  # frames consumed
        self.last: np.ndarray | None = None
        self.eof = False

    def _open(self) -> None:
        self.close()
        ff = require_ffmpeg()
        if self.fit == "native":  # framing.py crops/scales each frame itself
            vf = f"fps={self.fps},scale={self.w}:{self.h}"
        elif self.fit == "contain":
            vf = (
                f"fps={self.fps},scale={self.w}:{self.h}:force_original_aspect_ratio=decrease,"
                f"pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2:black"
            )
        else:
            vf = f"fps={self.fps},scale={self.w}:{self.h}:force_original_aspect_ratio=increase,crop={self.w}:{self.h}"
        cmd = [ff, "-loglevel", "error"]
        if self.loop:
            cmd += ["-stream_loop", "-1"]
        if self.trim:
            cmd += ["-ss", f"{self.trim[0]:.3f}"]
        cmd += ["-i", str(self.path)]
        if self.trim:
            cmd += ["-t", f"{self.trim[1] - self.trim[0]:.3f}"]
        cmd += ["-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**7)
        self.pos, self.eof = 0, False

    def _next(self) -> np.ndarray | None:
        assert self.proc and self.proc.stdout
        n = self.w * self.h * 3
        buf = self.proc.stdout.read(n)
        if len(buf) < n:
            self.eof = True
            return None
        self.pos += 1
        return np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)

    def frame(self, idx: int) -> np.ndarray:
        """Frame ``idx`` (0-based) at the reel fps. Past the end of a non-looping clip: hold the last frame."""
        if self.proc is None or idx < self.pos - 1:
            self._open()
            self.last = None
        while self.pos <= idx and not self.eof:
            f = self._next()
            if f is None:
                break
            self.last = f
        if self.last is None:
            raise RuntimeError(f"could not decode any frame from {self.path}")
        return self.last

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            if self.proc.stdout:
                self.proc.stdout.close()
            self.proc = None


# --------------------------------------------------------------------------- #
@dataclass
class _GridCell:
    rect: tuple[int, int, int, int]  # x, y, w, h in the output frame
    size: tuple[int, int]  # source pixels
    video: VideoStream
    label: captions_mod.Layout | None = None  # laid out for the cell, not the frame


@dataclass
class _GridState:
    cells: list[_GridCell]
    stagger: float
    bg: tuple[int, int, int]


@dataclass
class _ShotState:
    video: VideoStream | None = None
    image: motionmod.SourceTex | None = None
    parallax_ok: bool = False
    funk2: Recipe2 | None = None
    grid: _GridState | None = None
    extra: dict = field(default_factory=dict)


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
        self.depth_mode = depth_mode
        self.motion = motionmod.MotionGL(self.w, self.h)
        self._transitions = resolve_transitions(reel.shots)  # "auto" resolved once, here, for every shot
        self._state: dict[int, _ShotState] = {}
        self._vo_timings: dict[int, list | None] = {}  # shot index -> word timings of its caption, or None
        self._funk_engine = None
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

    # ---------------------------------------------------------------- sources
    def _source_frame(self, span: ShotSpan, local: int, note: bool = False) -> np.ndarray:
        """HxWx3 uint8: the shot's source through its motion, before product/caption. ``note``: record the
        grid labels drawn in the audit (only the real frame of a shot does, not a look-ahead at its middle)."""
        sh: Shot = self.reel.shots[span.index]
        stt = self._state.setdefault(span.index, _ShotState())
        src = sh.source
        if src.kind == "color":
            return np.full((self.h, self.w, 3), hex_rgb(src.value), np.uint8)
        if src.kind == "grid":
            return self._grid_frame(span, sh, stt, local, note)
        if src.kind == "video":
            if framing.needs_windowing(src, sh.motion):
                return self._windowed_video(span, sh, stt, local)
            if stt.video is None:
                stt.video = VideoStream(self._res(src.value), self.w, self.h, self.fps, src.trim, src.loop, src.fit)
            return stt.video.frame(local)
        if src.kind == "funk2":
            return self._funk2_frame(stt, src.value, local, span, src.mask_copy_id)
        if framing.needs_windowing_image(src, sh.motion):
            return self._windowed_image(span, sh, stt, local)
        # image
        t = local / max(1, span.end_frame - span.start_frame)
        if stt.image is None:
            path = self._res(src.value)
            want = sh.motion.type == "parallax"
            d = depthmod.get_depth(path, self.depth_mode) if want else None
            if want and d is None:
                motionmod._warn(
                    f"shot {sh.id}: no depth available (mode={self.depth_mode}; {depthmod.unavailable_reason() or 'model ok but not used'}); "
                    f"parallax falls back to Ken Burns"
                )
            stt.parallax_ok = d is not None
            if src.fit == "contain":
                stt.image = self._contained(path, d, src.hide)
            elif src.hide:  # not cached by path: the pixels differ from the file's
                stt.image = self.motion.upload(np.asarray(framing.hide_regions(Image.open(path), src.hide)), d)
            else:
                stt.image = self.motion.load(path, d)
        cam = motionmod.camera(sh.motion, t, _camera_mode(sh.motion.type, stt.parallax_ok))
        return self.motion.render(stt.image, cam)[..., :3]

    # ---- framed sources (framing.py): crop + scale only, for video and for `frame` motion on stills
    def _frame_u(self, span: ShotSpan, local: int) -> tuple[float, float]:
        n = span.end_frame - span.start_frame
        return local / max(1, n - 1), n / self.fps

    def _window(self, sh: Shot, span: ShotSpan, local: int, sw: int, sh_px: int) -> framing.Window:
        u, dur = self._frame_u(span, local)
        cam = (
            motionmod.camera(sh.motion, local / max(1, span.end_frame - span.start_frame), "kenburns")
            if sh.motion.type == "kenburns"
            else None
        )
        return framing.window_for(sh.motion, sh.source, u, dur, sw, sh_px, self.w, self.h, cam)

    def _windowed_video(self, span: ShotSpan, sh: Shot, stt: _ShotState, local: int) -> np.ndarray:
        src = sh.source
        if stt.video is None:
            path = self._res(src.value)
            dw, dh = framing.decode_size(framing.probe_video(path))
            rate = framing.decode_fps(self.fps, src.speed)
            stt.video = VideoStream(path, dw, dh, rate, src.trim, src.loop, "native")
            stt.extra["decode"] = (dw, dh, rate)
        dw, dh, rate = stt.extra["decode"]
        dur = (span.end_frame - span.start_frame) / self.fps
        idx = int(round(framing.source_time(local / self.fps, dur, src.speed) * rate))
        fr = stt.video.frame(idx)
        if src.hide:
            fr = np.asarray(framing.hide_regions(fr, src.hide))
        return framing.draw(fr, self._window(sh, span, local, dw, dh), self.w, self.h, src.pad)

    def _windowed_image(self, span: ShotSpan, sh: Shot, stt: _ShotState, local: int) -> np.ndarray:
        im = stt.extra.get("pil")
        if im is None:
            im = Image.open(self._res(sh.source.value)).convert("RGB")
            if sh.source.hide:
                im = framing.hide_regions(im, sh.source.hide)
            stt.extra["pil"] = im
        return framing.draw(im, self._window(sh, span, local, im.width, im.height), self.w, self.h, sh.source.pad)

    # ---- grid source: several clips side by side, each with its own label (see grid.py)
    def _beat_period(self) -> float | None:
        if not (self.reel.audio.bpm or self.reel.audio.music):
            return None
        if self._beat_period_cache is not _UNSET:  # music is analysed once per render, not once per grid shot
            return self._beat_period_cache
        from . import audio

        beats = audio.beat_grid_for(self.reel)  # a broken beat grid is an error here too, as in validate
        self._beat_period_cache = timeline_mod.beat_period(beats) if beats and len(beats) >= 2 else None
        return self._beat_period_cache

    def _grid_state(self, sh: Shot, stt: _ShotState) -> _GridState:
        if stt.grid is not None:
            return stt.grid
        g = sh.source.grid
        assert g is not None
        cells: list[_GridCell] = []
        for j, (c, rect) in enumerate(zip(g.cells, grid_mod.cell_rects(g.cols, g.rows, g.gap, self.w, self.h))):
            cw, ch = rect[2], rect[3]
            path = self._res(c.video)
            dw, dh = framing.decode_size(framing.probe_video(path))
            k = min(1.0, 2.0 * max(cw, ch) / max(dw, dh))  # no need to decode far above the cell
            dw, dh = max(2, int(dw * k) // 2 * 2), max(2, int(dh * k) // 2 * 2)
            gc = _GridCell(rect, (dw, dh), VideoStream(path, dw, dh, self.fps, None, False, "native"))
            lab = grid_mod.label_for(c, j, self.deck.text)
            if lab is not None:
                gc.label = grid_mod.layout_label(
                    lab[0],
                    lab[1],
                    c.label_style,
                    self.fonts(),
                    self.reel.brand,
                    rect,
                    self.w,
                    self.h,
                    self.reel.settings.safe_area,
                )
            cells.append(gc)
        pad = sh.source.pad
        stagger = grid_mod.stagger_seconds(g, self._beat_period()) if g.reveal == "sequence" else 0.0
        stt.grid = _GridState(cells, stagger, (0, 0, 0) if pad == "blur" else hex_rgb(pad))
        return stt.grid

    def _grid_frame(self, span: ShotSpan, sh: Shot, stt: _ShotState, local: int, note: bool) -> np.ndarray:
        g, src = sh.source.grid, sh.source
        assert g is not None
        gs = self._grid_state(sh, stt)
        t = local / self.fps
        canvas = np.empty((self.h, self.w, 3), np.uint8)
        canvas[:] = gs.bg
        for i, (c, gc) in enumerate(zip(g.cells, gs.cells)):
            since = t - grid_mod.arrival(g, i, gs.stagger)
            ps = grid_mod.pose(g, since, gc.rect[3])
            if ps is None:  # not arrived yet: neither the cell nor its label
                continue
            alpha, dy = ps
            x, y, cw, ch = gc.rect
            frm = gc.video.frame(max(0, int(round(since * self.fps))))
            win = framing.window(framing.FULL, gc.size[0], gc.size[1], cw, ch, fit=c.fit)
            tile = framing.draw(frm, win, cw, ch, src.pad)
            if gc.label is not None:  # the label arrives with its cell (reveal "none")
                spr = captions_mod.render_caption(gc.label, "none", since, None, span.duration)
                if spr is not None:
                    if note and self.audit is not None:
                        lab = grid_mod.label_for(c, i, self.deck.text)
                        self._note(
                            "grid_label",
                            span,
                            "variant_index" if c.label_index else "grid_label",
                            str(i),
                            None if c.label_index else lab[0],
                            span.start_frame + local,
                            gc.label,
                            spr,
                            alpha=alpha,
                        )
                    tile = spr.over(tile)
            # the cell drops in from above inside its own slot (clipped to it: it never covers a neighbour)
            part = tile[-dy:] if dy < 0 else tile
            dst = canvas[y : y + part.shape[0], x : x + cw]
            canvas[y : y + part.shape[0], x : x + cw] = (
                part if alpha >= 1.0 else np.clip(dst * (1.0 - alpha) + part * alpha + 0.5, 0, 255).astype(np.uint8)
            )
        if sh.motion.type in ("kenburns", "frame"):  # the shot's motion moves the whole composed grid
            return framing.draw(canvas, self._window(sh, span, local, self.w, self.h), self.w, self.h, src.pad)
        return canvas

    def camera_for(self, span: ShotSpan, local: int) -> motionmod.Camera:
        """The camera the shot's source uses at frame ``local`` (for locking a product to it)."""
        sh = self.reel.shots[span.index]
        stt = self._state.get(span.index)
        t = local / max(1, span.end_frame - span.start_frame)
        if sh.source.kind != "image" or framing.needs_windowing_image(sh.source, sh.motion):
            return motionmod.camera(sh.motion, t, "none")
        parallax_ok = stt is not None and stt.parallax_ok
        return motionmod.camera(sh.motion, t, _camera_mode(sh.motion.type, parallax_ok))

    def _contained(self, path: Path, d: np.ndarray | None, hide: tuple = ()) -> motionmod.SourceTex:
        im = Image.open(path).convert("RGB")
        if hide:
            im = framing.hide_regions(im, hide)
        sc = min(self.w / im.width, self.h / im.height)
        nw, nh = max(2, round(im.width * sc)), max(2, round(im.height * sc))
        canvas = Image.new("RGB", (self.w, self.h), (0, 0, 0))
        ox, oy = (self.w - nw) // 2, (self.h - nh) // 2
        canvas.paste(im.resize((nw, nh), Image.LANCZOS), (ox, oy))
        dd = None
        if d is not None:
            dd = np.zeros((self.h, self.w), np.float32)
            dd[oy : oy + nh, ox : ox + nw] = np.asarray(Image.fromarray(d, mode="F").resize((nw, nh), Image.BILINEAR))
        return self.motion.upload(np.asarray(canvas), dd)

    def _funk2_frame(self, stt: _ShotState, path: str, local: int, span=None, copy_id: str | None = None) -> np.ndarray:
        from funkbox.gl.engine import Engine
        from funkbox.gl.recipe import _check_mask

        if stt.funk2 is None:
            rec = load_recipe(self._res(path))
            rec.text = None  # text only ever comes from the copy deck
            rec.settings.width, rec.settings.height = self.w, self.h
            if copy_id is not None:
                masked = [lay for lay in rec.layers if isinstance(lay.mask, dict)]
                if len(masked) != 1:
                    raise ValueError(f"{path}: mask_copy_id needs exactly one text-masked layer (found {len(masked)})")
                masked[0].mask = {**masked[0].mask, "text": self.deck.text(copy_id)}
                _check_mask(masked[0], None)
            stt.funk2 = rec
        if copy_id is not None and self.audit is not None:
            self._note_source_mask(span, copy_id, self.deck.text(copy_id), local)
        if self._funk_engine is None:
            self._funk_engine = Engine(self.w, self.h, ctx=self.motion.ctx)
        rec = stt.funk2
        return self._funk_engine.render(rec, local % rec.settings.frames, grain=True)[..., :3]

    # ---------------------------------------------------------------- composition
    def shot_frame(self, span: ShotSpan, local: int) -> np.ndarray:
        """Composed frame of a shot (source + product + caption), without its transition."""
        if span.kind == "end":
            return self._end_frame(span, local)
        fr = self._source_frame(span, local, note=True)
        fr = self._overlay_product(fr, span, local)
        fr = self._overlay_caption(fr, span, local)
        fr = self._overlay_countdown(fr, span, local)
        fr = self._overlay_callouts(fr, span, local)
        fr = self._overlay_annotations(fr, span, local)
        return fr

    def product(self, span: ShotSpan) -> product_mod.ProductCompositor | None:
        sh = self.reel.shots[span.index]
        if sh.product is None:
            return None
        stt = self._state.setdefault(span.index, _ShotState())
        pc = stt.extra.get("product")
        if pc is None:
            pc = stt.extra["product"] = product_mod.ProductCompositor(
                self._res(sh.product.image), sh.product, self.w, self.h
            )
            if sh.product.match_color > 0:
                bg0 = self._source_frame(span, 0)
                pc.fit_transform(bg0, self.camera_for(span, 0))
        return pc

    def _overlay_product(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        pc = self.product(span)
        if pc is None:
            return fr
        return pc.draw(fr, self.camera_for(span, local))

    def fonts(self) -> captions_mod.Fonts:
        if self._fonts is None:
            self._fonts = captions_mod.fonts_for(self.reel.brand, self.reel.base_dir)
        return self._fonts

    def _caption_free_mid_frame(self, span: ShotSpan) -> np.ndarray:
        """The shot's frame at its middle, WITHOUT the caption (same composition as shot_frame minus
        _overlay_caption), so auto box colour / auto anchor can follow the shot itself."""
        mid = (span.end_frame - span.start_frame) // 2
        return self._overlay_product(self._source_frame(span, mid), span, mid)

    def caption_layout(self, span: ShotSpan) -> captions_mod.Layout | None:
        sh = self.reel.shots[span.index]
        if sh.caption is None:
            return None
        stt = self._state.setdefault(span.index, _ShotState())
        lay = stt.extra.get("caption")
        if lay is None:
            c = sh.caption
            style = captions_mod.load_style(c.style)
            if c.highlight is not None:  # a caption's own highlight overrides its style's
                style = replace(style, highlight=c.highlight)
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

                def lay_for(a: str, w: int, h: int, sa: str, _c=c, _s=style) -> captions_mod.Layout:
                    return captions_mod.layout_block(
                        _c.copy_id,
                        self.deck.text(_c.copy_id),
                        _s,
                        self.fonts(),
                        self.reel.brand,
                        w,
                        h,
                        anchor=a,
                        safe_area=sa,
                    )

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
            lay = stt.extra["caption"] = captions_mod.layout_block(
                c.copy_id,
                self.deck.text(c.copy_id),
                style,
                self.fonts(),
                self.reel.brand,
                self.w,
                self.h,
                anchor=anchor,
                safe_area=self.reel.settings.safe_area,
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
        stt = self._state.setdefault(0, _ShotState())
        lay = stt.extra.get("hook")
        if lay is None:
            c = self.reel.shots[0].caption
            style = captions_mod.load_style(c.style)
            if c.highlight is not None:  # the caption's own highlight, as in caption_layout
                style = replace(style, highlight=c.highlight)
            style = captions_mod.hook_style(style)
            lay = stt.extra["hook"] = captions_mod.layout_block(
                c.copy_id,
                self.deck.text(c.copy_id),
                style,
                self.fonts(),
                self.reel.brand,
                self.w,
                self.h,
                anchor="center",
                safe_area=self.reel.settings.safe_area,
            )
        return lay

    def callout_layout(self, span: ShotSpan, i: int) -> tuple:
        """The label of callout ``i`` on this shot, centred on its anchor and pulled into the safe area, and its colour."""
        co = self.reel.shots[span.index].callouts[i]
        stt = self._state.setdefault(span.index, _ShotState())
        got = stt.extra.get(("callout", i))
        if got is None:
            style = captions_mod.load_style(co.style)
            base = captions_mod.layout_block(
                co.copy_id,
                self.deck.text(co.copy_id),
                style,
                self.fonts(),
                self.reel.brand,
                self.w,
                self.h,
                anchor="center",
                safe_area=self.reel.settings.safe_area,
            )
            lay, _ = captions_mod.place_callout(base, co.at, self.w, self.h, self.reel.settings.safe_area)
            rgb = captions_mod.colour(style.box, self.reel.brand) or (255, 255, 255)
            got = stt.extra[("callout", i)] = (lay, rgb)
        return got

    def _overlay_annotations(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """Annotation shapes on screen at this frame, each at its draw-on progress. They carry no text, so the audit skips them."""
        sh = self.reel.shots[span.index]
        if not sh.annotations:
            return fr
        t = local / self.fps
        rgb = hex_rgb(self.reel.brand.primary)
        for an in sh.annotations:
            end = span.duration if an.end is None else an.end
            if not (an.start <= t < end):
                continue
            fr = _draw_annotation(fr, an, _progress(t, an.start, an.draw), rgb, self.w, self.h)
        return fr

    def _overlay_countdown(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """The countdown number due at this frame. The last one holds until the shot ends."""
        cd = self.reel.shots[span.index].countdown
        if cd is None:
            return fr
        step = timeline_mod.countdown_step(cd, self._beat_period())
        values = cd.values
        # half a source frame of slack: a beat that falls between two frames belongs to the nearer one
        i = min(len(values) - 1, int((local / self.fps + 0.5 / self.fps) / step))
        stt = self._state.setdefault(span.index, _ShotState())
        lay = stt.extra.get(("countdown", i))
        if lay is None:
            base = captions_mod.layout_block(
                "countdown",
                str(values[i]),
                captions_mod.load_style(cd.style),
                self.fonts(),
                self.reel.brand,
                self.w,
                self.h,
                anchor="center",
                safe_area=self.reel.settings.safe_area,
            )
            lay, _ = captions_mod.place_callout(base, cd.at, self.w, self.h, self.reel.settings.safe_area)
            stt.extra[("countdown", i)] = lay
        spr = captions_mod.render_caption(lay, "none", 0.0)
        if spr is None:
            return fr
        if self.audit is not None:
            self._note("countdown", span, "countdown", str(i), None, span.start_frame + local, lay, spr)
        return spr.over(fr)

    def _overlay_callouts(self, fr: np.ndarray, span: ShotSpan, local: int) -> np.ndarray:
        """Callout labels (and their leader lines) that are on screen at this frame: start <= t < end."""
        sh = self.reel.shots[span.index]
        t = local / self.fps
        for i, co in enumerate(sh.callouts):
            end = span.duration if co.end is None else co.end
            if not (co.start <= t < end):
                continue
            lay, rgb = self.callout_layout(span, i)
            spr = captions_mod.render_caption(lay, "none", 0.0)  # the whole label at once
            if spr is None:
                continue
            if co.line_to is not None:
                every = callouts_mod.repeat_seconds(co, self._beat_period() if co.line_every else None)
                fr = _leader(fr, co.at, callouts_mod.line_end(co, t, every), rgb, self.w, self.h)
            if self.audit is not None:
                self._note("callout", span, "callout", str(i), co.copy_id, span.start_frame + local, lay, spr)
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
        if self.audit is not None:
            self._note(
                "caption",
                span,
                slot,
                "main",
                self.reel.shots[span.index].caption.copy_id,
                span.start_frame + local,
                lay,
                spr,
            )
        return spr.over(fr)

    def endcard(self) -> endcard_mod.EndCardRenderer:
        if self._endcard is None:
            self._endcard = endcard_mod.EndCardRenderer(self.reel, self.deck, self.w, self.h, self.fonts(), self._res)
        return self._endcard

    def _end_frame(self, span: ShotSpan, local: int) -> np.ndarray:
        def note(it, spr):
            if self.audit is not None:
                self._note("end_card", span, it.slot, it.instance, it.copy_id, span.start_frame + local, it.lay, spr)

        return self.endcard().frame(local / self.fps, note)

    # ---- exactness audit
    def _note_source_mask(self, span: ShotSpan, copy_id: str, text: str, local: int) -> None:
        """A funk2 shot's text mask is its copy line: one audit entry per shot, covering every frame it shows."""
        assert self.audit is not None
        key = f"{span.id}/source_mask/0"
        f0 = int(round((span.start_frame + local) * (self.src_fps / self.fps)))
        e = self.audit.get(key)
        if e is None:
            e = self.audit[key] = {
                "kind": "source",
                "shot": span.id,
                "slot": "source_mask",
                "instance": "0",
                "copy_id": copy_id,
                "first_frame": f0,
                "last_frame": f0,
                "chars": len(text),
                "text": text,
                "complete_frame": f0,
                "opaque_frame": f0,
                "drawn_lines": [text],
            }
        e["last_frame"] = f0

    def _note(
        self,
        kind: str,
        span: ShotSpan,
        slot: str,
        instance: str,
        copy_id: str,
        gframe: int,
        lay: captions_mod.Layout,
        spr: captions_mod.Sprite,
        alpha: float | None = None,
    ) -> None:
        assert self.audit is not None
        key = f"{span.id}/{slot}/{instance}"
        e = self.audit.get(key)
        scale = self.src_fps / self.fps
        f0 = int(round(gframe * scale))
        if e is None:
            e = self.audit[key] = {
                "kind": kind,
                "shot": span.id,
                "slot": slot,
                "instance": instance,
                "copy_id": copy_id,
                "first_frame": f0,
                "last_frame": f0,
                "chars": -1,
                "text": "",
                "complete_frame": None,
                "opaque_frame": None,
                "drawn_lines": [],
            }
        e["last_frame"] = f0
        if spr.n > e["chars"] or e["chars"] < 0:
            e["chars"] = spr.n
            e["drawn_lines"] = list(spr.drawn)
            e["text"] = lay.reconstruct(spr.drawn)
        if e["complete_frame"] is None and e["text"] == lay.text:
            e["complete_frame"] = f0
        # "complete" is the exact text being drawn, which a fading cell can do at low opacity; "opaque" is when it can be read
        if alpha is not None and alpha >= 1.0 and e["opaque_frame"] is None and e["text"] == lay.text:
            e["opaque_frame"] = f0

    def _generated_or_copy_text(self, e: dict) -> str:
        """What an audit entry should read: its copy line, or the number funkbox generated for it."""
        if e["slot"] == "variant_index":
            return str(int(e["instance"]) + 1)
        if e["slot"] == "countdown":
            return str(self.reel.shot(e["shot"]).countdown.values[int(e["instance"])])
        return self.deck.text(e["copy_id"])

    def audit_report(self) -> list[dict]:
        """Entries for every string drawn so far: copy id, the exact text drawn, frame range."""
        out = []
        for e in (self.audit or {}).values():
            d = {k: v for k, v in e.items() if k != "chars"}
            want = self._generated_or_copy_text(e)
            d["text_exact"] = e["text"] == want
            d["frames"] = [e["first_frame"], e["last_frame"]]
            out.append(d)
        return out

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
        src = self._source_frame(span, local, note=True)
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
        for s in self._state.values():
            if s.video:
                s.video.close()
            if s.grid:
                for gc in s.grid.cells:
                    gc.video.close()
        self._state.clear()
        if self._funk_engine is not None:
            self._funk_engine.release()
            self._funk_engine = None
        self.motion.release()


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
            rep = _audit_json(r, plan, name, out_dir)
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


def _audit_json(r: Renderer, plan: Plan, name: str, out_dir: Path) -> dict:
    """Write <name>.text_audit.json: every string drawn, its copy id and frame range."""
    from . import audio

    voice = (
        audio.voice_audit_entries(plan.deck, plan.spans, plan.reel.settings.fps) if plan.reel.audio.voiceover else []
    )
    entries = sorted(r.audit_report() + voice, key=lambda e: (e["first_frame"], e["shot"], e["slot"], e["instance"]))
    expected = set()
    for sh in plan.reel.shots:
        if sh.vo and plan.reel.audio.voiceover:
            expected.add(f"{sh.id}/voiceover/{sh.vo}")
        if sh.caption:
            expected.add(f"{sh.id}/caption/main")
        if getattr(sh, "countdown", None):
            expected.update(f"{sh.id}/countdown/{i}" for i in range(len(sh.countdown.values)))
        if sh.source.mask_copy_id:
            expected.add(f"{sh.id}/source_mask/0")
        if sh.source.grid is not None:
            for j, cell in enumerate(sh.source.grid.cells):
                if cell.label_index:
                    expected.add(f"{sh.id}/variant_index/{j}")
                elif cell.label:
                    expected.add(f"{sh.id}/grid_label/{j}")
    if plan.reel.end_card:
        for it in r.endcard().items:
            expected.add(f"end_card/{it.slot}/{it.instance}")

    def key(e: dict) -> str:
        return f"{e['shot']}/{e['slot']}/{e['instance']}"

    seen = {key(e) for e in entries}
    missing = sorted(expected - seen)
    inexact = [key(e) for e in entries if not e["text_exact"]]
    incomplete = [key(e) for e in entries if e["complete_frame"] is None]
    ok = not missing and not inexact
    deck = str(plan.deck.path)
    try:  # relative to the audit file, so audits can be committed and shared
        deck = os.path.relpath(deck, out_dir).replace(os.sep, "/")
    except ValueError:  # another drive on Windows
        pass
    doc = {
        "reel": name,
        "copy_deck": deck,
        "tts": {"mode": audio.tts_mode(plan.reel.audio.voice), "voice": plan.reel.audio.voice}
        if plan.reel.audio.voiceover
        else None,
        "fps": plan.reel.settings.fps,
        "ok": ok,
        "missing": missing,
        "inexact": inexact,
        "never_fully_typed": incomplete,
        "entries": entries,
    }
    hidden = [
        {"shot": sh.id, "rects": [list(r) for r in getattr(sh.source, "hide", ())]}
        for sh in plan.reel.shots
        if getattr(sh.source, "hide", ())
    ]
    if hidden:  # regions blurred out of a source (source.hide), so a review can see what was covered
        doc["hidden"] = hidden
    path = out_dir / f"{name}.text_audit.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    srt = out_dir / f"{name}.srt"
    srt.write_text(captions_srt(entries, plan.reel.settings.fps), encoding="utf-8")
    return {"path": str(path), "ok": ok, "srt": str(srt)}


def _srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def captions_srt(entries: list[dict], fps: int) -> str:
    """SubRip captions from text audit entries: one cue per shot caption, timed from its first to its last drawn
    frame, with the exact approved text (the same strings the audit checked), ready to upload as closed captions."""
    cues = sorted(
        (e for e in entries if e.get("kind") == "caption" and e.get("slot") == "caption"),
        key=lambda e: e["first_frame"],
    )
    blocks = [
        f"{i}\n{_srt_time(e['first_frame'] / fps)} --> {_srt_time((e['last_frame'] + 1) / fps)}\n{e['text']}\n"
        for i, e in enumerate(cues, start=1)
    ]
    return "\n".join(blocks)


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
