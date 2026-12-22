#!/usr/bin/env python3
"""Mechanical checks on a promo day, run by the maker before review and again by the reviewer.

    python promo/lint.py $STATE/days/<date>          # exit 1 and one line per problem, or "lint: OK"
    python promo/lint.py feedback $STATE/days/<date> # add the day's feedback.json to $STATE/feedback.jsonl (once)

1. Captions vs. card text: on a shot whose source is a code card (assets.json `text_rect`), the caption box must
   not cover or touch the card's text at any point of the shot, after framing (push-ins move the text). This is
   what let a few letters of code peek out beside a caption.
2. Variety (brief.json): `format` and `selling_point` come from the lists below; the format differs from the
   previous FORMAT_GAP days, the selling point from the previous SELLING_GAP days, and the hook shares less than
   HOOK_OVERLAP of its words with any of the last 14 hooks. Earlier days are the other folders next to this one.
3. Product feedback: feedback.json exists and has the fields the owner reads (see PLAYBOOK.md).
4. Claims: every claim in brief.json cites a fact id that exists in FACTS.md, or an M-key in measured.json.
5. Owner approval: an owner_approval.json, if the day has one, is well formed (see enqueue.py and REVIEW.md
   check 7). Lint does not judge what it approves; the reviewer does, and only for the content it names.
6. Quoted times: a render time in caption.json, copy.json or a brief claim is within RENDER_TOLERANCE of today's
   M-render (or an "under N" that M-render meets), so a number left over from an earlier render is caught here.
7. Voiceover: when reel.json turns it on, the text audit used a real local voice (Kokoro, one of the approved voices,
   or Piper; never the test stub), every spoken line is exact, and heard.json (promo/hear.py) is for this exact
   final.mp4 and heard every line back as written.
8. The picture and the song (visual_problems; a promo the owner queued is exempt, its video is theirs): several
   different sources and techniques, no source hogging the screen, at least one look written today, stock material
   and endings that rest between uses, a song genre not heard in the last days, cuts that hit the drop, and the
   repo's name on screen at the end.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

FORMATS = {
    "trend-reaction": "react to something new in AI video, or ride a content style people are making with AI, with funkbox's honest connection to it (the video shows funkbox making it)",
    "feature-spotlight": "one feature, shown working on screen",
    "how-to": "a job done in 3 real steps (real commands or shot-list lines)",
    "behind-the-scenes": "how this very video was made: the measured numbers from measured.json",
    "whats-new": "something that changed in funkbox since the last promo (measured.json commits)",
    "use-case": "a concrete job someone has: an app launch clip, an event poster, a product loop",
    "myth-vs-fact": "a common belief about AI or local video, answered with a fact",
    "tip": "one small trick in a shot list or a loop recipe",
}
SELLING_POINTS = {
    "S1": "free and open source, no accounts or credits (F1, F2)",
    "S2": "runs without an NVIDIA GPU: a laptop, or a CPU only (F3, M-machine)",
    "S3": "Claude drives it over MCP (F4, F5)",
    "S4": "captions exactly as approved: the copy lock and the text audit (F12, F13)",
    "S5": "one edit, many formats: 9:16, 16:9, 1:1, 4:5 (F9)",
    "S6": "screen recordings with push-ins and speed ramps that never alter what was recorded (F10, F14)",
    "S7": "cuts on the beat, music ducked under a local voiceover (F11)",
    "S8": "seamless shader loops, checked by machine (F6)",
    "S9": "posters with exact text, layered for GIMP (F7)",
    "S10": "pictures from a description on an ordinary laptop (F8)",
    "S11": "what's new this week (M-commits)",
}
FORMAT_GAP, SELLING_GAP, HOOK_OVERLAP = 2, 4, 0.6
FEEDBACK_FIELDS = ("observation", "suggestion", "evidence")
RENDER_TOLERANCE = 0.15  # render times drift between renders of the same video; a quote within 15% is honest
FACT_RE = re.compile(r"^- (F\d+|L\d+)\.", re.M)


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if len(w) > 2}


# --------------------------------------------------------------------------- 1. captions vs card text
def caption_problems(day: Path) -> list[str]:
    from funkbox.reel import audio, captions, framing, timeline, validate

    cards = {a["path"]: a["text_rect"] for a in _json(day / "assets.json").get("assets", []) if a.get("text_rect")}
    if not cards or not (day / "reel.json").is_file():
        return []
    try:
        reel = validate.load_reel(day / "reel.json")
    except Exception as e:  # noqa: BLE001 - reel validate reports it properly
        return [f"reel.json does not load ({e}); run funkbox reel validate"]
    copy = _json(day / "copy.json").get("lines", {})
    W, H = reel.settings.width, reel.settings.height
    fonts = captions.fonts_for(reel.brand, reel.base_dir)
    try:  # shot lengths only matter for keys given in seconds
        spans = {
            s.index: s.end - s.start
            for s in timeline.build_timeline(reel, beats=audio.beat_grid_for(reel))
            if s.kind == "shot"
        }
    except Exception:  # noqa: BLE001
        spans = {}
    out = []
    for i, sh in enumerate(reel.shots):
        src = str(sh.source.value).replace("\\", "/") if sh.source.kind == "image" else ""
        rect = next((r for p, r in cards.items() if src.endswith(p)), None)
        if rect is None or sh.caption is None or sh.caption.copy_id not in copy:
            continue
        if sh.caption.anchor == "auto":
            out.append(
                f"shots[{i}] ({sh.id}): code card shots need an explicit caption anchor "
                f'(top/center/bottom); "auto" cannot be checked against the card\'s text_rect'
            )
            continue
        lay = captions.layout_block(
            sh.caption.copy_id,
            copy[sh.caption.copy_id]["text"],
            captions.load_style(sh.caption.style),
            fonts,
            reel.brand,
            W,
            H,
            anchor=sh.caption.anchor,
            safe_area=reel.settings.safe_area,
        )
        m = 0.015 * H  # keep a little air around the box too
        cap = (lay.x0 - m, lay.y0 - m, lay.x0 + lay.box_w + m, lay.y0 + lay.box_h + m)
        secs = spans.get(i, 3.0)
        for u in (0.0, 0.25, 0.5, 0.75, 1.0):
            win = framing.window_for(sh.motion, sh.source, u, secs, 1080, 1920, W, H)
            sx = W / (win.x1 - win.x0)
            sy = H / (win.y1 - win.y0)
            tx0, ty0 = (rect[0] * 1080 - win.x0) * sx, (rect[1] * 1920 - win.y0) * sy
            tx1, ty1 = (rect[2] * 1080 - win.x0) * sx, (rect[3] * 1920 - win.y0) * sy
            if tx0 < cap[2] and cap[0] < tx1 and ty0 < cap[3] and cap[1] < ty1:
                out.append(
                    f"shots[{i}] ({sh.id}): the caption {sh.caption.copy_id!r} sits on the card's text "
                    f"{u:.0%} into the shot; anchor it elsewhere, or frame the card so its text stays clear"
                )
                break
    return out


# --------------------------------------------------------------------------- 2. variety
def earlier_briefs(day: Path, n: int = 14) -> list[dict]:
    days = sorted(p for p in day.parent.iterdir() if p.is_dir() and p.name < day.name and (p / "brief.json").is_file())
    return [_json(p / "brief.json") | {"_day": p.name} for p in days[-n:]][::-1]  # newest first


def variety_problems(day: Path) -> list[str]:
    b = _json(day / "brief.json")
    if not b:
        return ["brief.json is missing or not valid JSON"]
    out, prev = [], earlier_briefs(day)
    fmt, sp = b.get("format"), b.get("selling_point")
    if fmt not in FORMATS:
        out.append(f"brief.format must be one of {sorted(FORMATS)} (got {fmt!r})")
    if sp not in SELLING_POINTS:
        out.append(
            f"brief.selling_point must be one of {sorted(SELLING_POINTS, key=lambda k: int(k[1:]))} (got {sp!r})"
        )
    for p in prev[:FORMAT_GAP]:
        if fmt and p.get("format") == fmt:
            out.append(f"format {fmt!r} was used on {p['_day']}; pick another (no repeat within {FORMAT_GAP} days)")
    for p in prev[:SELLING_GAP]:
        if sp and p.get("selling_point") == sp:
            out.append(
                f"selling point {sp} was the focus on {p['_day']}; pick another (no repeat within {SELLING_GAP} days)"
            )
    hook = _words(b.get("hook", ""))
    for p in prev:
        other = _words(p.get("hook", ""))
        if hook and other and len(hook & other) / len(hook | other) >= HOOK_OVERLAP:
            out.append(f"hook is too close to {p['_day']}'s ({p.get('hook')!r})")
    if not str(b.get("novelty", "")).strip():
        out.append("brief.novelty is empty: say what a viewer of the last posts has NOT seen yet")
    return out


# --------------------------------------------------------------------------- 3. feedback, 4. claims
def feedback_problems(day: Path) -> list[str]:
    f = _json(day / "feedback.json")
    if not f:
        return ["feedback.json is missing: write the product feedback this run found (see PLAYBOOK.md)"]
    return [f"feedback.json needs a non-empty {k!r}" for k in FEEDBACK_FIELDS if not str(f.get(k, "")).strip()]


def claim_problems(day: Path, facts_md: Path = HERE / "FACTS.md") -> list[str]:
    known = set(FACT_RE.findall(facts_md.read_text(encoding="utf-8")))
    measured = set(_json(day / "measured.json").get("facts", {}))
    out = []
    for c in _json(day / "brief.json").get("claims", []):
        ids = re.findall(r"\b(?:F\d+|L\d+)\b|\bM-[\w-]+", str(c.get("fact", "")))
        bad = [x for x in ids if x not in known and x not in measured]
        if not ids or bad:
            out.append(
                f"claim {c.get('text')!r} cites {bad or 'nothing'}: use F/L ids from FACTS.md or M-keys from "
                "measured.json"
            )
    return out


SECONDS_RE = re.compile(r"(?i)\b(under|less than|below)?\s*(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds)\b")


def timing_problems(day: Path) -> list[str]:
    """Render times quoted in the copy, captions and claims match today's M-render (within RENDER_TOLERANCE, or an
    "under N" bound it meets). Durations equal to the video's length (M-video) are not render times and pass."""
    facts = _json(day / "measured.json").get("facts", {})
    rs = (facts.get("M-render") or {}).get("value", {}).get("seconds")
    if not rs:
        return []
    vlen = (facts.get("M-video") or {}).get("value", {}).get("seconds")
    texts = []
    cap = _json(day / "caption.json")
    yt, x = cap.get("youtube", {}) or {}, cap.get("x", {}) or {}
    texts += [
        ("caption.json youtube", str(yt.get("title", "")) + " " + str(yt.get("description", ""))),
        ("caption.json x", str(x.get("text", ""))),
        ("caption.json instagram", str((cap.get("instagram") or {}).get("text", ""))),
    ]
    for cid, line in (_json(day / "copy.json").get("lines", {}) or {}).items():
        texts.append((f"copy.json {cid}", str((line or {}).get("text", "")).replace("\n", " ")))
    for c in _json(day / "brief.json").get("claims", []):
        if "M-render" in str(c.get("fact", "")):
            texts.append(("brief claim", str(c.get("text", ""))))
    out = []
    for where, text in texts:
        for m in SECONDS_RE.finditer(text):
            n = float(m.group(2))
            if vlen and abs(n - vlen) <= 1:
                continue  # the video's length, not its render time
            if m.group(1):
                ok = rs < n
            else:
                ok = abs(n - rs) <= RENDER_TOLERANCE * rs
            if not ok:
                out.append(
                    f"{where} says {m.group(0).strip()!r} but this render took {rs} s (M-render): quote it within "
                    f'{RENDER_TOLERANCE:.0%} or as "under {facts["M-render"]["value"].get("under") or "N"} s"'
                )
    return out


