"""auto_reel: build <slug>.reel.json for a project, deterministically (seeded by the slug).

Order: hook (first copy line) -> body lines -> end card (ids starting ``end_`` plus ``url``, or ``cta_ids``).
Only APPROVED, locked copy is used (project.copy_lock_error); shots reference copy by id only, like every reel.
"""

from __future__ import annotations

import json
import hashlib
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from funkbox.media import ffmpeg_info, info_seconds

from . import audio, brand as brandmod, captions, collision, copydeck, depth
from . import project as P
from . import themes
from .schema import FORMAT_PRESETS, Brand, ReelError
from .timeline import VO_LEAD, VO_TAIL

W, H, FPS = 1080, 1920, 30
END_SECONDS = 4.0
MIN_CLIP_SHARE = 0.40  # clip share when clips are a minority of the assets (clip_share=None)
PACE_SECONDS = {"fast": 1.3, "calm": 2.2}
MIN_SHOT = 0.8
PRODUCT_H = 0.38
PRODUCT_Y = 0.78  # bottom anchor; the reels UI owns the bottom 22%
SHRINK = 0.85
PRODUCT_IMAGE = "product/product.png"
PLACEMENTS = (("bottom-centre", 0.5), ("right-third", 0.7), ("left-third", 0.3))
FAST_TRANSITIONS = ("cut", "zoom-punch", "push", "cut", "flash")
FILLER_MIN_VISUALS = 4
FILLER_SHADERS = ("warp", "plasma", "fbm_flow", "blobs", "moire", "rings")
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VID_EXT = {".mp4", ".mov", ".webm"}
AUD_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}
HOLD = 0.35  # a finished caption stays up at least this long


@dataclass
class AutoResult:
    slug: str
    reel: dict
    path: Path
    report: object = None  # validate.Report
    storyboard: Path | None = None
    notes: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def text(self) -> str:
        s = self.stats
        out = [
            f"project_auto_reel for {self.slug!r}: {self.path}",
            f"{s.get('shots')} shots + end card, {s.get('total', 0):.1f}s total, product in {s.get('product_shots')} "
            f"of {s.get('shots')} shots, {s.get('clip_shots')} clip shot(s), motion {s.get('motion')}, "
            f"voice-over {'on' if s.get('voiceover') else 'off'}, music {s.get('music') or 'none'}",
        ]
        out += [f"note: {n}" for n in self.notes]
        out.append("validate: " + (self.report.text() if self.report is not None else "?"))
        if self.storyboard:
            out.append(f"storyboard: {self.storyboard}")
        return "\n".join(out)


# --------------------------------------------------------------------------- #
def _roles(deck: copydeck.CopyDeck, cta_ids: list[str] | None, has_logo: bool) -> dict:
    ids = list(deck.lines)
    if cta_ids:
        bad = [c for c in cta_ids if c not in deck.lines]
        if bad:
            raise ReelError([f"cta_ids {bad} are not in the approved copy (have {ids})"])
        end_ids = list(dict.fromkeys(cta_ids))
    else:
        end_ids = [i for i in ids if i.startswith("end_")]
        if "url" in deck.lines and "url" not in end_ids:
            end_ids.append("url")
    rest = [i for i in ids if i not in end_ids]
    if not rest:
        raise ReelError(
            [
                "the approved copy has no hook/body line: add at least one line that is not an end_* line "
                "(the first line is the hook)"
            ]
        )
    hook, body = rest[0], rest[1:]
    end = None
    if end_ids:
        non_url = [i for i in end_ids if i != "url"]
        url = "url" if "url" in end_ids else None
        head = next((i for i in non_url if re.search(r"head", i)), non_url[0] if non_url else None)
        others = [i for i in non_url if i != head]
        sub = next((i for i in others if re.search(r"sub", i)), others[0] if others else None)
        if cta_ids and len(cta_ids) >= 2 and "url" not in cta_ids:  # explicit order: headline, sub, url
            head, sub, url = (list(cta_ids) + [None, None])[:3]
        if head and sub and url:
            end = {"template": "brand-split", "copy": {"headline": head, "sub": sub, "url": url}}
        elif head and url and has_logo:
            end = {"template": "centered-logo", "copy": {"headline": head, "url": url}}
        else:
            raise ReelError(
                [
                    "cannot build an end card from the copy ids " + str(end_ids) + ": the 'brand-split' end card needs "
                    "three lines (end_head, end_sub, url); 'centered-logo' needs end_head and url plus a brand logo. "
                    "Add the missing lines with project_propose_copy (the user approves them), or pass cta_ids."
                ]
            )
    return {"hook": hook, "body": body, "end": end, "end_ids": end_ids}


