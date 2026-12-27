"""``funkbox music``: render a score, list its notes or a SoundFont's instruments, write variants of a score."""

from __future__ import annotations

import sys
from pathlib import Path


def cmd_render(a) -> int:
    from funkbox.music.score import out_path, render

    m = render(
        str(Path(a.score).resolve()) if Path(a.score).exists() else a.score,
        Path(a.output) if a.output else out_path(a.name or Path(a.score).name.split(".")[0]),
    )
    print(m.text())
    print(f"wav: {m.path}")
    return 0


def cmd_instruments(a) -> int:
    from funkbox.music.score import resolve_soundfont
    from funkbox.music.sf2 import load

    path, label, warns = resolve_soundfont(a.soundfont)
    for w in warns:
        print(f"warning: {w}")
    for bank, prog, nm in load(str(path)).presets():
        if bank in (0, 128) or a.all:
            print(f"{'drums ' if bank == 128 else ''}{bank:>3}:{prog:<3} {nm}")
    return 0


def cmd_notes(a) -> int:
    import json

    from funkbox.music.score import note_list, notes_glsl

    try:
        score = json.loads(Path(a.score).read_text(encoding="utf-8-sig"))
        notes = note_list(score, a.track, a.bar, a.bars)
        print(notes_glsl(notes) if a.glsl else json.dumps(notes, indent=1))
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_vary(a) -> int:
    import json

    from funkbox.music.vary import BriefError, write_set

    score = Path(a.score)
    suffix = ".music.json"
    name = score.name[: -len(suffix)] if score.name.endswith(suffix) else score.name
    try:
        base = json.loads(score.read_text(encoding="utf-8-sig"))
        brief = json.loads(Path(a.brief).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    out = Path(a.out) if a.out else score.parent / f"{name}-variants"
    try:
        m = write_set(brief, a.seed, a.count, out, base=base, name=name, force=a.force)
    except BriefError as e:
        for p in e.problems:
            print(f"error: {p}")
        return 1
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    for v in m["variants"]:
        print(f"{v['file']}: {v['key']} {v['scale']}, {v['bpm']:g} BPM, programs {v['programs']}, {v['drum_pattern']}")
    print(f"manifest: {out / 'manifest.json'}")
    return 0


def add_cli(sub) -> None:
    ap = sub.add_parser("music", help="music from a short score with real General MIDI instruments")
    ms = ap.add_subparsers(dest="verb", required=True, metavar="{render,notes,instruments,vary}")
    p = ms.add_parser("render", help="render a .music.json score to a WAV")
    p.add_argument("score")
    p.add_argument("-o", "--output")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_render)
    p = ms.add_parser("notes", help="list the notes a score plays, timed in beats, as JSON or a GLSL array")
    p.add_argument("score")
    p.add_argument("--track", help="only this track, by name")
    p.add_argument("--bar", type=int, help="only notes that start in this bar (from 1); starts count from it")
    p.add_argument("--bars", type=int, help="how many bars (default: 1 with --bar, else all)")
    p.add_argument("--glsl", action="store_true", help="a constant array to paste into a loop shader")
    p.set_defaults(fn=cmd_notes)
    p = ms.add_parser("instruments", help="list the SoundFont's instruments (GM programs)")
    p.add_argument("--soundfont")
    p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_instruments)
    p = ms.add_parser("vary", help="write one score per variant from a base score and a brief, with a manifest")
    p.add_argument("score", help="base .music.json; its bars and meter are kept")
    p.add_argument("--brief", required=True, help="brief JSON (bpm_range, keys, scales, programs, ...)")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--count", type=int, default=6)
    p.add_argument("--out", help="folder for the variants (default: SCORE-variants next to the score)")
    p.add_argument("--force", action="store_true", help="replace an existing set of this name in the folder")
    p.set_defaults(fn=cmd_vary)
