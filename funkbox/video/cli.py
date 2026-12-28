"""``funkbox video``: look inside a video, find its cuts, trim it, burn in subtitles, transcribe, cut and join."""

from __future__ import annotations

from pathlib import Path

from funkbox.config import cli_path


def cmd_info(a) -> int:
    from funkbox.video import clip

    print(clip.info(cli_path(a.video)).text())
    return 0


def cmd_scenes(a) -> int:
    from funkbox.video import clip

    res = clip.scenes(cli_path(a.video), a.threshold, a.min_shot)
    print(res.text(limit=200))
    for k, v in clip.write_scenes(res, a.out, a.name or "").items():
        print(f"{k}: {v}")
    return 0


def cmd_trim(a) -> int:
    from funkbox.video import clip

    p = clip.trim(cli_path(a.video), a.start, a.end, a.out, a.name or "", not a.fast, a.duration)
    print(clip.info(p).text())
    print(f"file: {p}")
    return 0


def cmd_smooth(a) -> int:
    from funkbox.video import clip, smooth

    p = smooth.smooth(cli_path(a.video), a.speed, a.fps, a.out, a.name or "", a.engine)
    print(f"{clip.info(p).text()}, drawn by {smooth.engine_for(a.engine)}")
    print(f"file: {p}")
    return 0


def cmd_subtitles(a) -> int:
    import json
    from funkbox.video import clip

    cues = json.loads(Path(a.cues).read_text(encoding="utf-8-sig")) if a.cues else None
    res = clip.subtitles(
        cli_path(a.video),
        cues,
        cli_path(a.srt) if a.srt else None,
        a.style,
        a.anchor,
        a.out,
        a.name or "",
        words=cli_path(a.words) if a.words else None,
    )
    print(f"{res.cues} cues drawn exactly\nfile: {res.path}\naudit: {res.audit}")
    return 0


def cmd_sheet(a) -> int:
    from funkbox.video import clip

    res = clip.contact_sheet(cli_path(a.video), a.every, a.cols, 240, a.name or "", a.out)
    print(f"{res.text()}\nfile: {res.path}")
    return 0


def cmd_transcribe(a) -> int:
    from funkbox.video import transcribe as tr

    res = tr.transcribe(
        cli_path(a.path),
        language=a.language,
        model=a.model,
        out_dir=a.out,
        name=a.name or "",
        prompt=a.prompt,
        script=cli_path(a.script) if a.script else None,
    )
    print(f"{res.text()}\nwords: {res.path}\nsrt: {res.srt}")
    if res.script_check:
        print(f"script check: {res.script_check}")
    return 0


def cmd_cutplan(a) -> int:
    from funkbox.video import cutfind

    res = cutfind.cutplan(
        cli_path(a.video),
        words=cli_path(a.words) if a.words else None,
        keep_s=a.keep,
        min_pause_s=a.min_pause,
        fillers=cutfind.parse_fillers(a.fillers),
        out_dir=a.out,
        name=a.name or "",
    )
    print(res.text())
    return 0


def cmd_report(a) -> int:
    from funkbox.video import report

    res = report.acceptance(cli_path(a.video), cutplan=cli_path(a.cutplan) if a.cutplan else None, name=a.name or "")
    print(res.text())
    return 0 if res.verdict == "pass" else 1


def cmd_edit(a) -> int:
    import json
    from funkbox.video import clip

    cuts = json.loads(Path(a.cuts).read_text(encoding="utf-8-sig"))
    for c in cuts:
        if isinstance(c, dict) and "path" in c:
            c["path"] = cli_path(str(c["path"]))
    res = clip.edit(
        cuts,
        transition=a.transition,
        grade=a.grade,
        aspect=a.aspect,
        frame=a.frame,
        target_mb=a.target_mb,
        out_dir=a.out,
        name=a.name or "",
        preview=a.preview,
        stabilize=a.stabilize,
    )
    print(f"{res.text()}\nfile: {res.path}")
    return 0


def cmd_highlights(a) -> int:
    from funkbox.video import clip

    res = clip.highlights([cli_path(v) for v in a.videos], tuple(a.target), a.seg, a.out, a.name or "")
    print(f"{res.text()}\nsheet: {res.path}\ncut list: {res.json_path}")
    return 0


def cmd_import(a) -> int:
    from funkbox.video import clip

    print(clip.import_clips(cli_path(a.folder)).text())
    return 0