def _clip_duration(path: Path) -> float | None:
    try:
        return info_seconds(ffmpeg_info(path))
    except Exception:  # noqa: BLE001 - no ffmpeg, or a file it hangs on: the length is unknown
        return None


def make_fillers(d: Path, brand: dict, count: int, rng: random.Random) -> list[str]:
    """funk2 recipes tinted with the brand palette: a brand-coloured gradient PNG multiplied into an animated
    shader (no text). Returns project-relative recipe paths."""
    out = []
    pr, sc = (
        np.array(brandmod.hex_to_rgb(brand["primary"]), float),
        np.array(brandmod.hex_to_rgb(brand["secondary"]), float),
    )
    light = pr + (255 - pr) * 0.45
    shaders = list(FILLER_SHADERS)
    rng.shuffle(shaders)
    fdir = d / "funk2"
    fdir.mkdir(parents=True, exist_ok=True)
    w, h = 270, 480
    yy, xx = np.mgrid[0:h, 0:w]
    for j in range(count):
        ang = rng.uniform(0, math.pi)
        t = ((xx / w - 0.5) * math.cos(ang) + (yy / h - 0.5) * math.sin(ang)) + 0.5
        t = np.clip(t, 0, 1)[..., None]
        mid = np.clip(0.5 + 0.5 * np.sin((t * 2.0 + j) * math.pi), 0, 1)
        img = (pr * (1 - t) + light * t) * (1 - 0.5 * mid) + sc * (0.5 * mid) * 0.6 + pr * (0.5 * mid) * 0.4
        Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(fdir / f"filler-{j + 1}-bg.png")
        recipe = {
            "version": 2,
            "settings": {"width": 540, "height": 960, "fps": 30, "seconds": 2, "seed": 7 + j},
            "palette": {"name": "mono", "cycles": 1},
            "layers": [
                {"type": "shader", "shader": f"shaders/{shaders[j % len(shaders)]}.frag"},
                {
                    "type": "image",
                    "path": f"filler-{j + 1}-bg.png",
                    "fit": "cover",
                    "blend": "multiply",
                    "opacity": 1.0,
                },
            ],
            "post": [{"name": "vignette", "amount": 0.3}],
        }
        (fdir / f"filler-{j + 1}.json").write_text(json.dumps(recipe, indent=2) + "\n", encoding="utf-8")
        out.append(f"funk2/filler-{j + 1}.json")
    return out


