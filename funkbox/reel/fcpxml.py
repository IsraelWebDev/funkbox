"""Export a reel's cut as an FCPXML 1.10 timeline plus an .srt of its captions, to finish it in another editor.

    funkbox reel export-timeline my.reel.json -o out/my.fcpxml

The export is the reel's resolved timeline (the same spans a render uses: beat-snapped, whole frames): each shot's
source file in order, with its trim and length, the music bed under the whole cut, and the approved caption of each
shot as an SRT cue timed to that shot. Final Cut Pro and DaVinci Resolve import FCPXML 1.10.

Framing travels: a shot's crop (a cover crop, ``focus``) and its ``frame`` push-in are written as an
``adjust-transform`` (scale and position) on the clip, keyframed every few frames for a push-in, so the editor shows
the same window of the source the render does. Everything else funkbox draws at render time (parallax and Ken Burns
motion, transitions, speed ramps, caption styles, product overlays, callouts, annotations, grids, shader text masks,
padding colour or blur, the end card and the voiceover) is not in the file; ``notes`` lists what was left out, shot by
shot.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path

from funkbox.config import resolve_path

from . import framing
from .render import prepare
from .textaudit import srt_time

#: frames between two transform keyframes of a push-in (plus one on the piece's last frame); the editor interpolates
#: linearly between them, so an eased push-in stays within a fraction of a pixel of the render at this spacing
KEY_STEP = 5
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


@dataclass
class TimelineExport:
    fcpxml: str
    srt: str
    notes: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    clips: int = 0


def _t(frames: int, fps: int) -> str:
    """FCPXML time: a whole number of frames as a rational number of seconds."""
    return "0s" if frames == 0 else f"{frames}/{fps}s"


def _num(v: float) -> str:
    v = round(v, 4)
    return "0" if v == 0 else f"{v:g}"


def _pose(win: framing.Window, src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[float, float, float]:
    """The FCPXML transform that shows ``win`` of a source the editor has conformed to the frame with "fit":
    (scale, position x, position y). Position is in FCPXML units (the frame height is 100), origin at the centre,
    y up."""
    fit = min(out_w / src_w, out_h / src_h)
    zoom = out_w / max(1e-9, (win.x1 - win.x0) * fit)
    cx, cy = (win.x0 + win.x1) / 2, (win.y0 + win.y1) / 2
    dx, dy = (cx - src_w / 2) * fit * zoom, (cy - src_h / 2) * fit * zoom
    return zoom, -dx / out_h * 100, dy / out_h * 100


def _transform(
    sh, path: Path, still: bool, shot_frames: int, first: int, count: int, local0: int, fps: int, w: int, h: int
) -> str:
    """``adjust-transform`` for frames [first, first + count) of a shot placed at clip-local frame ``local0``, or ""
    when the render shows exactly what the editor's own fit shows."""
    if still:
        sw, shp = framing.image_size(path)
    else:
        info = framing.probe_video(path)
        sw, shp = info.width, info.height
    secs = shot_frames / fps

    def pose(k: int) -> tuple[float, float, float]:
        u = (first + k) / max(1, shot_frames - 1)  # the render's own progress for that frame
        return _pose(framing.window_for(sh.motion, sh.source, u, secs, sw, shp, w, h), sw, shp, w, h)

    ks = sorted({*range(0, count, KEY_STEP), count - 1}) if sh.motion.type == "frame" else [0]
    poses = [pose(k) for k in ks]
    if all(abs(z - 1) < 1e-4 and abs(x) < 1e-4 and abs(y) < 1e-4 for z, x, y in poses):
        return ""
    z0, x0, y0 = poses[0]
    head = f'<adjust-transform position="{_num(x0)} {_num(y0)}" scale="{_num(z0)} {_num(z0)}"'
    if len({tuple(round(v, 4) for v in p) for p in poses}) == 1:
        return head + "/>"
    pos = "".join(
        f'<keyframe time="{_t(local0 + k, fps)}" value="{_num(x)} {_num(y)}" curve="linear"/>'
        for k, (_, x, y) in zip(ks, poses)
    )
    scl = "".join(
        f'<keyframe time="{_t(local0 + k, fps)}" value="{_num(z)} {_num(z)}"/>' for k, (z, _, _) in zip(ks, poses)
    )
    return (
        head
        + f'><param name="position"><keyframeAnimation>{pos}</keyframeAnimation></param>'
        + f'<param name="scale"><keyframeAnimation>{scl}</keyframeAnimation></param></adjust-transform>'
    )


