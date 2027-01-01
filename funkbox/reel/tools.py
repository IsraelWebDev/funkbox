"""MCP tools of the ``reel`` and ``project`` areas: shot list in, vertical video ad out; projects from dropped files.

Plain module-level functions (``reel_*``, ``project_*``) plus ``register(server)``.
Copy: ``project_propose_copy`` writes only copy.draft.json; copy.json is written solely by ``project_approve_copy``
after the user approves the exact listing (MCP elicitation click, or an explicit chat confirmation when the client
has none). No other tool writes copy.json. GL work runs on the one GL thread (``mcp_util.on_gl``).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from PIL import Image as PILImage
from pydantic import BaseModel, Field

from funkbox.config import funk_home, funk_inputs, funk_out, resolve_path
from funkbox.mcp_util import Context, on_gl, png as _png, safe, safe_async
from funkbox.reel import (
    approval,
    autoreel,
    brand as brandmod,
    captions,
    copydeck,
    endcard,
    ingest as ingestmod,
    render,
    variants_render,
)
from funkbox.reel import project as projmod
from funkbox.reel.schema import ANCHORS, MOTION_TYPES, REVEALS, TRANSITIONS
from funkbox.reel import themes
from funkbox.reel import pictures
from funkbox.tool_options import CaptionStyle, Pace, ThemeName, TimelineAction
from funkbox.reel.beataudit import report_line as _beat_line
from funkbox.reel.storyboard import ALL_FORMATS
from funkbox.reel.storyboard import formats_storyboard as _formats_storyboard
from funkbox.reel.storyboard import storyboard as _storyboard
from funkbox.reel.validate import validate as _validate

OUT_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,60}$")
MAX_SECONDS = 60.0


def _src(reel: Any, project: str | None = None):
    if project:
        if reel:
            raise ValueError("give either reel or project, not both")
        p = projmod.project_dir(project) / f"{project}.reel.json"
        if not p.is_file():
            raise ValueError(f"project {project!r} has no reel yet; call project_auto_reel first")
        return str(p)
    if reel is None or reel == "":
        raise ValueError("give a reel (JSON object or path) or project=<name>")
    if isinstance(reel, str):
        s = reel.strip()
        if s.startswith("{"):
            return json.loads(s)
        return s  # a path to a *.reel.json inside the allowed folders
    if not isinstance(reel, dict):
        raise ValueError("reel must be a JSON object (or a path to a .reel.json file)")
    return reel


def _plan(reel: Any, project: str | None = None, fmt: str = "") -> render.Plan:
    plan = render.prepare(_src(reel, project), fmt=fmt or None)
    if plan.spans[-1].end > MAX_SECONDS:
        raise ValueError(f"reel is {plan.spans[-1].end:.0f}s; the server limit is {MAX_SECONDS:.0f}s")
    return plan


def _out_name(name: str, project: str) -> str:
    """The output name (the project name when none is given), checked against OUT_NAME_RE."""
    name = name or project or ""
    if not OUT_NAME_RE.match(name):
        raise ValueError("bad name: use 1-60 chars of A-Z a-z 0-9 _ -")
    return name


# --------------------------------------------------------------------------- #
@safe
def reel_copy_lines(path: str = "", project: str = "") -> str:
    """READ-ONLY. The copy deck: every copy ID with its exact on-screen text (and spoken text if set).
    Use these IDs in shots. With project=<name> it shows the project's APPROVED copy.json and its lock status
    (and, separately, any unapproved draft). There is no way to change the deck from here except project_propose_copy +
    the user's approval."""
    if project:
        d = projmod.project_dir(project)
        state = projmod.copy_lock_error(project)
        out = [
            f"project {project!r}: approved copy.json "
            + ("is LOCKED and intact" if state is None else f"is NOT usable: {state}")
        ]
        if (d / "copy.json").is_file():
            out.append(approval.approved_listing(project))
        if (d / approval.DRAFT).is_file() and (
            not (d / "copy.json").is_file() or (d / approval.DRAFT).read_bytes() != (d / "copy.json").read_bytes()
        ):
            _, deck = approval.read_draft(project)
            out.append(
                "pending DRAFT (not approved, never rendered until project_approve_copy):\n" + approval.listing(deck)
            )
        return "\n".join(out)
    cands = [path] if path else ["inputs/brand/copy.json", "copy.json"]
    last = None
    for c in cands:
        try:
            deck = copydeck.load_copy(resolve_path(c))
            break
        except (FileNotFoundError, ValueError) as e:
            last = e
    else:
        raise ValueError(
            f"no copy deck found ({last}); pass path= of a copy.json under {funk_home()} or {funk_inputs()}, "
            f"or project=<name>"
        )
    out = [f"copy deck: {deck.path}", f"brand_name: {deck.brand_name!r}"]
    for cid, ln in deck.lines.items():
        say = f"   say: {deck.say(cid)!r}" if ln.say is not None or deck.pronounce else ""
        out.append(f"  {cid}: {json.dumps(ln.text, ensure_ascii=False)}{say}")
    return "\n".join(out)