# --------------------------------------------------------------------------- #
@dataclass
class _Plan:
    """What the steps of ``auto_reel`` have decided so far. Each step reads the fields set above its own and fills in
    the next ones. ``rng`` is shared: the steps must draw from it in the same order for a slug to give the same reel."""

    slug: str
    dir: Path
    length_s: float
    style: str
    pace: str
    clip_share: float | None
    product_every: int
    formats: list[str] | None
    bpm: float | None
    rng: random.Random
    theme: str | None = None
    notes: list[str] = field(default_factory=list)
    # _read_project
    brand: dict = field(default_factory=dict)
    deck: copydeck.CopyDeck | None = None
    logo: str | None = None
    roles: dict = field(default_factory=dict)
    has_product: bool = False
    # _gather_assets
    visuals: list[dict] = field(default_factory=list)  # stills, then filler
    clips: list[Path] = field(default_factory=list)
    n_stills: int = 0
    n_filler: int = 0
    music: Path | None = None
    # _time_lines
    fonts: captions.Fonts | None = None
    vo_on: bool = False
    reveal: dict[str, str] = field(default_factory=dict)  # copy id -> caption reveal
    line_seconds: dict[str, float] = field(default_factory=dict)  # copy id -> length of the shot that shows it
    n: int = 0  # shots, without the end card
    free_seconds: float = 0.0  # length of a shot without a line
    # _assign_visuals, _build_shots, _set_durations
    seq: list[dict] = field(default_factory=list)  # the visual of each shot
    shots: list[dict] = field(default_factory=list)
    motion: str = "kenburns"
    total: float = 0.0  # seconds, with the end card

    @property
    def end(self) -> dict | None:
        return self.roles["end"]

    @property
    def end_seconds(self) -> float:
        return END_SECONDS if self.end else 0.0

    @property
    def colours(self) -> Brand:
        """The brand's colours in the form the caption layout takes."""
        return Brand(primary=self.brand["primary"], secondary=self.brand["secondary"], text=self.brand["text"])


def auto_reel(
    slug: str,
    length_s: float = 20.0,
    style: str = "red-box",
    pace: str = "fast",
    cta_ids: list[str] | None = None,
    music: str | None = None,
    *,
    clip_share: float | None = None,
    product_every: int = 2,
    formats: list[str] | None = None,
    bpm: float | None = None,
    theme: str | None = None,
) -> AutoResult:
    """``clip_share``: fraction of shots that use video clips (None = follow the assets: the share of clips among
    the supplied visuals, at least 40%). ``product_every``: the product goes in every Nth shot and the last
    (0 = never). ``formats``: extra output formats, e.g. ["9x16", "16x9"]. ``bpm``: a fixed beat grid for the cuts
    (no music analysis needed). ``theme``: a video theme (reel.themes) for the stills and the end card; without music
    of the project's own, one of the theme's songs plays."""
    d = P.project_dir(slug)
    _check_project(slug, d)
    p = _Plan(
        slug,
        d,
        length_s,
        style,
        pace,
        clip_share,
        product_every,
        formats,
        bpm,
        random.Random(slug),
        theme=theme or None,
    )
    _check_options(p)
    _read_project(p, cta_ids)
    _gather_assets(p, music)
    _theme_music(p)
    _time_lines(p)
    _assign_visuals(p)
    _build_shots(p)
    _set_durations(p)
    return _write_reel(p, _reel_dict(p, _snap_to_beats(p)))


def _check_project(slug: str, d: Path) -> None:
    """The copy is approved and the intake is written (spec 3.3: audience, what to omit, footage, names, voice)."""
    err = P.copy_lock_error(slug)
    if err:
        raise ReelError([f"project_auto_reel needs approved copy: {err}"])
    from . import guard

    try:
        if guard.load_intake(d) is None:
            raise ReelError(
                [
                    f"project_auto_reel needs an intake first: write {d / guard.INTAKE_FILE} "
                    "(audience, length, omit, sources, names, voiceover)"
                ]
            )
    except guard.GuardError as e:
        raise ReelError([str(e)]) from None


