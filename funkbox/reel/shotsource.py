"""The picture of a shot before anything is laid over it: its colour, still, clip, loop or grid of clips, moved by the
shot's motion."""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageOps

from funkbox.config import resolve_path
from funkbox.gl.recipe import Recipe2, load_recipe
from funkbox.media import require_ffmpeg
from funkbox.video import smooth

from . import captions as captions_mod
from . import depth as depthmod
from . import framing
from . import grid as grid_mod
from . import motion as motionmod
from .copydeck import CopyDeck
from .schema import Reel, Shot, hex_rgb
from .timeline import ShotSpan


def _camera_mode(motion_type: str, parallax_ok: bool) -> str:
    """The camera mode of a still: parallax when it has depth, Ken Burns for kenburns (and parallax without depth)."""
    if motion_type == "parallax" and parallax_ok:
        return "parallax"
    if motion_type in ("kenburns", "parallax"):
        return "kenburns"
    return "none"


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


@dataclass
class _GridCell:
    rect: tuple[int, int, int, int]  # x, y, w, h in the output frame
    size: tuple[int, int]  # source pixels
    video: VideoStream | None  # None: a still cell
    label: captions_mod.Layout | None = None  # laid out for the cell, not the frame
    still: np.ndarray | None = None  # an image cell's tile, drawn once
    card: grid_mod.Card | None = None  # frame "card"


@dataclass
class _GridState:
    cells: list[_GridCell]
    stagger: float
    bg: tuple[int, int, int]


@dataclass
class _SourceState:
    video: VideoStream | None = None
    image: motionmod.SourceTex | None = None
    parallax_ok: bool = False
    funk2: Recipe2 | None = None
    grid: _GridState | None = None
    extra: dict = field(default_factory=dict)