def approval_problems(day: Path) -> list[str]:
    sys.path.insert(0, str(HERE))
    from enqueue import approval_problems as ap

    return ap(day)


TREND_KINDS = ("event", "genre")  # an event is news; a genre is a style people are making
TREND_ORIGINS = ("web", "owner-seed")
TREND_MAX_AGE = {"event": 7, "genre": 30}  # days between a source's date and the brief's date


def trend_problems(day: Path) -> list[str]:
    """The shape of brief.json's trend, so the reviewer's honesty check has real sources to read."""
    import datetime as _dt

    if not (day / "brief.json").is_file():
        return []  # a missing brief is reported by the other checks
    brief = _json(day / "brief.json")
    trend = brief.get("trend")
    if not trend:
        return (
            ["format trend-reaction needs a trend (summary and sources)"]
            if brief.get("format") == "trend-reaction"
            else []
        )
    if not isinstance(trend, dict):
        return ["trend must be an object or null"]
    out = []
    if not str(trend.get("summary", "")).strip():
        out.append("trend.summary is empty")
    kind = trend.get("kind", "event")
    if kind not in TREND_KINDS:
        out.append(f"trend.kind must be one of {list(TREND_KINDS)}")
        kind = "event"
    origin = trend.get("origin", "web")
    if origin not in TREND_ORIGINS:
        out.append(f"trend.origin must be one of {list(TREND_ORIGINS)}")
    if origin == "owner-seed" and not re.match(r"^sd-\d{4}$", str(trend.get("seed", ""))):
        out.append("trend.origin owner-seed needs trend.seed (the seed id, like sd-0001)")
    if kind == "genre" and not str(trend.get("demo", "")).strip():
        out.append("a genre trend needs trend.demo: how the video shows funkbox making this style itself")
    sources = trend.get("sources")
    if not isinstance(sources, list) or not sources:
        return out + ["trend.sources needs at least one {title, url, date}"]
    if kind == "genre" and origin == "web" and len(sources) < 2:
        out.append("a genre trend found on the web needs at least 2 independent sources (or come from an owner seed)")
    try:
        today = _dt.date.fromisoformat(str(brief.get("date", "")))
    except ValueError:
        today = None
    for i, src in enumerate(sources):
        if (
            not isinstance(src, dict)
            or not str(src.get("title", "")).strip()
            or not re.match(r"^https?://\S+$", str(src.get("url", "")))
        ):
            out.append(f"trend.sources[{i}] needs a title and an http(s) url")
            continue
        try:
            sd = _dt.date.fromisoformat(str(src.get("date", "")))
        except ValueError:
            out.append(f"trend.sources[{i}].date must be YYYY-MM-DD")
            continue
        if today and (today - sd).days > TREND_MAX_AGE[kind]:
            out.append(
                f"trend.sources[{i}] is {(today - sd).days} days old; a {kind} trend allows {TREND_MAX_AGE[kind]}"
            )
    return out