@safe
def reel_templates() -> str:
    """Caption styles, end-card templates (with their copy slots), reveals, motions, transitions, anchors."""
    lines = [
        "caption styles: " + ", ".join(captions.list_styles()),
        "reveals: " + ", ".join(REVEALS),
        "anchors: " + ", ".join(ANCHORS),
        'caption "fly": left|right|up|down slides the whole caption in from that frame edge over "fly_seconds" (0.1-5, default 0.6) with an ease-out, then holds; the text is unchanged',
        "motions: " + ", ".join(MOTION_TYPES) + "  (parallax needs the depth model, else Ken Burns; stills only)",
        '  frame: {"type":"frame", "to":[x,y,w,h], "from":[...], "at":[t0,t1], "ease":smooth|linear|in|out|hold}'
        '  or "keys":[{"rect":[x,y,w,h], "t":0..1 | "s":seconds, "ease":...}]; rects are fractions of the '
        "SOURCE; works on images and video, crop + scale only (pixels are never altered)",
        "transitions: " + ", ".join(TRANSITIONS),
        "sources: image | video(trim, loop, speed: n or [start, end] ramp) | color(#hex) | funk2(recipe; with mask_copy_id its one text mask is that copy line, otherwise no text);"
        ' any image/video: fit cover|contain, focus [x,y] (crop centre) or "auto" (video: centre on where the clip changes), pad #hex|blur (contain / past the edge),'
        " hide [[x,y,w,h], ...] (source fractions blurred out, e.g. garbled generated lettering; listed in the text audit)",
        'durations: seconds | "auto" (voice-over length) | "beats:N" (halves ok; grid from audio.bpm, '
        'or detected in audio.music) | "bars:N" (N bars of 4 beats on the same grid)',
        'formats: ["9x16", "16x9", "1x1", "4x5", "3x4"] or {id, width, height, safe_area}; per shot '
        '"formats": {id: {motion | caption.anchor | product x/y/height | source focus/fit/pad}}; '
        "reel_render renders each as <name>-<id>.mp4",
        "safe areas: reels (9:16 UI), landscape, none",
    ]
    for t in endcard.list_templates():
        lines.append(f"end card {t!r}: slots {endcard.load_template(t)['slots']}")
    lines += themes.describe()
    lines.append(
        'theme (reel "theme": name, "theme_tone": 0-2): a designed page per image/colour shot and the end card, shapes 9:16 '
        'to 16:9; a price at the end of a line is set apart. "proof" shots take "theme_before": {"image", "tag"} and '
        '"theme_tag" (both tags are copy ids). "menu" and "event" shots take "theme_items": [copy ids] (menu up to 6 '
        'rows "name price", event up to 3 of date, time, place); "cover" takes "theme_tag" as its masthead; "collage" '
        'takes "theme_images": up to 3 more photos. "theme_style": {"background","ink" (the words),"accent": "#rrggbb", "font": '
        '"serif|sans|rounded|friendly|condensed|modern"} gives the pages the person\'s own colours and face'
    )
    return "\n".join(lines)