def add_cli(sub) -> None:
    ap = sub.add_parser("video", help="video files: info, scene cuts, trim, burned-in subtitles")
    vs = ap.add_subparsers(
        dest="verb", required=True, metavar="{info,scenes,trim,subtitles,sheet,edit,highlights,import,transcribe}"
    )
    p = vs.add_parser("info", help="duration, size, fps, codec, audio")
    p.add_argument("video")
    p.set_defaults(fn=cmd_info)
    p = vs.add_parser("scenes", help="find the cuts; a sheet and reel-ready trims")
    p.add_argument("video")
    p.add_argument("--threshold", type=float, default=0.3)
    p.add_argument("--min-shot", type=float, default=0.25)
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_scenes)
    p = vs.add_parser("trim", help="cut a piece into a new file")
    p.add_argument("video")
    p.add_argument("start")
    p.add_argument("end", nargs="?")
    p.add_argument("--duration")
    p.add_argument("--fast", action="store_true", help="stream copy (keyframe start)")
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_trim)
    p = vs.add_parser(
        "smooth", help="draw in-between frames: slow motion that does not stutter, or a higher frame rate"
    )
    p.add_argument("video")
    p.add_argument("--speed", type=float, default=1.0, help="0.1 to 1; 0.5 is half speed (default 1)")
    p.add_argument("--fps", type=float, help="frame rate of the result (default: the source's when slowed, else 60)")
    p.add_argument(
        "--engine", default="auto", choices=("auto", "rife", "ffmpeg"), help="auto: RIFE when installed, else ffmpeg"
    )
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_smooth)
    p = vs.add_parser("subtitles", help="burn in subtitles from an .srt/.vtt or a cues JSON")
    p.add_argument("video")
    p.add_argument("--srt")
    p.add_argument("--cues", help="JSON file: [{start, end, text}]")
    p.add_argument("--style", default="lower-third")
    p.add_argument("--anchor", default="auto", help="auto (faces are kept clear), top, center or bottom")
    p.add_argument("--words", help="a <name>.words.json from `video transcribe`: each word appears when it is said")
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_subtitles)
    p = vs.add_parser("sheet", help="a grid of frames every N seconds, labelled with their times")
    p.add_argument("video")
    p.add_argument("--every", type=float, default=2.0, help="seconds between frames")
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_sheet)
    p = vs.add_parser("edit", help="render a cut list into one video: 9:16 or 16:9, graded, flash or cut joins")
    p.add_argument("cuts", help='JSON file: [{"path", "start", "end"}, ...]')
    p.add_argument("--transition", default="flash", choices=["flash", "cut"])
    p.add_argument("--grade", default="funky", choices=["funky", "warm", "none"])
    p.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"])
    p.add_argument("--frame", default="pad", choices=["pad", "crop", "blurred-bg"])
    p.add_argument("--target-mb", type=float, default=None, help="aim the bitrate at this file size")
    p.add_argument("--preview", action="store_true", help="half size, a few seconds: check the cuts first")
    p.add_argument("--stabilize", default="auto", choices=["auto", "off"], help="auto: steady only the shaky sources")
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_edit)
    p = vs.add_parser("transcribe", help="speech to text: every word with its timing, to words.json and an SRT")
    p.add_argument("path")
    p.add_argument("--language", default=None, help="a code such as en or he; omit to detect")
    p.add_argument(
        "--model",
        default=None,
        choices=["tiny", "base", "small", "medium", "large-v3"],
        help="omit to pick by language: large-v3 for he, small otherwise",
    )
    p.add_argument(
        "--prompt",
        default=None,
        help='"fillers" keeps um and uh in the transcript (for cutplan --fillers); other text is a first prompt',
    )
    p.add_argument(
        "--script",
        default=None,
        help="a text file with what was read aloud: lists where the speech and the script differ, with times",
    )
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_transcribe)
    p = vs.add_parser(
        "cutplan",
        help="propose cuts to approve: long pauses from the sound, repeated takes and fillers from words.json",
    )
    p.add_argument("video")
    p.add_argument("--words", help="a <name>.words.json from `video transcribe`, for repeated takes")
    p.add_argument("--keep", type=float, default=0.25, help="seconds of breath kept on each side of a removed pause")
    p.add_argument("--min-pause", type=float, default=0.6, help="pauses shorter than this stay")
    p.add_argument(
        "--fillers",
        default="default",
        help='filler words to propose from --words: "default" (English um, uh, er, ah, hmm and Hebrew אה, אמ, הממ ...), "none", or a list "um,like"',
    )
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_cutplan)
    p = vs.add_parser("report", help="acceptance report next to a rendered video: loudness, peak, pauses, plan")
    p.add_argument("video")
    p.add_argument("--cutplan", help="a <name>.cutplan.json, to check the length and count the cuts removed")
    p.add_argument("--name", help="report name (default: the video's name)")
    p.set_defaults(fn=cmd_report)
    p = vs.add_parser("highlights", help="propose the best moments of videos, ranked by motion, repeats dropped")
    p.add_argument("videos", nargs="+")
    p.add_argument("--target", type=float, nargs=2, default=[30, 60], metavar=("LOW", "HIGH"), help="seconds")
    p.add_argument("--seg", type=float, default=3.0, help="seconds per moment")
    p.add_argument("--out")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_highlights)
    p = vs.add_parser("import", help="copy a folder's video files into the inputs folder, never overwriting")
    p.add_argument("folder")
    p.set_defaults(fn=cmd_import)