def voiceover_problems(day: Path) -> list[str]:
    """Rule 7. Nothing to check when the reel has no voiceover."""
    audio_cfg = _json(day / "reel.json").get("audio", {}) or {}
    if not audio_cfg.get("voiceover"):
        return []
    from funkbox.reel.audio import APPROVED_VOICES

    audit = _json(day / "final.text_audit.json")
    if not audit:
        return ["voiceover: no final.text_audit.json; render with promo/measure.py render first"]
    out = []
    tts = audit.get("tts") or {}
    mode, voice = tts.get("mode"), tts.get("voice")
    if mode not in ("kokoro", "piper"):
        out.append(f"voiceover: the audit's voice mode is {mode!r}; it must be a real local voice (kokoro or piper)")
    elif mode == "kokoro" and voice not in APPROVED_VOICES:
        out.append(f"voiceover: voice {voice!r} is not one of the approved voices {list(APPROVED_VOICES)}")
    spoken = [e for e in audit.get("entries", []) if e.get("kind") == "voiceover"]
    if not spoken:
        out.append('voiceover: reel.json turns it on but no line was spoken (give shots a "vo" copy id)')
    out += [
        f"voiceover: spoken line {e.get('copy_id')!r} is not exact in the audit"
        for e in spoken
        if not e.get("text_exact")
    ]
    heard = _json(day / "heard.json")
    if spoken:
        sys.path.insert(0, str(HERE))
        from hear import sha256

        if not heard:
            out.append("voiceover: no heard.json; run python promo/hear.py on the day (measure.py render does)")
        elif (day / "final.mp4").is_file() and heard.get("video_sha256") != sha256(day / "final.mp4"):
            out.append("voiceover: heard.json is for another render of final.mp4; run promo/hear.py again")
        else:
            out += [
                f"voiceover: line {x.get('copy_id')!r} was heard as {x.get('heard')!r}, not {x.get('expected')!r} "
                f"(similarity {x.get('similarity')}); fix the wording or add a pronounce entry in copy.json"
                for x in heard.get("lines", [])
                if not x.get("ok")
            ]
            if len(heard.get("lines", [])) != len(spoken):
                out.append("voiceover: heard.json does not cover every spoken line; run promo/hear.py again")
    return out