@safe
def reel_validate(reel: dict | str | None = None, project: str = "") -> str:
    """Check a reel (or project=<name>): schema, no literal text, copy IDs, files, caption fit, caption/product
    collisions, timing, and for projects that copy.json is the approved, locked deck. Returns errors/warnings."""
    return on_gl(lambda: _validate(_src(reel, project or None)).text())


@safe
def reel_storyboard(reel: dict | str | None = None, project: str = "", format: str = "") -> list:
    """Contact sheet: one frame per shot (at its midpoint) plus the end card, with shot id, duration and
    copy IDs printed below each frame. The fast way to iterate. Takes a reel or project=<name>; format=<id> shows
    one of the reel's formats (e.g. 16x9); format="all" puts every declared format on one sheet, a row each, so a
    crop or caption that fails in one size shows at a glance."""

    if format == ALL_FORMATS:

        def go_all():
            where = (
                (projmod.project_dir(project) / "out" / f"{project}-all-storyboard.png")
                if project
                else funk_out() / "storyboard-all.png"
            )
            img, fids = _formats_storyboard(lambda f: _plan(reel, project or None, f or ""), where)
            return img, fids, where

        img, fids, where = on_gl(go_all)
        return [f"{len(fids)} formats ({', '.join(fids)}), a row each; saved {where}", _png(img, 1400)]

    def go():
        plan = _plan(reel, project or None, format)
        tag = f"-{format}" if format else ""
        where = (
            (projmod.project_dir(project) / "out" / f"{project}{tag}-storyboard.png")
            if project
            else funk_out() / f"storyboard{tag}.png"
        )
        return _storyboard(plan, where, tile_w=270), plan, where

    img, plan, where = on_gl(go)
    return [f"{len(plan.spans)} tiles, total {plan.spans[-1].end:.2f}s; saved {where}", _png(img, 1400)]


@safe
def reel_pictures(
    reel: dict | str | None = None, project: str = "", sizes: str = "", name: str = "", themes: str = ""
) -> list:
    """Still pictures (PNG) from a themed reel: every themed shot and the end card, laid out for each size. sizes is a
    comma list of story, portrait, square, landscape or WIDTHxHEIGHT (9:16 to 16:9); empty means the four named ones.
    Writes to out/pictures/<name> (the project name when name is empty).
    To choose a theme, set themes to "all" or a comma list: instead of the pictures it draws the reel's first still
    page in each of those themes on one labelled sheet. The reel needs no theme for that; sizes then takes one size."""
    out = funk_out() / "pictures" / _out_name(name or ("" if project else "reel"), project)

    def go():
        plan = _plan(reel, project or None)
        return (
            pictures.theme_sheet(plan, out / "themes.png", themes, sizes)
            if themes
            else pictures.export(plan, out, sizes)
        )

    made = on_gl(go)
    if themes:
        sheet, left_off = made
        return [
            "\n".join([f"themes sheet: {sheet}", *(f"left off: {x}" for x in left_off)]),
            _png(PILImage.open(sheet), 1400),
        ]
    return [f"{len(made)} pictures in {out}:\n" + "\n".join(p.name for p in made), _png(PILImage.open(made[0]), 720)]


@safe
def reel_still(
    reel: dict | str | None = None, shot_id: str = "", t: float = 0.5, project: str = "", format: str = ""
) -> list:
    """One frame of a shot, t seconds into it (use shot_id 'end_card' for the end card). Takes a reel or
    project=<name>; format=<id> for one of the reel's formats."""
    if not shot_id:
        raise ValueError("shot_id is required (use 'end_card' for the end card)")

    def go():
        plan = _plan(reel, project or None, format)
        st = plan.reel.settings
        w = 540
        r = render.Renderer(
            plan.reel, plan.deck, plan.spans, width=w, height=round(w * st.height / st.width), depth_mode="cached"
        )
        try:
            return r.still(shot_id, t)
        finally:
            r.release()

    return [_png(PILImage.fromarray(on_gl(go)))]


