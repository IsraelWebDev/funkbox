"""MCP tools and CLI of the ``video`` area: look inside a video, find its cuts, trim it, burn in subtitles."""

from __future__ import annotations

from typing import Literal

from funkbox.config import cli_path
from funkbox.mcp_util import png as _png, safe
from funkbox.tool_options import CaptionStyle, SubtitleAnchor


@safe
def video_info(path: str) -> str:
    """Duration, size, frame rate, codec and whether a video file has audio."""
    from funkbox.video import clip

    return clip.info(path).text()


@safe
def video_scenes(path: str, threshold: float = 0.3, min_shot: float = 0.25, name: str = "") -> list:
    """Find the cuts in a video (trailers, gameplay, screen recordings) and show one frame per shot with its times.
    ``threshold`` 0.05..0.95: lower finds more cuts. Writes <out>/video/<name>.scenes.json, which lists every shot
    as a ready reel source {"video": ..., "trim": [start, end]}, and <name>.scenes.jpg. Pick shots from the sheet,
    then use their trims in a reel."""
    from funkbox.video import clip

    res = clip.scenes(path, threshold, min_shot)
    files = clip.write_scenes(res, None, name)
    out = [res.text() + "\n" + "\n".join(f"{k}: {v}" for k, v in files.items())]
    if res.sheet is not None:
        out.append(_png(res.sheet, 1600))
    return out


@safe
def video_trim(
    path: str,
    start: float | str,
    end: float | str | None = None,
    duration: float | str | None = None,
    name: str = "",
    accurate: bool = True,
) -> str:
    """Cut a piece of a video into a new file in <out>/video/ (the original is untouched, nothing is overwritten).
    Times are seconds or [hh:]mm:ss. ``accurate`` (default) re-encodes for exact frames; false copies the
    streams instantly from the nearest earlier keyframe."""
    from funkbox.video import clip

    p = clip.trim(path, start, end, None, name, accurate, duration)
    return clip.info(p).text() + f"\nfile: {p}"


@safe
def video_smooth(
    path: str,
    speed: float = 1.0,
    fps: float | None = None,
    name: str = "",
    engine: Literal["auto", "rife", "ffmpeg"] = "auto",
) -> str:
    """Draw in-between frames into a new file in <out>/video/: slow motion that does not stutter (``speed`` 0.1 to 1;
    0.5 is half speed, twice as long, sound slowed at the same pitch) or a higher frame rate (``fps``; default the
    source's when slowed, else 60). At most 120 s of source; about one new 720p frame a second on a laptop.
    ``engine`` auto draws with RIFE when it is installed, else with ffmpeg, whose fast motion ghosts: look at the result. For one reel shot use the source's ``"smooth": true`` instead."""
    from funkbox.video import clip, smooth

    p = smooth.smooth(path, speed, fps, None, name, engine)
    return f"{clip.info(p).text()}, drawn by {smooth.engine_for(engine)}\nfile: {p}"


@safe
def video_subtitles(
    path: str,
    cues: list | None = None,
    srt: str = "",
    style: CaptionStyle = "lower-third",
    anchor: SubtitleAnchor = "auto",
    name: str = "",
    brand: dict | None = None,
    words: str = "",
) -> list:
    """Burn subtitles into a copy of a video. ``cues`` = [{"start": 1.2, "end": 3.0, "text": "..."}] or ``srt`` =
    a .srt/.vtt file. Drawn by funkbox's caption engine in a caption style (lower-third, red-box, bold-pop) with the
    brand's fonts and colours (brand = {primary, secondary, text, font_caption, font_display}); Hebrew reads right
    to left; text is never rewritten and a .text_audit.json proves each cue was drawn exactly.
    ``words`` = a <name>.words.json from video_transcribe: each word then appears when it is said, with the word
    highlight following it. The cue text is still drawn exactly; the transcript only sets the times."""
    from funkbox.video import clip

    res = clip.subtitles(path, cues, srt or None, style, anchor, None, name, brand, words=words or None)
    inf = clip.info(res.path)
    frame = clip.frame_at(res.path, min(inf.duration - 0.05, _first_cue_mid(cues, srt)), 720)
    return [f"{res.cues} cues drawn exactly\nfile: {res.path}\naudit: {res.audit}", _png(frame, 720)]


def _first_cue_mid(cues, srt) -> float:
    from funkbox.video import clip

    c = clip._cues(cues, srt or None)[0]
    return (c.start + c.end) / 2


@safe
def video_contact_sheet(path: str, every_s: float = 2.0, cols: int = 6, name: str = "") -> list:
    """A grid of frames every ``every_s`` seconds of a video, each labelled with its time, to find moments the cuts
    miss (single takes, home video). Writes <out>/video/<name>-contact.jpg and shows it."""
    from funkbox.video import clip

    res = clip.contact_sheet(path, every_s, cols, 240, name)
    return [f"{res.text()}\nfile: {res.path}", _png(res.image, 1600)]


@safe
def video_edit(
    cuts: list,
    transition: str = "flash",
    grade: str = "funky",
    aspect: str = "9:16",
    frame: str = "pad",
    target_mb: float | None = None,
    name: str = "",
    preview: bool = False,
    stabilize: str = "auto",
) -> list:
    """Render a cut list [{"path": ..., "start": ..., "end": ...}, ...] into one video in <out>/video/, for example a
    highlight reel. ``aspect``: 9:16 or 16:9, at 30 fps. ``frame``: pad (the whole picture, bars where it does not
    fill), crop (fills the frame, the edges go) or blurred-bg (bars filled with a blurred copy). ``grade``: funky (more
    colour, a vignette), warm, or none. ``transition``: flash (a white flash between cuts, audio crossfaded) or cut.
    ``stabilize``: auto (default) checks each source for camera shake and steadies only the shaky ones; off keeps the
    picture as shot. ``target_mb`` aims the bitrate at a file size. ``preview`` renders half size in seconds, to check
    the cuts before the final render (the same call without preview). Take the trims from video_scenes or
    video_contact_sheet. Never overwrites."""
    from funkbox.video import clip

    res = clip.edit(
        cuts,
        transition=transition,
        grade=grade,
        aspect=aspect,
        frame=frame,
        target_mb=target_mb,
        name=name,
        preview=preview,
        stabilize=stabilize,
    )
    frame = clip.frame_at(res.path, res.duration / 2, 720)
    return [f"{res.text()}\nfile: {res.path}", _png(frame, 720)]