def _check_options(p: _Plan) -> None:
    if p.pace not in PACE_SECONDS:
        raise ReelError([f"pace must be one of {sorted(PACE_SECONDS)}"])
    if p.style not in captions.list_styles():
        raise ReelError([f"unknown caption style {p.style!r}; have {captions.list_styles()}"])
    if isinstance(p.length_s, bool) or not isinstance(p.length_s, (int, float)) or not 8 <= p.length_s <= 60:
        raise ReelError(["length_s must be between 8 and 60 seconds"])
    if p.clip_share is not None and (isinstance(p.clip_share, bool) or not 0.0 <= float(p.clip_share) <= 1.0):
        raise ReelError(["clip_share must be between 0 and 1 (or omitted to follow the assets)"])
    if isinstance(p.product_every, bool) or not isinstance(p.product_every, int) or p.product_every < 0:
        raise ReelError(["product_every must be 0 (never) or a whole number of shots (1 = every shot)"])
    if p.bpm is not None and not 30 <= float(p.bpm) <= 300:
        raise ReelError(["bpm must be between 30 and 300"])
    if p.theme and p.theme not in themes.THEMES:
        raise ReelError([f"unknown theme {p.theme!r}; have {sorted(themes.THEMES)}"])
    if p.theme and p.formats:
        raise ReelError(["themes are drawn for 9:16 only: leave formats out"])
    if p.formats:
        bad = [f for f in p.formats if f not in FORMAT_PRESETS]
        if bad:
            raise ReelError([f"unknown formats {bad}; presets are {list(FORMAT_PRESETS)}"])


def _project_brand(p: _Plan) -> dict:
    """The project's brand; without one, colours taken from its product or logo, else the defaults."""
    br = P.load_meta(p.slug).get("brand")
    if br:
        return br
    if (p.dir / "product" / "product.png").is_file() or (p.dir / "brand" / "logo.png").is_file():
        br = brandmod.brand_from_assets(p.slug)
        p.notes.append("no brand was set yet; project_brand was run automatically (override with project_set_brand)")
        return br
    p.notes.append("no product or logo to take colours from: default brand colours used (set_brand to change)")
    return {
        "primary": "#c8102e",
        "secondary": "#1a1a1a",
        "text": "#ffffff",
        "font_caption": brandmod.DEFAULT_CAPTION_FONT,
        "font_display": brandmod.DEFAULT_DISPLAY_FONT,
        "logo": None,
    }


def _read_project(p: _Plan, cta_ids: list[str] | None) -> None:
    """Brand, approved copy and what each copy line is for."""
    br = p.brand = _project_brand(p)
    p.deck = copydeck.load_copy(p.dir / "copy.json")
    p.has_product = (p.dir / PRODUCT_IMAGE).is_file()
    p.logo = br.get("logo") if br.get("logo") and (p.dir / br["logo"]).is_file() else None
    p.roles = _roles(p.deck, cta_ids, bool(p.logo))
    if not p.has_product:
        p.notes.append("no product image: shots have no product (project_ingest one, or project_set_product)")


def _gather_assets(p: _Plan, music: str | None) -> None:
    """Stills, clips and the music track; funk2 filler when there are fewer than 4 visuals."""
    d = p.dir
    stills = [f for f in P.files_in(d / "shots") if f.suffix.lower() in IMG_EXT]
    p.clips = [f for f in P.files_in(d / "clips") if f.suffix.lower() in VID_EXT]
    p.n_stills = len(stills)
    p.visuals = [{"kind": "image", "path": f.relative_to(d).as_posix()} for f in stills]
    if p.theme and p.has_product:  # a theme shows photos, the product's among them, and no overlay
        p.visuals.append({"kind": "image", "path": PRODUCT_IMAGE})
    n_real = len(p.visuals) + len(p.clips)
    p.n_filler = 0 if p.theme and n_real else max(0, FILLER_MIN_VISUALS - n_real)
    if p.n_filler:
        p.visuals += [{"kind": "funk2", "path": f} for f in make_fillers(d, p.brand, p.n_filler, p.rng)]
        p.notes.append(
            f"only {n_real} visual asset(s) in shots/ and clips/: added {p.n_filler} funk2 filler recipe(s) in "
            f"the brand colours (funk2/). Drop more scene images or clips in the inbox for a richer ad."
        )
    mus = [f for f in P.files_in(d / "music") if f.suffix.lower() in AUD_EXT]
    if music:
        sel = [f for f in mus if f.name == music or f.stem == music]
        if not sel:
            raise ReelError([f"no music file {music!r} in music/ (have {[f.name for f in mus]})"])
        p.music = sel[0]
    elif mus:
        p.music = max(mus, key=lambda f: (_clip_duration(f) or 0.0, f.name))  # the longest track
        if len(mus) > 1:
            p.notes.append(f"{len(mus)} music files: using the longest, {p.music.name} (pick another with music=)")