def _render_result(outs, audit: bool) -> list:
    outs = outs if isinstance(outs, list) else [outs]
    lines: list[str] = []
    for out in outs:
        lines += [f"{k}: {v}" for k, v in out.paths.items()] + [out.report_line()]
        lines += [f"warning: {w}" for w in out.warnings]
        if audit:
            lines.append(
                f"text audit: {'OK, every drawn string matches the copy deck' if out.audit_ok else 'PROBLEMS, see text_audit.json'}"
            )
        beat = _beat_line(out)
        if beat:
            lines.append(beat)
    res: list = ["\n".join(lines)]
    for out in outs:
        if "png" in out.paths:
            res.append(_png(PILImage.open(out.paths["png"]), 720 if len(outs) > 1 else 900))
    return res


@safe
def reel_render(
    reel: dict | str | None = None,
    name: str = "",
    draft: bool = False,
    audit: bool = True,
    project: str = "",
    format: str = "",
    compare: bool = False,
) -> list:
    """Render the reel (or project=<name>) to <out>/<name>.mp4 (a project renders into its own out/ folder and
    name defaults to the project name). Use draft=true first (540 px wide, 24fps, no depth model).
    A reel with `formats` renders every format as <name>-<format>.mp4 (format=<id> renders just one).
    Also writes <name>.text_audit.json proving every drawn string equals its copy entry, and, when the reel snaps
    its cuts to beats, <name>.beat_audit.json with every cut's distance from the beat in ms.
    compare=true (with two or more formats) also writes <name>-formats.mp4: every format side by side, labelled,
    in sync, so one watch signs off every shape."""
    name = _out_name(name, project)
    out_dir = projmod.project_dir(project) / "out" if project else None

    def go():
        src = _src(reel, project or None)
        _plan(reel, project or None, format)  # validates + checks the length limit
        return render.render_formats(src, name, fmt=format or None, out_dir=out_dir, draft=draft, audit=audit)

    outs = on_gl(go)
    res = _render_result(outs, audit)
    if compare:
        from .compare import compare_outputs

        cmp = compare_outputs(outs if isinstance(outs, list) else [outs], name)
        res[0] += f"\nformats: {cmp}" if cmp else "\nformats: nothing to compare (fewer than two formats rendered)"
    return res


def _vary_arg(vary: dict | str) -> dict:
    if isinstance(vary, str):
        try:
            vary = json.loads(vary) if vary.strip() else None
        except json.JSONDecodeError as e:
            raise ValueError(f"vary is not valid JSON: {e}") from e
    if not isinstance(vary, dict) or not vary:
        raise ValueError('vary must be a JSON object like {"brand.palette": ["#111111,#222222", ...]}')
    return vary


@safe
def reel_variants(
    reel: dict | str | None = None,
    vary: dict | str = "",
    name: str = "",
    draft: bool = True,
    sheet: bool = False,
    sheet_video: bool = False,
    project: str = "",
) -> dict:
    """Render several variants of one reel, one per position in ``vary`` (a JSON object, or its text), e.g.
    {"shots.s1.source": ["clips/a.mp4", "clips/b.mp4"], "brand.palette": ["#f6f7f4,#0f7c6e", "#0f1216,#4fd1b9"]}.
    All lists must be the same length (at most 12 variants). Every variant is validated before any render, then
    rendered and text-audited against the approved copy into <out>/<name>-variants/. sheet=true also builds
    contact_sheet.png, one numbered cell per variant's opening. Returns the manifest (variants.json)."""
    name = _out_name(name, project)
    vary_map = _vary_arg(vary)
    out_dir = projmod.project_dir(project) / "out" if project else None

    def go():
        src = _src(reel, project or None)
        base = None
        if isinstance(src, str):
            base = Path(src).parent
            src = json.loads(Path(src).read_text(encoding="utf-8-sig"))
        return variants_render.render_variants(
            src,
            vary_map,
            name,
            base_dir=base,
            out_dir=out_dir,
            draft=draft,
            audit=True,
            sheet=sheet or sheet_video,
            sheet_video=sheet_video,
        )

    return on_gl(go)