# --------------------------------------------------------------------------- 8. the picture and the song
MIN_SHOTS, MIN_SOURCES, MIN_TECHNIQUES = 7, 5, 3  # a voiceover day may use fewer, longer shots (MIN_SHOTS_VOICE)
MIN_SHOTS_VOICE = 5
MAX_SHARE = 0.45  # of the video's length, for any one source
STOCK_GAP, GENRE_GAP, ENDING_GAP = 3, 4, 2  # days
LOOK_SIMILAR = 0.85  # two shaders whose code matches this much are the same look with other numbers
DROP_SLACK = 0.06  # s: a cut sits on a frame, the drop on a beat
REPO = "israelwebdev/funkbox"
TECHNIQUES = {
    "flying caption": lambda s: (s.get("caption") or {}).get("fly", "none") != "none",
    "word highlight": lambda s: bool((s.get("caption") or {}).get("highlight")),
    "moving picture inside the words": lambda s: bool(_src(s).get("mask_copy_id")),
    "split screen": lambda s: "grid" in _src(s),
    "3D photo (parallax)": lambda s: (s.get("motion") or {}).get("type") == "parallax",
    "push-in": lambda s: (s.get("motion") or {}).get("type") == "frame",
    "callout": lambda s: bool(s.get("callouts")),
    "drawn arrow or mark": lambda s: bool(s.get("annotations")),
    "speed ramp": lambda s: isinstance(_src(s).get("speed"), list),
    "product shot": lambda s: bool(s.get("product")),
    "animated poster": lambda s: "poster" in Path(str(_src(s).get("video", ""))).stem,
    "voiceover": lambda s: bool(s.get("vo")),
}