class ShotSources:
    """Draws the source of any shot at one frame size, and keeps what that needs open (decoders, textures, one loop
    engine) until ``release``. ``fonts``, ``beat_period``, ``note`` and ``note_mask`` are the renderer's: a grid draws
    labels and staggers its cells to the beat, and text drawn here is audited like any other."""

    def __init__(
        self,
        reel: Reel,
        deck: CopyDeck,
        width: int,
        height: int,
        fps: int,
        depth_mode: str,
        *,
        fonts: Callable,
        beat_period: Callable,
        note: Callable,
        note_mask: Callable,
    ):
        self.reel, self.deck = reel, deck
        self.w, self.h, self.fps, self.depth_mode = width, height, fps, depth_mode
        self.motion = motionmod.MotionGL(width, height)
        self._fonts, self._beat_period, self._note, self._note_mask = fonts, beat_period, note, note_mask
        self._state: dict[int, _SourceState] = {}
        self._funk_engine = None

    def _res(self, p: str) -> Path:
        return resolve_path(p, self.reel.base_dir)

    def frame(self, span: ShotSpan, local: int, note: bool = False) -> np.ndarray:
        """HxWx3 uint8: the shot's source through its motion, before product/caption. ``note``: record the
        grid labels drawn in the audit (only the real frame of a shot does, not a look-ahead at its middle)."""
        sh: Shot = self.reel.shots[span.index]
        stt = self._state.setdefault(span.index, _SourceState())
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

    def _windowed_video(self, span: ShotSpan, sh: Shot, stt: _SourceState, local: int) -> np.ndarray:
        src = sh.source
        if stt.video is None:
            path, trim = self._res(src.value), src.trim
            info = framing.probe_video(path)
            dw, dh = framing.decode_size(info)
            rate = framing.decode_fps(self.fps, src.speed, info.fps)
            if src.smooth and (need := smooth.rate_for(info.fps, self.fps, src.speed)):
                seconds = (span.end_frame - span.start_frame) / self.fps
                start, end = trim or (0.0, info.duration or math.inf)
                length = min(end - start, framing.source_time(seconds, seconds, src.speed) + 0.1)
                dw, dh = smooth._fit(dw, dh) or (dw, dh)
                path, trim, rate = smooth.cached_piece(path, start, length, need, (dw, dh), info.fps), None, need
            stt.video = VideoStream(path, dw, dh, rate, trim, src.loop, "native")
            stt.extra["decode"] = (dw, dh, rate)
        dw, dh, rate = stt.extra["decode"]
        dur = (span.end_frame - span.start_frame) / self.fps
        idx = int(round(framing.source_time(local / self.fps, dur, src.speed) * rate))
        fr = stt.video.frame(idx)
        if src.hide:
            fr = np.asarray(framing.hide_regions(fr, src.hide))
        return framing.draw(fr, self._window(sh, span, local, dw, dh), self.w, self.h, src.pad)

    def _windowed_image(self, span: ShotSpan, sh: Shot, stt: _SourceState, local: int) -> np.ndarray:
        im = stt.extra.get("pil")
        if im is None:
            im = Image.open(self._res(sh.source.value)).convert("RGB")
            if sh.source.hide:
                im = framing.hide_regions(im, sh.source.hide)
            stt.extra["pil"] = im
        return framing.draw(im, self._window(sh, span, local, im.width, im.height), self.w, self.h, sh.source.pad)

    # ---- grid source: several clips side by side, each with its own label (see grid.py)
    def _grid_state(self, sh: Shot, stt: _SourceState) -> _GridState:
        if stt.grid is not None:
            return stt.grid
        g = sh.source.grid
        assert g is not None
        cells: list[_GridCell] = []
        pad = sh.source.pad
        bg = (0, 0, 0) if pad == "blur" else hex_rgb(pad)
        for j, (c, rect) in enumerate(zip(g.cells, grid_mod.cell_rects(g.cols, g.rows, g.gap, self.w, self.h))):
            cw, ch = rect[2], rect[3]
            card = grid_mod.Card(j, cw, ch, bg) if g.frame == "card" else None
            if c.image is not None:
                im = ImageOps.exif_transpose(Image.open(self._res(c.image))).convert("RGB")
                gc = _GridCell(rect, im.size, None, card=card)
                gc.still = self._grid_tile(gc, c.fit, im, pad)
            else:
                path = self._res(c.video)
                dw, dh = framing.decode_size(framing.probe_video(path))
                k = min(1.0, 2.0 * max(cw, ch) / max(dw, dh))  # no need to decode far above the cell
                dw, dh = max(2, int(dw * k) // 2 * 2), max(2, int(dh * k) // 2 * 2)
                gc = _GridCell(rect, (dw, dh), VideoStream(path, dw, dh, self.fps, None, False, "native"), card=card)
            lab = grid_mod.label_for(c, j, self.deck.text)
            if lab is not None:
                gc.label = grid_mod.layout_label(
                    lab[0],
                    lab[1],
                    c.label_style,
                    self._fonts(),
                    self.reel.brand,
                    rect,
                    self.w,
                    self.h,
                    self.reel.settings.safe_area,
                )
            cells.append(gc)
        stagger = grid_mod.stagger_seconds(g, self._beat_period()) if g.reveal == "sequence" else 0.0
        stt.grid = _GridState(cells, stagger, bg)
        return stt.grid

    def _grid_tile(self, gc: _GridCell, fit: str, picture, pad: str) -> np.ndarray:
        """A cell's picture cropped or padded to the cell, or to the photo area of its card."""
        cw, ch = gc.rect[2:] if gc.card is None else gc.card.photo[2:]
        win = framing.window(framing.FULL, gc.size[0], gc.size[1], cw, ch, fit=fit)
        tile = framing.draw(picture, win, cw, ch, pad)
        return tile if gc.card is None else gc.card.draw(tile)

    def _grid_frame(self, span: ShotSpan, sh: Shot, stt: _SourceState, local: int, note: bool) -> np.ndarray:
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
            if gc.video is None:
                tile = gc.still
            else:
                frm = gc.video.frame(max(0, int(round(since * self.fps))))
                tile = self._grid_tile(gc, c.fit, frm, src.pad)
            if gc.label is not None:  # the label arrives with its cell (reveal "none")
                spr = captions_mod.render_caption(gc.label, "none", since, None, span.duration)
                if spr is not None:
                    if note:
                        lab = grid_mod.label_for(c, i, self.deck.text)
                        self._note(
                            "grid_label",
                            span,
                            "variant_index" if c.label_index else "grid_label",
                            str(i),
                            None if c.label_index else lab[0],
                            local,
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

    def _funk2_frame(
        self, stt: _SourceState, path: str, local: int, span=None, copy_id: str | None = None
    ) -> np.ndarray:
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
        if copy_id is not None:
            self._note_mask(span, copy_id, local)
        if self._funk_engine is None:
            self._funk_engine = Engine(self.w, self.h, ctx=self.motion.ctx)
        rec = stt.funk2
        return self._funk_engine.render(rec, local % rec.settings.frames, grain=True)[..., :3]

    def release(self) -> None:
        for s in self._state.values():
            if s.video:
                s.video.close()
            if s.grid:
                for gc in s.grid.cells:
                    if gc.video:
                        gc.video.close()
        self._state.clear()
        if self._funk_engine is not None:
            self._funk_engine.release()
            self._funk_engine = None
        self.motion.release()