def _media_frames(path: Path, fps: int) -> int:
    from funkbox.video.clip import duration_of

    return max(1, round(duration_of(path) * fps))


def _q(s: str) -> str:
    return html.escape(str(s), quote=True)


def _el(open_tag: str, children: str = "") -> tuple[str, str]:
    """A spine item: its opening tag without the closing bracket, and its children (adjustments, connected clips)."""
    return open_tag, children


def _close(item: tuple[str, str]) -> str:
    open_tag, children = item
    if not children:
        return open_tag + "/>"
    return f"{open_tag}>{children}</{open_tag[1 : open_tag.index(' ')]}>"


def export_timeline(src, base_dir=None, fmt: str | None = None) -> TimelineExport:
    """Build the FCPXML and SRT text for a reel (dict / path / Reel). Raises ReelError when the reel is invalid."""
    plan = prepare(src, base_dir, fmt=fmt)
    reel, deck = plan.reel, plan.deck
    fps = int(reel.settings.fps)
    w, h = int(reel.settings.width), int(reel.settings.height)
    notes: list[str] = []

    resources = [
        f'<format id="r1" name="FFVideoFormat{w}x{h}p{fps}" frameDuration="1/{fps}s" width="{w}" height="{h}"/>'
    ]
    assets: dict[str, tuple[str, int | None]] = {}  # path -> (resource id, media frames; None for a still)

    def asset(path: Path, still: bool, audio: bool = False) -> tuple[str, int | None]:
        key = str(path)
        if key not in assets:
            rid = f"r{len(resources) + 1}"
            n = None if still else _media_frames(path, fps)
            dur = "0s" if still else _t(n, fps)
            kind = 'hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if audio else 'hasVideo="1"'
            fmt_attr = "" if audio else ' format="r1"'
            resources.append(
                f'<asset id="{rid}" name="{_q(path.stem)}" start="0s" duration="{dur}" {kind}{fmt_attr}>'
                f'<media-rep kind="original-media" src="{_q(path.resolve().as_uri())}"/></asset>'
            )
            assets[key] = (rid, n)
        return assets[key]

    spine: list[tuple[str, str]] = []
    first_start = 0  # local start (frames) of the first spine item: the music's offset is in that item's time
    cues: list[tuple[int, int, str]] = []
    clips = 0
    shots = {s.id: s for s in reel.shots}
    for sp in plan.spans:
        off, n = sp.start_frame, sp.frames
        if sp.kind == "end":
            spine.append(_el(f'<gap name="end card" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"'))
            notes.append("end_card: left as a gap of its length (the end card is drawn at render time)")
            continue
        sh = shots[sp.id]
        src_ = sh.source
        name = _q(sh.id)
        if src_.kind in ("image", "video"):
            path = resolve_path(src_.value, reel.base_dir)
            still = src_.kind == "image" or path.suffix.lower() in IMAGE_EXTS
            framed = sh.motion.type in ("none", "frame")

            def tf(first: int, count: int, local0: int) -> str:
                return _transform(sh, path, still, n, first, count, local0, fps, w, h) if framed else ""

            if still:
                rid, _ = asset(path, True)
                spine.append(
                    _el(
                        f'<video ref="{rid}" name="{name}" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"',
                        tf(0, n, 0),
                    )
                )
                clips += 1
            else:
                rid, media = asset(path, False)
                t0, t1 = src_.trim if src_.trim else (0.0, media / fps)
                a, b = round(t0 * fps), min(media, max(round(t0 * fps) + 1, round(t1 * fps)))
                placed, at = 0, off
                if not spine:
                    first_start = a
                while placed < n:  # a loop repeats its trimmed span; a clip that runs out is cut short
                    take = min(b - a, n - placed)
                    spine.append(
                        _el(
                            f'<asset-clip ref="{rid}" name="{name}" offset="{_t(at, fps)}" start="{_t(a, fps)}" '
                            f'duration="{_t(take, fps)}"',
                            tf(placed, take, a),
                        )
                    )
                    clips += 1
                    placed, at = placed + take, at + take
                    if not src_.loop:
                        break
                if placed < n:
                    spine.append(
                        _el(
                            f'<gap name="{name} hold" offset="{_t(at, fps)}" start="0s" duration="{_t(n - placed, fps)}"'
                        )
                    )
                    notes.append(
                        f"{sh.id}: the clip runs out {(n - placed) / fps:.2f}s early; the render holds its last frame, the export leaves a gap"
                    )
                if src_.smooth:
                    notes.append(f"{sh.id}: smooth (in-between frames) not carried over")
                if tuple(src_.speed) != (1.0, 1.0):
                    notes.append(f"{sh.id}: speed ramp {list(src_.speed)} not carried over (played at 1x)")
        else:
            spine.append(_el(f'<gap name="{name}" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"'))
            notes.append(f"{sh.id}: a {src_.kind} source is drawn at render time; left as a gap")
        if sh.motion.type not in ("none", "frame") or (
            sh.motion.type == "frame" and src_.kind not in ("image", "video")
        ):
            notes.append(f"{sh.id}: {sh.motion.type} motion not carried over")
        if src_.kind in ("image", "video") and src_.hide:
            notes.append(f"{sh.id}: hidden regions (source.hide) not carried over; the clip shows them")
        if src_.kind in ("image", "video") and src_.fit == "contain" and src_.pad != "#000000":
            notes.append(f"{sh.id}: padding {src_.pad!r} not carried over (the editor pads with black)")
        if sp.index > 0 and sh.transition_in not in ("cut", "none"):
            notes.append(f"{sh.id}: transition {sh.transition_in!r} not carried over (a straight cut)")
        if sh.product or sh.callouts or sh.annotations or sh.countdown:
            notes.append(f"{sh.id}: overlays (product, countdown, callouts or annotations) not carried over")
        if sh.caption and sh.caption.copy_id:
            cues.append((off, off + n, deck.text(sh.caption.copy_id)))

    total = plan.spans[-1].end_frame if plan.spans else 0
    music = ""
    if reel.audio.music and spine:
        mpath = resolve_path(reel.audio.music, reel.base_dir)
        rid, media = asset(mpath, False, audio=True)
        # connected to the first spine item, under the whole cut (its offset is in that item's own local time)
        music = (
            f'<asset-clip ref="{rid}" name="music" lane="-1" offset="{_t(first_start, fps)}" start="0s" '
            f'duration="{_t(min(total, media or total), fps)}"/>'
        )
        if media is not None and media < total:
            notes.append(f"music: {media / fps:.2f}s, shorter than the {total / fps:.2f}s cut")
    if reel.audio.voiceover:
        notes.append("voiceover: not carried over (render the reel for the spoken track)")
    if music:  # a connected clip goes after the clip's own adjustments
        spine[0] = (spine[0][0], spine[0][1] + music)

    project = _q(Path(str(reel.base_dir or ".")).name or "reel")
    xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            "<!DOCTYPE fcpxml>",
            '<fcpxml version="1.10">',
            "  <resources>",
            *("    " + r for r in resources),
            "  </resources>",
            "  <library>",
            '    <event name="funkbox">',
            f'      <project name="{project}">',
            f'        <sequence format="r1" duration="{_t(total, fps)}" tcStart="0s" tcFormat="NDF" '
            'audioLayout="stereo" audioRate="48k">',
            "          <spine>",
            *("            " + _close(s) for s in spine),
            "          </spine>",
            "        </sequence>",
            "      </project>",
            "    </event>",
            "  </library>",
            "</fcpxml>",
            "",
        ]
    )
    srt = "\n".join(
        f"{i}\n{srt_time(a / fps)} --> {srt_time(b / fps)}\n{text}\n" for i, (a, b, text) in enumerate(cues, 1)
    )
    return TimelineExport(xml, srt, notes, total / fps, clips)


def write_timeline(src, out: str | Path, base_dir=None, fmt: str | None = None) -> tuple[Path, Path, TimelineExport]:
    """Write ``out`` (.fcpxml) and the captions next to it (same name, .srt). Returns both paths and the export."""
    ex = export_timeline(src, base_dir, fmt=fmt)
    out = Path(out)
    if out.suffix.lower() != ".fcpxml":
        out = out.with_suffix(".fcpxml")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ex.fcpxml, encoding="utf-8")
    srt = out.with_suffix(".srt")
    srt.write_text(ex.srt, encoding="utf-8")
    return out, srt, ex