# --------------------------------------------------------------------------- #
# Copy: draft -> approve -> lock  (the only way text gets into a project's copy.json)
# --------------------------------------------------------------------------- #
@safe
def project_propose_copy(
    project: str, lines: dict, pronounce: dict | None = None, brand_name: str | None = None
) -> str:
    """Write a DRAFT of the ad copy: lines = {id: {"text": "...", "say": "optional spoken form"}} (id like hook,
    body1, end_head, url; text <= 90 chars, written in the final case, drawn EXACTLY as typed). Nothing here can
    reach the screen or the voice-over until the user approves it. The result is a numbered, exact listing:
    show it to the user VERBATIM and ask for approval, then call project_approve_copy with the draft_sha256 it gives."""
    res = approval.propose_copy(project, lines, pronounce, brand_name)
    return approval.propose_text(res, project)


def _client_elicits(ctx: Any) -> bool:
    try:
        from mcp import types

        return bool(
            ctx.session.check_client_capability(types.ClientCapabilities(elicitation=types.ElicitationCapability()))
        )
    except Exception:  # noqa: BLE001
        return False


class CopyApproval(BaseModel):
    decision: Literal["approve", "reject"] = Field(description="Approve exactly this copy, or reject it")


def _elicit_unsupported(e: BaseException) -> bool:
    code = getattr(getattr(e, "error", None), "code", None)
    return code == -32601 or type(e).__name__ in ("NoBackChannelError",)


@safe_async
async def project_approve_copy(
    project: str, draft_sha256: str, ctx: Context, user_confirmed_in_chat: bool = False
) -> str:
    """Approve the current draft copy and lock it as the project's copy.json. draft_sha256 must be the hash from
    the LATEST project_propose_copy (a stale hash is rejected). The user is asked to approve the exact listing in their
    client (a click you cannot make for them). Only if their client cannot show that prompt, pass
    user_confirmed_in_chat=true: only set this after the user explicitly approved the exact listing in this
    conversation. Never set it otherwise, and it never overrides a user's rejection."""
    lst, sha = approval.prepare_approval(project, draft_sha256)
    method = None
    if _client_elicits(ctx):
        msg = (
            f"Approve this exact copy for project {project!r}? Only approved lines can appear on screen or in the "
            f"voice-over.\n\n{lst}"
        )
        try:
            res = await ctx.elicit(message=msg, schema=CopyApproval)
        except Exception as e:  # noqa: BLE001
            if not _elicit_unsupported(e):
                return f"NOT approved: the approval prompt failed ({type(e).__name__}: {e}). Nothing was changed."
        else:
            if res.action != "accept" or getattr(res.data, "decision", None) != "approve":
                return (
                    "NOT approved: the user rejected or dismissed the listing. Ask what to change, call "
                    "project_propose_copy with the revised lines and show the new listing."
                )
            method = "elicitation"
    if method is None:
        if not user_confirmed_in_chat:
            return (
                "NOT approved: this client cannot show an approval prompt, so the user must approve in chat. "
                "Show the listing below to the user verbatim and ask them to approve it. Only after they "
                "explicitly approve exactly these lines, call project_approve_copy again with the same draft_sha256 and "
                "user_confirmed_in_chat=true.\n\n" + lst
            )
        method = "chat"
    out = approval.approve(project, sha, method)
    return (
        f"APPROVED ({method}): {out['lines']} line(s) written to copy.json and locked "
        f"(sha256 {out['copy_lock'][:12]}...). Any later change to copy.json invalidates the lock."
    )


@safe
def project_copy_diff(project: str) -> str:
    """Line-by-line difference between the pending draft and the approved copy.json."""
    return approval.copy_diff(project)


# --------------------------------------------------------------------------- #
# Projects: drop files in, get an ad
# --------------------------------------------------------------------------- #
@safe
def project_new(name: str) -> str:
    """Start a project (a folder under projects/ with product/, brand/, shots/, clips/, music/). Then ask the user
    to drop their files in the inbox folder (or tell you a folder path) and call project_ingest."""
    meta = projmod.new_project(name)
    slug = meta["slug"]
    return (
        f"project {slug!r} created at {projmod.project_dir(slug)}\n"
        f"inbox (the user drops product photo, logo, music, clips and scene images here): {projmod.inbox_dir()}\n"
        f"next: when the files are in, call project_ingest(project={slug!r}); the user may also name any other folder."
    )