def _src(shot: dict) -> dict:
    return shot.get("source") or {}


def shot_source(shot: dict) -> str:
    """What a shot shows, as one name: the file, a grid, or a colour. Two trims of one file are one source."""
    src = _src(shot)
    if "grid" in src:
        return "grid:" + "+".join(sorted(_cells(src)))
    return next((Path(str(src[k])).name for k in ("video", "image", "funk2", "color") if src.get(k)), "?")


def _cells(src: dict) -> list[str]:
    return [Path(str(c.get("video", "?"))).name for c in (src.get("grid") or {}).get("cells", [])]


def files_used(reel: dict) -> set[str]:
    out = set()
    for s in reel.get("shots", []):
        out |= set(_cells(_src(s))) if "grid" in _src(s) else {shot_source(s)}
    return out


def ending(reel: dict) -> str:
    """How a reel ends: its end card's template, or the picture its last shot shows."""
    if reel.get("end_card"):
        return "end card " + str(reel["end_card"].get("template", "brand-split"))
    shots = reel.get("shots") or [{}]
    return "a shot of " + shot_source(shots[-1])


def stock() -> set[str]:
    """File names that every day's asset pack can hold: fine to use, dull to use every day."""
    import assets
    import looks

    return (
        {f"look-{n}.mp4" for n in looks.bundled()}
        | {f"{k}{Path(rel).suffix}" for k, (rel, _) in assets.STILLS.items()}
        | {f"{c[0]}.png" for c in assets.CARDS}
        | {"demo-ad.mp4"}
    )


def _code(p: Path) -> str:
    """A shader without comments and spacing."""
    t = re.sub(r"/\*.*?\*/|//[^\n]*", "", p.read_text(encoding="utf-8"), flags=re.S)
    return re.sub(r"\s+", "", t)