@safe
def video_highlights(paths: list, target_s: list | None = None, seg_s: float = 3.0, name: str = "") -> list:
    """Propose the best moments of one or more videos (home video, gameplay, trailers): windows of ``seg_s`` seconds
    ranked by motion, each new one scored by how different it looks from the moments already chosen, so repeats are
    dropped. Fills up to the top of ``target_s`` (default [30, 60] seconds). Writes <out>/video/<name>.jpg, a labelled
    sheet to approve, and <name>.json, the cut list. Nothing is cut yet: after approval pass the cuts to video_edit."""
    import json

    from funkbox.video import clip

    res = clip.highlights(paths, tuple(target_s or [30, 60]), seg_s, None, name)
    cuts = json.dumps(res.cuts)
    text = f"{res.text()}\nsheet: {res.path}\ncut list: {res.json_path}\ncuts: {cuts}"
    return [text, _png(res.sheet, 1600)]


@safe
def video_import(folder: str) -> str:
    """Copy the video files of a folder (not its sub-folders) into the inputs folder, where the video tools and reels
    read them. Never overwrites: a file already there is kept and listed. The folder must be inside an allowed
    folder (out, inputs, projects or the funkbox folder); copy anything else in first."""
    from funkbox.video import clip

    return clip.import_clips(folder).text()


@safe
def video_transcribe(
    path: str, language: str = "", model: str = "", name: str = "", prompt: str = "", script: str = ""
) -> list:
    """Speech to text for a video or an audio file, on this machine (no cloud). Writes every word with its start and end in seconds to
    <out>/video/<name>.words.json (the data captions and cut finders read) and the phrases to <name>.srt. ``language``:
    a code such as en or he; blank to detect. ``model``: tiny, base, small, medium or large-v3. Blank picks by language:
    large-v3 for he (small misses about half the Hebrew words), small for everything else. A bigger model is more
    accurate and slower. The first use of a model downloads it. ``prompt``: "fillers" keeps um and uh (and the Hebrew
    filler sounds) in the transcript so video_cutplan can propose them; Whisper leaves most of them out otherwise. It
    can add a filler that was not said, so check the proposals. Any other text is passed to the model as a first
    prompt (names, spellings). ``script``: a text file with what was read aloud; each place the speech and the script
    disagree (a word heard differently, a script word not heard, an extra word) is listed with its time and written to
    <name>.script-check.json, so a misread line can be re-recorded or a misheard name passed as ``prompt``.
    Never overwrites."""
    from funkbox.video import transcribe as tr

    res = tr.transcribe(
        cli_path(path),
        language=language or None,
        model=model or None,
        name=name,
        prompt=prompt or None,
        script=cli_path(script) if script else None,
    )
    return [
        f"{res.text()}\nwords: {res.path}\nsrt: {res.srt}"
        + (f"\nscript check: {res.script_check}" if res.script_check else "")
    ]


@safe
def video_cutplan(
    path: str, words: str = "", keep_s: float = 0.25, min_pause_s: float = 0.6, fillers: str = "default", name: str = ""
) -> list:
    """Propose cuts for a talking-head video, for a person to approve. Long pauses are found in the sound (a breath,
    ``keep_s`` seconds, is kept on each side); repeated takes are found in the words of a <name>.words.json from
    video_transcribe (the earlier take is proposed for removal, the later one kept), and so are filler words in those
    words: ``fillers`` is "default" (English um, uh, er, ah, hmm and Hebrew אה, אמ, הממ, and their spellings), a comma-separated list of your own, or
    "none" to keep them. Nothing is rendered: this writes
    <out>/video/<name>.cutplan.json with the proposed cuts. After approval, render those cuts with video_edit."""
    from funkbox.video import cutfind

    res = cutfind.cutplan(
        cli_path(path),
        words=cli_path(words) if words else None,
        keep_s=keep_s,
        min_pause_s=min_pause_s,
        fillers=cutfind.parse_fillers(fillers),
        name=name,
    )
    return [res.text()]


@safe
def video_report(path: str, cutplan: str = "", name: str = "") -> list:
    """Acceptance report for a rendered video, written next to it as <name>.report.json and never changing the video.
    Checks loudness against -14 LUFS (within 1 LU), the peak (clipping above -1 dBFS), and the pauses left (quiet of
    0.6 s or more). ``cutplan``: a <name>.cutplan.json from video_cutplan, to check the length against the plan and
    count the cuts removed by reason. A check that cannot be made is reported as not measured, never as a pass."""
    from funkbox.video import report

    res = report.acceptance(cli_path(path), cutplan=cli_path(cutplan) if cutplan else None, name=name)
    return [res.text()]


TOOLS = [
    video_info,
    video_scenes,
    video_trim,
    video_smooth,
    video_subtitles,
    video_contact_sheet,
    video_edit,
    video_highlights,
    video_import,
    video_transcribe,
    video_cutplan,
    video_report,
]


def register(server) -> None:
    for fn in TOOLS:
        server.tool(name=fn.__name__)(fn)