@safe
def project_list() -> str:
    """List projects with their status (new, ingested, branded, copy-drafted, copy-approved, reel-built, rendered)."""
    ps = projmod.list_projects()
    if not ps:
        return f"no projects yet; call new_project. inbox: {projmod.inbox_dir()}"
    return (
        "\n".join(
            f"{p['slug']}: {p['status']}; product {'yes' if p['has_product'] else 'no'}, copy "
            f"{'approved' if p['copy_approved'] else 'not approved'}, {p['shots']} shots, {p['clips']} clips, "
            f"{p['music']} music"
            for p in ps
        )
        + f"\ninbox: {projmod.inbox_dir()}"
    )


@safe
def project_ingest(project: str, source: str = "", move: bool = True) -> list:
    """Classify and file what the user dropped: audio -> music/, video -> clips/, fonts and logos -> brand/, the
    product photo -> product/ (with an alpha cut-out and a quality score), other images -> shots/. source defaults
    to the inbox folder (files are moved); any other folder or file path the user names is only COPIED. Returns a
    manifest and a contact sheet. If the product is ambiguous it returns candidates: ask the user, then call
    project_set_product."""
    res = ingestmod.ingest(project, source or None, move)
    out: list = [res.text()]
    if res.contact_sheet:
        out.append(_png(PILImage.open(res.contact_sheet), 1200))
    return out


@safe
def project_set_product(project: str, file: str) -> str:
    """Choose which image is the product (a file name from the ingest candidates, or a project-relative path such
    as shots/x.jpg). Rebuilds product/product.png (real alpha kept, else a cut-out) and reports the cut-out quality."""
    pr = ingestmod.set_product(project, file)
    q = pr["cutout"]
    msg = (
        f"product set to {pr['file']} (original {pr['original']}); cut-out score {q['score']} "
        f"[{'OK' if q['ok'] else 'POOR'}], touches edge: {q['touches_edge']}, holes: {q['holes']}"
    )
    return msg + "".join(f"\n  problem: {p}" for p in q["problems"]) + (f"\n  {q['advice']}" if q.get("advice") else "")


@safe
def project_brand(project: str) -> list:
    """Derive the brand from the product cut-out and logo: primary (most saturated colour), secondary (darkest),
    text colour (white or #111111, WCAG contrast >= 4.5) and fonts (the user's, else the bundled ones). Returns a
    swatch image. Override any value with project_set_brand."""
    b = brandmod.brand_from_assets(project)
    return [brandmod.brand_text(b), _png(PILImage.open(b["swatch"]), 900)]


@safe
def project_set_brand(
    project: str,
    primary: str | None = None,
    secondary: str | None = None,
    text: str | None = None,
    font_caption: str | None = None,
    font_display: str | None = None,
    font_fallback: str | None = None,
) -> list:
    """Override brand values: colours as #rrggbb; fonts as paths to .ttf/.otf inside the project or the bundled fonts/,
    or as Google Fonts names ('Rubik:800', 'Secular One', 'Exo 2:700:italic'), fetched once and cached.
    font_fallback draws any caption the main fonts have no glyphs for (default: bundled Rubik Bold, which covers
    Latin, Hebrew and Cyrillic). Text a font cannot draw is an error naming the characters, never empty boxes."""
    b = brandmod.set_brand(project, primary, secondary, text, font_caption, font_display, font_fallback)
    return [brandmod.brand_text(b), _png(PILImage.open(b["swatch"]), 900)]