def look_problems(day: Path, reel: dict, earlier: list[Path]) -> list[str]:
    from difflib import SequenceMatcher

    import looks

    own = {p.stem: p for p in sorted((day / "looks").glob("*.frag"))}
    shown = [n for n in own if f"look-{n}.mp4" in files_used(reel)]
    if not shown:
        return ["no look written for today is on screen: write looks/NAME.frag and render it with promo/looks.py"]
    known = [(f"promo/looks/{n}", looks.BUNDLED / f"{n}.frag") for n in looks.bundled()]
    known += [(f"shaders/{p.stem}", p) for p in sorted((HERE.parent / "shaders").glob("*.frag"))]
    known += [(f"{d.name}'s {p.stem}", p) for d in earlier for p in sorted((d / "looks").glob("*.frag"))]
    codes = [(label, _code(p)) for label, p in known]
    out = []
    for n in shown:
        mine = _code(own[n])
        for label, theirs in codes:
            m = SequenceMatcher(None, mine, theirs, autojunk=False)
            if m.quick_ratio() >= LOOK_SIMILAR and m.ratio() >= LOOK_SIMILAR:
                out.append(f"look {n!r} is {label} with small changes; write a different one")
                break
    return out


def visual_problems(day: Path) -> list[str]:
    reel, brief = _json(day / "reel.json"), _json(day / "brief.json")
    if not reel.get("shots") or brief.get("queued_as"):
        return []
    sys.path.insert(0, str(HERE))
    shots, voiced = reel["shots"], bool((reel.get("audio") or {}).get("voiceover"))
    earlier = [day.parent / b["_day"] for b in earlier_briefs(day)]  # newest first
    out = []

    least = MIN_SHOTS_VOICE if voiced else MIN_SHOTS
    if len(shots) < least:
        out.append(f"{len(shots)} shots: use at least {least}")
    names = {shot_source(s) for s in shots}
    if len(names) < MIN_SOURCES:
        out.append(f"only {len(names)} different sources ({', '.join(sorted(names))}): show at least {MIN_SOURCES}")
    used = [t for t, has in TECHNIQUES.items() if any(has(s) for s in shots)]
    if len(used) < MIN_TECHNIQUES:
        rest = ", ".join(t for t in TECHNIQUES if t not in used)
        out.append(
            f"only {len(used)} technique(s) ({', '.join(used) or 'none'}); use {MIN_TECHNIQUES}. Not used: {rest}"
        )

    out += look_problems(day, reel, earlier)
    repeats, stk = {}, stock()
    for d in earlier[:STOCK_GAP]:
        for f in files_used(reel) & files_used(_json(d / "reel.json")) & stk:
            repeats.setdefault(f, d.name)
    out += [f"{f} was on screen on {d}; rest it for {STOCK_GAP} days" for f, d in sorted(repeats.items())]
    for d in earlier[:ENDING_GAP]:
        if ending(_json(d / "reel.json")) == ending(reel):
            out.append(f"the video ends on {ending(reel)}, like {d.name}; end it another way")
            break

    lines = _json(day / "copy.json").get("lines", {})
    last = shots[-1]
    ids = list(((reel.get("end_card") or {}).get("copy") or {}).values())
    if not reel.get("end_card"):
        ids = [(last.get("caption") or {}).get("copy_id"), *(c.get("copy_id") for c in last.get("callouts") or [])]
    said = [re.sub(r"\s+", "", str((lines.get(i) or {}).get("text", ""))).lower() for i in ids]
    if not any(REPO in t for t in said):
        out.append("the ending does not show IsraelWebDev/funkbox: put it on the end card, or in the last shot's text")
    return out + song_problems(day, reel, earlier, voiced) + share_problems(day, shots, voiced)


def song_problems(day: Path, reel: dict, earlier: list[Path], voiced: bool) -> list[str]:
    import music

    if Path(str((reel.get("audio") or {}).get("music", ""))).name != music.SONG:
        return [f'audio.music must be the day\'s song, "{music.SONG}"']
    song = _json(day / "assets.json").get("music") or {}
    return [
        f"{song.get('style')} was the song on {d.name}; pick another genre (promo/music.py --genre)"
        for d in earlier[:GENRE_GAP]
        if song.get("style") and (_json(d / "assets.json").get("music") or {}).get("style") == song["style"]
    ][:1]


