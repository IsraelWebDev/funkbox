"""Export a reel's cut as an FCPXML 1.10 timeline plus an .srt of its captions, to finish it in another editor.

    funkbox reel export-timeline my.reel.json -o out/my.fcpxml

The export is the reel's resolved timeline (the same spans a render uses: beat-snapped, whole frames): each shot's
source file in order, with its trim and length, the music bed under the whole cut, and the approved caption of each
shot as an SRT cue timed to that shot. Final Cut Pro and DaVinci Resolve import FCPXML 1.10.

It carries flat cuts only. What funkbox draws at render time (framing and push-ins, parallax and Ken Burns motion,
transitions, speed ramps, caption styles, product overlays, callouts, annotations, grids, shader text masks, the end
card and the voiceover) is not in the file; ``notes`` lists what was left out, shot by shot.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path

from funkbox.config import resolve_path

from .render import _srt_time, prepare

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


def _media_frames(path: Path, fps: int) -> int:
    from funkbox.video.clip import duration_of

    return max(1, round(duration_of(path) * fps))


def _q(s: str) -> str:
    return html.escape(str(s), quote=True)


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

    spine: list[str] = []
    first_start = 0  # local start (frames) of the first spine item: the music's offset is in that item's time
    cues: list[tuple[int, int, str]] = []
    clips = 0
    shots = {s.id: s for s in reel.shots}
    for sp in plan.spans:
        off, n = sp.start_frame, sp.frames
        if sp.kind == "end":
            spine.append(f'<gap name="end card" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"/>')
            notes.append("end_card: left as a gap of its length (the end card is drawn at render time)")
            continue
        sh = shots[sp.id]
        src_ = sh.source
        name = _q(sh.id)
        if src_.kind in ("image", "video"):
            path = resolve_path(src_.value, reel.base_dir)
            still = src_.kind == "image" or path.suffix.lower() in IMAGE_EXTS
            if still:
                rid, _ = asset(path, True)
                spine.append(
                    f'<video ref="{rid}" name="{name}" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"/>'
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
                        f'<asset-clip ref="{rid}" name="{name}" offset="{_t(at, fps)}" start="{_t(a, fps)}" '
                        f'duration="{_t(take, fps)}"/>'
                    )
                    clips += 1
                    placed, at = placed + take, at + take
                    if not src_.loop:
                        break
                if placed < n:
                    spine.append(
                        f'<gap name="{name} hold" offset="{_t(at, fps)}" start="0s" duration="{_t(n - placed, fps)}"/>'
                    )
                    notes.append(
                        f"{sh.id}: the clip runs out {(n - placed) / fps:.2f}s early; the render holds its last frame, the export leaves a gap"
                    )
                if tuple(src_.speed) != (1.0, 1.0):
                    notes.append(f"{sh.id}: speed ramp {list(src_.speed)} not carried over (played at 1x)")
        else:
            spine.append(f'<gap name="{name}" offset="{_t(off, fps)}" start="0s" duration="{_t(n, fps)}"/>')
            notes.append(f"{sh.id}: a {src_.kind} source is drawn at render time; left as a gap")
        if sh.motion.type != "none":
            notes.append(f"{sh.id}: {sh.motion.type} motion not carried over")
        if sp.index > 0 and sh.transition_in not in ("cut", "none"):
            notes.append(f"{sh.id}: transition {sh.transition_in!r} not carried over (a straight cut)")
        if sh.product or sh.callouts or sh.annotations:
            notes.append(f"{sh.id}: overlays (product, callouts or annotations) not carried over")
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
    if music:
        first = spine[0]
        spine[0] = first[:-2] + ">" + music + "</" + first[1 : first.index(" ")] + ">"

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
            *("            " + s for s in spine),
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
        f"{i}\n{_srt_time(a / fps)} --> {_srt_time(b / fps)}\n{text}\n" for i, (a, b, text) in enumerate(cues, 1)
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