@safe
def project_auto_reel(
    project: str,
    length_s: float = 20.0,
    style: CaptionStyle = "red-box",
    pace: Pace = "fast",
    cta_ids: list[str] | None = None,
    music: str | None = None,
    clip_share: float | None = None,
    product_every: int = 2,
    formats: list[str] | None = None,
    bpm: float | None = None,
    theme: ThemeName = "",
) -> list:
    """Build a FIRST DRAFT <project>.reel.json from the ingested assets and the APPROVED copy (it refuses an
    unapproved or modified copy.json): hook first, body lines, a branded end card (lines named end_* plus url),
    caption anchors that avoid the product, funk2 brand-colour filler when there are fewer than 4 visuals.
    clip_share: fraction of shots that are video clips (default: follows the assets, e.g. mostly screen
    recordings -> mostly clips). product_every: product in every Nth shot (0 = only on the end card).
    formats: e.g. ["9x16", "16x9"] to render both from one edit. bpm: fixed beat grid for the cuts.
    theme: a designed page per still and end card
    (reel_templates says what each is for; 9:16 only), with the theme's transitions and, when the project has no
    music, one of its songs.
    For a brief with exact timings, framing or push-ins, edit the returned JSON (or write the shot list) and
    check it with reel_validate. Returns the reel JSON, the validate report and a storyboard."""

    def go():
        res = autoreel.auto_reel(
            project,
            length_s,
            style,
            pace,
            cta_ids,
            music,
            clip_share=clip_share,
            product_every=product_every,
            formats=formats,
            bpm=bpm,
            theme=theme,
        )
        plan = render.prepare(str(res.path))
        res.storyboard = projmod.project_dir(project) / "out" / f"{project}-storyboard.png"
        img = _storyboard(plan, res.storyboard, tile_w=270)
        return res, img

    res, img = on_gl(go)
    return [res.text() + "\n\nreel JSON:\n" + json.dumps(res.reel, indent=2), _png(img, 1400)]


@safe
def project_render(project: str, draft: bool = True, format: str = "") -> list:
    """Render the project's reel into projects/<project>/out/ (draft=true: 540 px wide, 24 fps, quick). The text
    audit proves every drawn string equals the approved copy. Look at the poster, then render again with
    draft=false. A reel with `formats` renders each one (<project>-<format>.mp4); format=<id> renders one."""
    name = f"{project}-draft" if draft else project
    src = _src(None, project)  # fails early when the project has no reel yet

    def go():
        _plan(None, project, format)
        return render.render_formats(
            src, name, fmt=format or None, out_dir=projmod.project_dir(project) / "out", draft=draft, audit=True
        )

    out = on_gl(go)
    projmod.advance_status(project, "rendered")
    return _render_result(out, True)


@safe
def reel_timeline(reel: str = "", project: str = "", action: TimelineAction = "open") -> str:
    """A timeline page for a *.reel.json that the user and you both edit. action="open" starts it (if needed) and
    returns the local URL to give the user: shots as blocks they drag to reorder, drag the edge to change length,
    set in/out points, captions and voice lines, render a draft; saving validates first, keeps a .bak and logs the
    edit. action="changes" returns that log in plain words (theirs and any made to the file outside the page), plus
    the current shot order: read it before you change a reel the user has been editing. Your own edits to the
    file show up on their page within seconds."""
    from funkbox.reel import editor

    src = _src(reel or None, project or None)
    if not isinstance(src, str):
        raise ValueError("the timeline edits a reel file: give its path (or project=<name>)")
    if action == "changes":
        return editor.changes_text(src)
    if action != "open":
        raise ValueError("action is open or changes")
    ed = editor.open_editor(src, run_gl=on_gl)
    return (
        f"timeline for {ed.path.name}: {ed.url}\n(open it on this computer; edits are saved to the reel file "
        f"and logged in {ed.log_path.name})\n\n" + editor.changes_text(src, last=5)
    )


#: every tool of the two areas; the copy lock test checks this list: no tool but project_approve_copy writes copy.json
TOOLS = [
    reel_copy_lines,
    reel_templates,
    reel_validate,
    reel_storyboard,
    reel_still,
    reel_pictures,
    reel_render,
    reel_variants,
    reel_timeline,
    project_new,
    project_list,
    project_ingest,
    project_set_product,
    project_brand,
    project_set_brand,
    project_propose_copy,
    project_approve_copy,
    project_copy_diff,
    project_auto_reel,
    project_render,
]


def register(server) -> None:
    projmod.ensure_inbox()
    for fn in TOOLS:
        server.tool(name=fn.__name__)(fn)