def legibility_problems(reel) -> list[str]:
    """Outlined captions (a style with a stroke and no box, such as bold-pop) carry their own contrast: the letters
    against their outline. brand.from can pick a dark text colour, which on a dark outline reads as a black blot."""
    from funkbox.reel import captions
    from funkbox.reel.brand import contrast, rgb_to_hex

    out = []
    for name in sorted({s.caption.style for s in reel.shots if s.caption}):
        st = captions.load_style(name)
        if getattr(st, "box", None) or not getattr(st, "stroke", 0):
            continue
        ink, edge = (captions.colour(c, reel.brand) for c in (st.color, st.stroke_color))
        if contrast(ink, edge) < 4.5:
            out.append(
                f"{name} captions are {rgb_to_hex(ink)} on a {rgb_to_hex(edge)} outline: unreadable. Set brand.text and "
                "brand.secondary yourself (white and near-black) and leave brand.from out"
            )
    return out


def share_problems(day: Path, shots: list[dict], voiced: bool) -> list[str]:
    """What needs the resolved timeline: one source's screen time, the cut on the drop, the video's length."""
    from funkbox.reel import audio, timeline, validate

    try:
        reel = validate.load_reel(day / "reel.json")
        spans = timeline.build_timeline(reel, beats=audio.beat_grid_for(reel))
    except Exception as e:  # noqa: BLE001 - reel validate reports it properly
        return [f"reel.json's timeline does not resolve ({e}); run funkbox reel validate"]
    fps, total = reel.settings.fps, max(s.end for s in spans)
    out = legibility_problems(reel)
    screen: dict[str, float] = {}
    for s in spans:
        if s.kind == "shot":
            k = shot_source(shots[s.index])
            screen[k] = screen.get(k, 0) + s.end - s.start
    out += [
        f"{k} is on screen for {v / total:.0%} of the video (at most {MAX_SHARE:.0%})"
        for k, v in screen.items()
        if v / total > MAX_SHARE
    ]
    song = _json(day / "assets.json").get("music") or {}
    drop = next((x for x in song.get("sections", []) if x["name"] == "drop"), None)
    if voiced or not drop:
        return out  # a spoken line sets its own shot's length
    at = drop["at_beat"] * 60 / song["bpm"]
    if min(abs(s.start - at) for s in spans) > DROP_SLACK + 1 / fps:
        out.append(f"no cut lands on the drop (beat {drop['at_beat']}, {at:.2f} s): start a new shot there")
    if not song["seconds"] - 1 <= total <= song["seconds"] + 2.5:
        out.append(
            f"the video is {total:.1f} s but the song's last hit rings out at {song['seconds']} s: fit the shots "
            f"to its {song['beats']} beats, or write a longer song (promo/music.py --seconds)"
        )
    return out


def check(day: Path) -> list[str]:
    return (
        caption_problems(day)
        + voiceover_problems(day)
        + variety_problems(day)
        + feedback_problems(day)
        + claim_problems(day)
        + approval_problems(day)
        + trend_problems(day)
        + timing_problems(day)
        + visual_problems(day)
    )


def add_feedback(day: Path, log: Path | None = None) -> bool:
    """Append the day's product feedback to the running backlog next to the day folders. False if already there."""
    log = log or day.parent.parent / "feedback.jsonl"
    f = _json(day / "feedback.json")
    if not f:
        raise SystemExit(f"{day}/feedback.json is missing")
    seen = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()] if log.is_file() else []
    if any(e.get("day") == day.name for e in seen):
        return False
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"day": day.name, **f}, ensure_ascii=False) + "\n")
    return True


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "feedback":
        print("feedback added" if add_feedback(Path(sys.argv[2])) else "feedback already in the backlog")
        sys.exit(0)
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    probs = check(Path(sys.argv[1]))
    print("\n".join(f"lint: {p}" for p in probs) or "lint: OK")
    sys.exit(1 if probs else 0)