def _theme_turn(slug: str) -> int:
    """Which of a theme's colour sets and songs this project gets: the same every time for one project."""
    return int.from_bytes(hashlib.sha256(slug.encode("utf-8")).digest()[:4], "big")


def _theme_music(p: _Plan) -> None:
    """Without music of its own, a themed reel plays one of the theme's songs, copied into theme/ so that the reel
    stays self-contained."""
    if not p.theme or p.music:
        return
    score = themes.song(p.theme, _theme_turn(p.slug))
    p.music = p.dir / "theme" / score.name
    p.music.parent.mkdir(exist_ok=True)
    p.music.write_bytes(score.read_bytes())
    p.notes.append(f"music: the {p.theme} theme's {score.name[: -len('.music.json')]!r} (your own: music= )")


def _time_lines(p: _Plan) -> None:
    """How long every copy line needs (caption reveal and voice-over), and how many shots without a line fill the
    rest of the length."""
    hook, body = p.roles["hook"], p.roles["body"]
    p.fonts = captions.fonts_for(p.brand, p.dir)
    p.vo_on = audio.tts_mode() != "none" and len(p.deck.lines) > 0
    if not p.vo_on:
        p.notes.append("voice-over off: " + audio.tts_unavailable_reason())
    cap_ids = [hook] + body
    p.reveal = {hook: "typewriter"}
    for j, cid in enumerate(body):
        p.reveal[cid] = "words" if j % 2 == 0 else "typewriter"
    if p.theme:  # a page's words are part of it: up from its first frame
        p.reveal = dict.fromkeys(cap_ids, "none")
    vo_len = {cid: audio.wav_duration(audio.synthesize(p.deck, cid)) for cid in cap_ids} if p.vo_on else {}
    for cid in cap_ids:
        lay = _caption_layout(cid, p.deck, captions.load_style(p.style), p.fonts, p.colours, "bottom")
        nd = max(MIN_SHOT, captions.CAPTION_DELAY + captions.reveal_seconds(lay, p.reveal[cid], vo_len.get(cid)) + HOLD)
        if cid in vo_len:
            nd = max(nd, vo_len[cid] + VO_LEAD + VO_TAIL + 0.05)
        p.line_seconds[cid] = nd
    # captioned shots take what their lines need; the remaining time is shared by uncaptioned shots whose
    # count follows the pace (and which are never shorter than min_free)
    T = float(p.length_s) - p.end_seconds
    min_free = 0.9 if p.pace == "fast" else 1.5
    free_time = T - sum(p.line_seconds.values())
    if free_time >= min_free:
        n_free = round(free_time / PACE_SECONDS[p.pace])
        n_free = max(math.ceil(free_time / 3.0), min(n_free, int(free_time // min_free)), 1)
    else:
        n_free = 0
    p.n = len(cap_ids) + n_free
    if p.n < 2:
        p.n = 2
        n_free = 1
    if not n_free and free_time > 0:  # no room for extra shots: the lines' shots stretch a little
        for cid in p.line_seconds:
            p.line_seconds[cid] += free_time / len(cap_ids)
    if free_time < -2.0:
        raise ReelError(
            [
                f"the {len(cap_ids)} copy lines need {sum(p.line_seconds.values()):.1f}s (caption reveals and "
                f"voice-over) but length_s={p.length_s:g} leaves {T:.1f}s; raise length_s or shorten/cut lines"
            ]
        )
    p.free_seconds = max(0.0, free_time) / n_free if n_free else 0.0


def _clip_slots(p: _Plan, n_clips: int) -> set[int]:
    """Which shots show a clip, and the notes about it. ``n_clips``: the clip files there are."""
    n = p.n
    if p.clip_share is not None:
        share = float(p.clip_share)
    elif n_clips:
        share = max(MIN_CLIP_SHARE, n_clips / (n_clips + p.n_stills))
    else:
        share = 0.0
    if not n_clips:
        c = 0
    elif not p.visuals or share >= 1.0:
        c = n
    else:
        c = int(math.floor(share * n + 1e-9))
        if p.clip_share is None:
            c = min(c, n_clips)  # following the assets: never repeat a clip to fill the share
    if n_clips and c > n_clips:
        p.notes.append(f"{c} clip shots from {n_clips} clip file(s): clips repeat")
    if n_clips and p.clip_share is None and p.visuals:
        p.notes.append(
            f"clips in {c} of {n} shots (share follows the assets: {share:.0%}; set clip_share to change it)"
        )
    if not c:
        return set()
    if not p.visuals or c >= n:
        return set(range(n))
    if share >= 0.5:  # mostly clips: spread evenly from the first shot
        return {min(n - 1, (j * n) // c) for j in range(c)}
    # mostly stills: the hook stays a still, clips in between
    return {min(n - 1, max(1, round((j + 0.5) * n / c))) for j in range(c)}


def _assign_visuals(p: _Plan) -> None:
    """A visual per shot: clips take their share of the shots, stills (and filler) cycle through the rest."""
    clip_pool = list(p.clips)
    p.rng.shuffle(clip_pool)
    clips = [{"kind": "video", "path": f.relative_to(p.dir).as_posix(), "file": f} for f in clip_pool]
    slots = _clip_slots(p, len(clips))
    cycle = list(p.visuals)
    p.rng.shuffle(cycle)
    si = ci = 0
    for i in range(p.n):
        if i in slots:
            p.seq.append(clips[ci % len(clips)])
            ci += 1
        else:
            pool = cycle or clips
            p.seq.append(pool[si % len(pool)])
            si += 1


def _still_motion(i: int, parallax: bool) -> dict:
    """The camera move of the still in shot ``i``: a push in, then a move that changes side each time."""
    if parallax:
        if i % 2 == 0:
            return {"type": "parallax", "push": 0.08, "orbit_deg": 0, "dof": 0.25}
        return {"type": "parallax", "push": 0.03, "orbit_deg": 3, "dof": 0.25}
    if i % 2 == 0:
        return {"type": "kenburns", "zoom": [1.0, 1.12], "pan": [[0, 0], [0.02, -0.03]]}
    return {"type": "kenburns", "zoom": [1.12, 1.0], "pan": [[0.02, 0.0], [-0.02, 0.01]]}


def _product_at(k: int, asp: float) -> dict:
    """The ``k``-th product placement: they alternate bottom-centre, right third, left third."""
    _, x = PLACEMENTS[k % len(PLACEMENTS)]
    h_frac = PRODUCT_H
    if h_frac * H * asp > 0.9 * W:  # very wide product: keep it inside the frame
        h_frac = 0.9 * W / (H * asp)
    half = h_frac * H * asp / 2 / W
    x = min(max(x, half + 0.03), 1 - half - 0.03)
    return {
        "image": PRODUCT_IMAGE,
        "x": round(x, 3),
        "y": PRODUCT_Y,
        "height": round(h_frac, 3),
        "depth": 0.85,
        "shadow": 0.6,
        "match_color": 0.5,
    }


def _build_shots(p: _Plan) -> None:
    """Every shot's source, motion, product, caption, voice line and transition; its duration comes next."""
    n, body = p.n, p.roles["body"]
    cap_at: dict[int, str] = {0: p.roles["hook"]}
    for j, cid in enumerate(body):
        cap_at[1 + (j * (n - 1)) // len(body)] = cid
    if p.has_product and p.product_every == 0 and not p.theme:
        p.notes.append("product_every=0: the product appears only on the end card")
    asp = collision.image_aspect(p.dir / PRODUCT_IMAGE) if p.has_product else 1.0
    parallax = depth.available()
    p.motion = "parallax" if parallax else "kenburns"
    if not parallax:
        p.notes.append(f"no depth model ({depth.unavailable_reason()}): stills use Ken Burns instead of parallax")
    placed = 0
    sgn = 1  # the side a parallax still orbits to: it changes each time
    for i, vis in enumerate(p.seq):
        sh: dict = {"id": f"s{i + 1}", "source": {vis["kind"]: vis["path"]}, "motion": {"type": "none"}}
        themed = bool(p.theme) and vis["kind"] == "image"  # the theme frames and moves it
        if themed:
            del sh["motion"]
        elif vis["kind"] == "image":
            sh["motion"] = _still_motion(i, parallax)
            if sh["motion"].get("orbit_deg"):
                sgn = -sgn
                sh["motion"]["orbit_deg"] *= sgn
        if p.has_product and not themed and p.product_every > 0 and (i % p.product_every == 0 or i == n - 1):
            sh["product"] = _product_at(placed, asp)
            placed += 1
        cid = cap_at.get(i)
        if cid:
            anchor = "top" if (i == 0 or i % 2) else "bottom"
            sh["caption"] = {"copy_id": cid, "style": p.style, "reveal": p.reveal[cid], "anchor": anchor}
            if "product" in sh:
                _resolve_collision(sh, p.deck, p.style, p.fonts, p.colours, asp)
            if p.vo_on:
                sh["vo"] = cid
        if p.theme:
            pass  # the theme's transitions apply
        elif i == 0:
            sh["transition_in"] = "cut"
        elif p.pace == "calm":
            sh["transition_in"] = "crossfade"
        else:
            sh["transition_in"] = FAST_TRANSITIONS[i % len(FAST_TRANSITIONS)]
        p.shots.append(sh)


def _set_durations(p: _Plan) -> None:
    """Shot lengths in whole frames, and ``loop`` on a clip that is shorter than its shot."""
    dur = [p.line_seconds[sh["caption"]["copy_id"]] if "caption" in sh else p.free_seconds for sh in p.shots]
    p.total = sum(dur) + p.end_seconds
    if abs(p.total - p.length_s) > 2.0:
        raise ReelError(
            [
                f"the lines need {p.total:.1f}s (voice-over and caption reveals) but length_s={p.length_s:g}; "
                f"raise length_s, shorten lines, or use pace=calm with fewer lines"
            ]
        )
    for sh, x in zip(p.shots, dur):
        sh["duration"] = round(max(0.2, round(x * FPS) / FPS), 3)
    for sh, vis in zip(p.shots, p.seq):
        if vis["kind"] == "video":
            cl = _clip_duration(vis["file"])
            if cl is not None and cl < sh["duration"] + 0.1:
                sh["source"]["loop"] = True


def _snap_to_beats(p: _Plan) -> bool:
    """Whether the cuts snap to beats: with a fixed ``bpm``, or a fast pace and music whose tempo can be found."""
    snap = bool((p.music and p.pace == "fast") or p.bpm)
    if p.music and not p.bpm:
        try:
            audio.detect_beats(p.music)
        except Exception as e:  # noqa: BLE001 - too short / silent for a tempo: keep the music, drop beat snapping
            snap = False
            p.notes.append(f"{p.music.name}: no usable beat ({e}); cuts are not snapped to beats")
        mlen = _clip_duration(p.music)
        if mlen is not None and mlen + 0.5 < p.total:
            p.notes.append(
                f"{p.music.name} is {mlen:.1f}s, shorter than the {p.total:.1f}s ad: the music "
                f"ends early (drop a longer track in the inbox)"
            )
    return snap


def _reel_dict(p: _Plan, snap: bool) -> dict:
    reel = {
        "version": 3,
        "settings": {"width": W, "height": H, "fps": FPS, "safe_area": "reels"},
        "brand": {k: p.brand[k] for k in ("primary", "secondary", "text", "font_caption", "font_display")},
        "copy": "copy.json",
        "audio": {
            "music_gain_db": -14,
            "voiceover": bool(p.vo_on),
            "duck_db": -10,
            "snap_cuts_to_beats": snap,
            "loudness_lufs": -14,
        },
        "shots": p.shots,
    }
    if p.logo:
        reel["brand"]["logo"] = p.logo
    if p.music:
        reel["audio"]["music"] = p.music.relative_to(p.dir).as_posix()
    if p.bpm:
        reel["audio"]["bpm"] = float(p.bpm)
    if p.formats:
        reel["formats"] = list(dict.fromkeys(p.formats))
    if p.end:
        ec = {
            "template": p.end["template"],
            "duration": END_SECONDS,
            "audio": "silence",
            "copy": p.end["copy"],
            "headline_reveal": "typewriter",
        }
        if p.has_product and not p.theme:
            ec["product"] = PRODUCT_IMAGE
        reel["end_card"] = ec
    if p.theme:
        reel["theme"] = p.theme
        reel["theme_tone"] = _theme_turn(p.slug) % themes.TONES
    return reel


def _write_reel(p: _Plan, reel: dict) -> AutoResult:
    """Save the reel, validate it, and report what it is made of."""
    path = p.dir / f"{p.slug}.reel.json"
    path.write_text(json.dumps(reel, indent=2) + "\n", encoding="utf-8")

    from .validate import validate

    rep = validate(str(path))
    if not rep.ok:
        raise ReelError([f"project_auto_reel built a reel that does not validate (kept at {path}):"] + rep.errors)
    P.advance_status(p.slug, "reel-built")
    return AutoResult(
        p.slug,
        reel,
        path,
        rep,
        None,
        p.notes,
        {
            "shots": p.n,
            "total": rep.info.get("total_seconds", p.total),
            "product_shots": sum(1 for s in p.shots if "product" in s),
            "clip_shots": sum(1 for s in p.shots if "video" in s["source"]),
            "filler": p.n_filler,
            "voiceover": p.vo_on,
            "music": p.music.name if p.music else None,
            "motion": p.motion,
            "hook": p.roles["hook"],
            "end_card": (p.end or {}).get("copy"),
        },
    )


def _caption_layout(copy_id: str, deck: copydeck.CopyDeck, style, fonts, colours: Brand, anchor: str):
    """A copy line laid out on the reel's frame, as the renderer will."""
    return captions.layout_block(
        copy_id, deck.text(copy_id), style, fonts, colours, W, H, anchor=anchor, safe_area="reels"
    )


def _resolve_collision(sh: dict, deck: copydeck.CopyDeck, style: str, fonts, brand: Brand, asp: float) -> None:
    """Move the caption anchor (top <-> bottom) when it would overlap the product by more than 8% of the caption
    area; if both anchors collide shrink the product to 0.85x once, then give up with an error."""
    c, p = sh["caption"], sh["product"]
    st = captions.load_style(c["style"])

    def worst(anchor: str, ph: float) -> float:
        lay = _caption_layout(c["copy_id"], deck, st, fonts, brand, anchor)
        pb = collision.product_box(p["x"], p["y"], ph, asp, W, H)
        return collision.overlap_fraction(collision.caption_box(lay), pb)

    cur = c["anchor"]
    order = ["bottom" if cur == "auto" else cur, "bottom" if cur in ("top", "auto") else "top"]
    for attempt in range(2):
        for anchor in order:
            if worst(anchor, p["height"]) <= collision.MAX_OVERLAP:
                c["anchor"] = anchor
                return
        if attempt == 0:
            p["height"] = round(p["height"] * SHRINK, 3)
    raise ReelError(
        [
            f"shot {sh['id']}: caption {c['copy_id']!r} collides with the product at both the top and the "
            f"bottom anchor, even with the product shrunk to {SHRINK}x; shorten that line"
        ]
    )
