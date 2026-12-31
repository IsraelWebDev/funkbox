"""Whole-reel validation: schema, copy deck IDs, files, templates, caption fit, timing."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from funkbox.config import resolve_path
from funkbox.video import smooth

from . import callouts, collision, copydeck, project, timeline
from . import grid as grid_mod
from .copydeck import CopyDeck
from .schema import Reel, ReelError, format_ids, materialize, parse_reel
from .themes import themed


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=dict)
    reel: Reel | None = None
    deck: CopyDeck | None = None
    spans: list[timeline.ShotSpan] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def text(self) -> str:
        head = "OK" if self.ok else f"{len(self.errors)} error(s)"
        out = [head]
        out += [f"  error: {e}" for e in self.errors]
        out += [f"  warning: {w}" for w in self.warnings]
        for sid, f in self.info.get("auto_focus", {}).items():
            out.append(f'  focus "auto": shot {sid} crops around {list(f)} (pin it with "focus": {list(f)})')
        if self.info.get("summary"):
            out.append("  " + self.info["summary"])
        return "\n".join(out)


def load_raw(src: dict | str | Path, base_dir: str | Path | None = None) -> tuple[dict, str | None]:
    """The reel's JSON object and the folder its paths resolve against."""
    if isinstance(src, (str, Path)):
        p = resolve_path(src, base_dir)
        return json.loads(p.read_text(encoding="utf-8-sig")), str(p.parent)
    return src, (str(base_dir) if base_dir else None)


def load_reel(src: dict | str | Path, base_dir: str | Path | None = None, fmt: str | None = None) -> Reel:
    """Parse a reel from a dict or a *.reel.json path (paths then resolve against its folder). ``fmt`` picks one
    of the reel's ``formats`` (its size, safe area and per-shot overrides)."""
    raw, bd = load_raw(src, base_dir)
    if fmt:
        if not isinstance(raw, dict):
            raise ReelError(["reel: must be a JSON object"])
        reel = parse_reel(materialize(raw, fmt), bd)
        reel.format_id = fmt
        return reel
    return parse_reel(raw, bd)


def formats_of(src: dict | str | Path | Reel, base_dir: str | Path | None = None) -> list[str]:
    """Format ids a reel declares ([] = it renders only at settings.width x settings.height)."""
    if isinstance(src, Reel):
        return [f.id for f in src.formats]
    try:
        return format_ids(load_raw(src, base_dir)[0])
    except (ValueError, OSError):
        return []


def _res(path: str, reel: Reel) -> Path:
    return resolve_path(path, reel.base_dir)


class CopyLockError(ValueError):
    """The reel's copy deck is not the approved, locked one of its project."""


def load_deck(reel: Reel) -> CopyDeck:
    """The reel's copy deck, read once and checked against its project's copy lock (as validation does).
    Raises CopyLockError when the project's lock refuses the deck."""
    cp = _res(reel.copy, reel)
    data = cp.read_bytes()  # ONE read: the bytes that are hash-checked are the bytes that are parsed
    # v3.1: inside a project only the approved, locked copy.json may be the deck (see project.check_reel_copy)
    lock = project.check_reel_copy(cp, reel.base_dir, data)
    if lock:
        raise CopyLockError(lock)
    return copydeck.parse_copy(json.loads(data.decode("utf-8-sig")), str(cp))


def validate(
    src: dict | str | Path | Reel,
    base_dir: str | Path | None = None,
    *,
    vo_durations: dict[str, float] | None = None,
    beats: list[float] | None = None,
    deep: bool = True,
    fmt: str | None = None,
) -> Report:
    """Validate a reel. Without ``fmt``, a reel with ``formats`` is also checked in every format (caption fit,
    framing and the end card depend on the frame size); those problems are prefixed with ``[format]``."""
    rep = _validate_one(src, base_dir, vo_durations=vo_durations, beats=beats, deep=deep, fmt=fmt)
    if fmt is None and rep.reel is not None and rep.reel.formats and not isinstance(src, Reel):
        for f in rep.reel.formats:
            sub = _validate_one(src, base_dir, vo_durations=vo_durations, beats=beats, deep=deep, fmt=f.id)
            rep.errors += [f"[{f.id}] {e}" for e in sub.errors if e not in rep.errors]
            rep.warnings += [f"[{f.id}] {w}" for w in sub.warnings if w not in rep.warnings]
        rep.info["formats"] = [f"{f.id} {f.width}x{f.height}" for f in rep.reel.formats]
        if rep.info.get("summary"):
            rep.info["summary"] += "; formats " + ", ".join(rep.info["formats"])
    return rep


def _validate_one(src, base_dir, *, vo_durations, beats, deep: bool, fmt: str | None) -> Report:
    rep = Report()
    try:
        reel = src if isinstance(src, Reel) else load_reel(src, base_dir, fmt)
    except ReelError as e:
        rep.errors += e.errors
        return rep
    except (ValueError, OSError) as e:
        rep.errors.append(f"cannot read reel: {e}")
        return rep
    rep.reel = reel
    rep.warnings += reel.warnings
    found = {sh.id: sh.source.focus for sh in reel.shots if sh.source.focus_auto and sh.source.focus}
    if found:
        rep.info["auto_focus"] = found
    try:
        rep.deck = load_deck(reel)
    except CopyLockError as e:
        rep.errors.append(str(e))
        return rep
    except (ReelError, ValueError, OSError) as e:
        rep.errors += e.errors if isinstance(e, ReelError) else [f"copy deck {reel.copy!r}: {e}"]
        return rep
    rep.errors += copydeck.check(reel, rep.deck)
    _check_guards(reel, rep)
    if deep:
        _check_files(reel, rep)
        _check_templates_and_fit(reel, rep)
    _check_timeline(reel, rep, vo_durations, beats)
    _check_windows(reel, rep)
    _check_countdowns(reel, rep, beats)
    _check_callout_lines(reel, rep, beats)
    if deep:
        _check_grid(reel, rep, beats)
        _check_grid_geometry(reel, rep)
    if deep and rep.ok:
        _check_grid_label_crops(reel, rep)
        _check_framing(reel, rep)
        _check_reveal_timing(reel, rep)
    return rep


def _check_guards(reel: Reel, rep: Report) -> None:
    """Spec 3.2 (forbidden strings in copy) and 3.3 (the project's intake omit list, enforced on every shot)."""
    from . import guard

    try:
        rep.errors += guard.pii_errors(rep.deck, guard.load_pii(reel.base_dir))
        intake = guard.load_intake(guard.project_dir_of(reel.base_dir))
    except guard.GuardError as e:
        rep.errors.append(str(e))
        return
    rep.errors += guard.omit_errors(reel, rep.deck, intake)


def _check_files(reel: Reel, rep: Report) -> None:
    def need(what: str, p: str | None) -> None:
        if not p:
            return
        try:
            _res(p, reel)
        except (ValueError, FileNotFoundError) as e:
            rep.errors.append(f"{what}: {e}")

    def need_font(what: str, spec: str | None) -> None:
        if not spec:
            return
        from .. import fonts as fontsmod

        try:
            fontsmod.resolve(spec, reel.base_dir)
        except (ValueError, FileNotFoundError, OSError) as e:  # FontError is a ValueError
            rep.errors.append(f"{what}: {e}")

    need_font("brand.font_caption", reel.brand.font_caption)
    need_font("brand.font_display", reel.brand.font_display)
    need_font("brand.font_fallback", reel.brand.font_fallback)
    need("brand.logo", reel.brand.logo)
    need("audio.music", reel.audio.music)
    for i, sh in enumerate(reel.shots):
        w = f"shots[{i}] ({sh.id})"
        if sh.source.grid is not None:
            for j, cell in enumerate(sh.source.grid.cells):
                need(f"{w}.source.grid.cells[{j}].video", cell.video)
                need(f"{w}.source.grid.cells[{j}].image", cell.image)
        elif sh.source.kind != "color":
            need(f"{w}.source.{sh.source.kind}", sh.source.value)
        if sh.source.kind == "funk2":
            _check_funk2_text(reel, sh.source.value, w, rep)
            _check_funk2_mask(reel, sh.source.value, sh.source.mask_copy_id, w, rep)
        if sh.product:
            need(f"{w}.product.image", sh.product.image)
        if sh.before:
            need(f"{w}.theme_before.image", sh.before.image)
        for n, image in enumerate(sh.more):
            need(f"{w}.theme_images[{n}]", image)
    if reel.end_card and reel.end_card.product:
        need("end_card.product", reel.end_card.product)


def _check_funk2_text(reel: Reel, path: str, where: str, rep: Report) -> None:
    """A funk2 recipe must not draw text: text reaches pixels only through the copy deck."""
    try:
        d = json.loads(_res(path, reel).read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return  # missing file is reported by need()
    t = d.get("text") if isinstance(d, dict) else None
    if (isinstance(t, dict) and t.get("text")) or (isinstance(t, str) and t):
        rep.errors.append(
            f"{where}.source.funk2: recipe {path!r} draws text; remove its `text` block "
            f"(on-screen text comes only from the copy deck)"
        )
    layers = d.get("layers") if isinstance(d, dict) else None
    chans = [c for lay in layers or [] if isinstance(lay, dict) for c in lay.get("channels") or []]
    if any(isinstance(c, dict) for c in chans):
        rep.errors.append(
            f"{where}.source.funk2: recipe {path!r} draws text through a shader channel; use a text mask with "
            f"mask_copy_id (on-screen text comes only from the copy deck)"
        )


def _check_funk2_mask(reel: Reel, path: str, copy_id: str | None, where: str, rep: Report) -> None:
    """With mask_copy_id the recipe needs exactly one text-masked layer, and that mask carries no text of its own:
    the copy line supplies it, so the text audit and the copy lock cover it."""
    if copy_id is None:
        return
    try:
        d = json.loads(_res(path, reel).read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return  # missing file is reported by need()
    layers = d.get("layers", []) if isinstance(d, dict) else []
    masked = [lay for lay in layers if isinstance(lay, dict) and isinstance(lay.get("mask"), dict)]
    if len(masked) != 1:
        rep.errors.append(
            f"{where}.source.mask_copy_id: recipe {path!r} needs exactly one text-masked layer (found {len(masked)})"
        )
    elif str(masked[0]["mask"].get("text", "")).strip():
        rep.errors.append(
            f"{where}.source.mask_copy_id: recipe {path!r} sets its own mask text; remove it, the copy line "
            f"{copy_id!r} supplies the text"
        )


def _fonts(reel: Reel):
    """The brand's fonts, or None when one cannot be read: _check_files reports which."""
    from . import captions

    try:
        return captions.fonts_for(reel.brand, reel.base_dir)
    except (ValueError, OSError):
        return None


def _layout(reel: Reel, fonts, copy_id: str, text: str, style, anchor: str):
    """``text`` laid out as the renderer does it: on the reel's frame, inside its safe area."""
    from . import captions

    st = reel.settings
    return captions.layout_block(
        copy_id, text, style, fonts, reel.brand, st.width, st.height, anchor=anchor, safe_area=st.safe_area
    )


def _check_templates_and_fit(reel: Reel, rep: Report) -> None:
    """Caption styles exist, text fits at >= 0.032 x height (errors name the copy id), end-card slots."""
    from . import captions, endcard

    errs_before = len(rep.errors)
    fonts = _fonts(reel)
    if fonts is None:
        return
    assert rep.deck is not None
    _check_captions(reel, rep, fonts)
    _check_callout_labels(reel, rep, fonts)
    _check_hook(reel, rep, fonts)
    _check_grid_labels(reel, rep, fonts)
    _check_product_overlap(reel, rep, fonts)
    if reel.theme:
        _check_theme_fit(reel, rep, fonts, errs_before)
        return
    rep.errors += endcard.check(reel)
    if (
        reel.end_card
        and len(rep.errors) == errs_before
        and all(c in rep.deck.lines for c in reel.end_card.copy.values())
    ):
        try:
            endcard.EndCardRenderer(
                reel, rep.deck, reel.settings.width, reel.settings.height, fonts, lambda p: _res(p, reel)
            )
        except (captions.CaptionFitError, ValueError, OSError) as e:
            rep.errors.append(f"end_card: {e}")


def _check_theme_fit(reel: Reel, rep: Report, fonts, errs_before: int) -> None:
    """Every themed page composes: its photos open and its words fit. Skipped while something is already wrong."""
    from . import themes

    if len(rep.errors) != errs_before or any(c not in rep.deck.lines for _, c in copydeck.used_ids(reel)):
        return
    size = themes.page_size(reel.settings.width, reel.settings.height)
    for i, sh in enumerate(reel.shots):
        if not themes.themed(reel, sh):
            continue
        try:
            themes.shot_page(reel, sh, rep.deck, fonts, lambda p: _res(p, reel), size)
        except (ValueError, OSError) as e:  # CaptionFitError and GlyphError are ValueErrors
            rep.errors.append(f"shots[{i}] ({sh.id}).theme: {e}")
    if reel.end_card:
        try:
            themes.closing_page(reel, rep.deck, fonts, size)
        except (ValueError, OSError) as e:
            rep.errors.append(f"end_card: {e}")


def _check_captions(reel: Reel, rep: Report, fonts) -> None:
    from . import captions
    from .. import fonts as fontsmod

    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        c = sh.caption
        if c is None or c.copy_id not in rep.deck.lines or themed(reel, sh):
            continue
        err = captions.check_caption(
            c.copy_id, rep.deck.text(c.copy_id), c.style, c.anchor, fonts, reel.brand, W, H, reel.settings.safe_area
        )
        if err:
            rep.errors.append(f"shots[{i}] ({sh.id}).caption: {err}")
        used = captions.fallback_chars(fonts, "caption", rep.deck.text(c.copy_id))
        if used:
            rep.warnings.append(
                f"shots[{i}] ({sh.id}).caption: copy {c.copy_id!r} draws {fontsmod.describe(used)} in the fallback "
                f"font {fonts.fallback.name} (the caption font {fonts.caption.name} has no glyph for them)"
            )


def _check_callout_labels(reel: Reel, rep: Report, fonts) -> None:
    """Callout labels: copy in the deck, fits, inside the safe area."""
    from . import captions

    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        for j, co in enumerate(sh.callouts):
            where = f"shots[{i}] ({sh.id}).callouts[{j}]"
            if co.copy_id not in rep.deck.lines:
                rep.errors.append(f"{where}: copy {co.copy_id!r} is not in the deck")
                continue
            try:
                captions.load_style(co.style)
            except ValueError as e:
                rep.errors.append(f"{where}: {e}")
                continue
            err = captions.check_caption(
                co.copy_id,
                rep.deck.text(co.copy_id),
                co.style,
                "center",
                fonts,
                reel.brand,
                W,
                H,
                reel.settings.safe_area,
            )
            if err:
                rep.errors.append(f"{where}: {err}")
                continue
            lay = _layout(reel, fonts, co.copy_id, rep.deck.text(co.copy_id), captions.load_style(co.style), "center")
            _, inside = captions.place_callout(lay, co.at, W, H, reel.settings.safe_area)
            if not inside:
                rep.errors.append(
                    f"{where}: the label leaves the safe area at this anchor; move `at` towards the middle"
                )


def _check_hook(reel: Reel, rep: Report, fonts) -> None:
    """The hook title is shot 1's caption, large and boxed: it must fit this format."""
    from . import captions

    if not reel.hook:
        return
    c0 = reel.shots[0].caption
    d0, target = reel.shots[0].duration, reel.shot_target_s
    if (isinstance(d0, float) and d0 < captions.HOOK_SECONDS) or (
        d0 == "auto" and target is not None and target < captions.HOOK_SECONDS
    ):
        rep.errors.append(
            f"shots[0] ({reel.shots[0].id}).duration: the hook needs at least {captions.HOOK_SECONDS} s on shot 1"
        )
    if c0 is None or c0.copy_id not in rep.deck.lines:
        rep.errors.append("hook: true needs a caption with a copy line on shots[0]; its text is the hook title")
        return
    try:
        style = captions.hook_style(captions.load_style(c0.style))
        _layout(reel, fonts, c0.copy_id, rep.deck.text(c0.copy_id), style, "center")
    except (captions.CaptionFitError, ValueError) as e:
        rep.errors.append(f"shots[0] ({reel.shots[0].id}).hook: {e}")


def _check_grid_labels(reel: Reel, rep: Report, fonts) -> None:
    """Grid labels: the same fit check, on the cell."""
    from . import captions

    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        g = sh.source.grid
        if g is None:
            continue
        if grid_mod.geometry_error(g.cols, g.rows, g.gap, W, H):
            continue  # reported by _check_grid_geometry
        rects = grid_mod.cell_rects(g.cols, g.rows, g.gap, W, H)
        for j, (cell, rect) in enumerate(zip(g.cells, rects)):
            if cell.label and cell.label not in rep.deck.lines:
                continue
            lab = grid_mod.label_for(cell, j, rep.deck.text)
            if lab is None:
                continue
            where = f"shots[{i}] ({sh.id}).source.grid.cells[{j}].label"
            try:
                grid_mod.layout_label(
                    lab[0],
                    lab[1],
                    cell.label_style,
                    fonts,
                    reel.brand,
                    rect,
                    W,
                    H,
                    reel.settings.safe_area,
                )
            except (captions.CaptionFitError, ValueError) as e:  # GlyphError is a ValueError
                rep.errors.append(
                    f"{where}: " + (f"copy {lab[0]!r}: {e}" if isinstance(e, captions.GlyphError) else str(e))
                )


def _check_product_overlap(reel: Reel, rep: Report, fonts) -> None:
    """The caption/product collision rule (v3.1)."""
    from . import captions

    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        c = sh.caption
        if c is None or sh.product is None or c.copy_id not in rep.deck.lines:
            continue
        try:
            # no frame here: "auto" is checked as "bottom" (the render may pick another anchor from the frame)
            anchor = "bottom" if c.anchor == "auto" else c.anchor
            lay = _layout(reel, fonts, c.copy_id, rep.deck.text(c.copy_id), captions.load_style(c.style), anchor)
            asp = collision.image_aspect(_res(sh.product.image, reel))
        except (captions.CaptionFitError, ValueError, OSError):
            continue  # reported elsewhere
        pb = collision.product_box(sh.product.x, sh.product.y, sh.product.height, asp, W, H)
        ov = collision.overlap_fraction(collision.caption_box(lay), pb)
        if ov > collision.MAX_OVERLAP + 1e-9:
            rep.errors.append(
                f"shots[{i}] ({sh.id}): caption {c.copy_id!r} overlaps the product by {ov:.0%} of the "
                f"caption area (limit {collision.MAX_OVERLAP:.0%}); move the caption anchor "
                f"(top/bottom), or move/shrink the product"
            )


def _check_timeline(reel: Reel, rep: Report, vo: dict[str, float] | None, beats: list[float] | None) -> None:
    try:
        try:
            from . import audio
        except ImportError:  # audio module optional until R6
            audio = None
        if audio is not None:
            if vo is None and reel.audio.voiceover:
                vo = audio.vo_durations(reel, rep.deck)
            if beats is None and (reel.audio.music or reel.audio.bpm):
                beats = audio.beat_grid_for(reel)
        rep.spans = timeline.build_timeline(reel, vo or {}, beats)
    except timeline.TimelineError as e:
        rep.errors.append(str(e))
        return
    except (ValueError, OSError, RuntimeError) as e:
        rep.errors.append(f"timeline: {e}")
        return
    rep.warnings += timeline.warnings(rep.spans)
    total = timeline.total_seconds(rep.spans)
    rep.info.update(total_seconds=total, shots=len(reel.shots), summary=f"{len(reel.shots)} shots, {total:.2f}s total")


def _beat_period(reel: Reel, beats: list[float] | None) -> float | None:
    """Seconds per beat of ``beats``, or of the reel's own grid when none is given. None without a grid; raises
    when the reel names one that cannot be read."""
    if beats is None and (reel.audio.music or reel.audio.bpm):
        from . import audio

        beats = audio.beat_grid_for(reel)
    return timeline.beat_period(beats) if beats and len(beats) >= 2 else None


def _shot_span(rep: Report, i: int) -> timeline.ShotSpan | None:
    """The timeline span of shot ``i``, or None when the timeline could not be built."""
    return next((s for s in rep.spans if s.kind == "shot" and s.index == i), None)


def _window_error(where: str, start: float, end: float | None, duration: float) -> str | None:
    """A callout or annotation window must start before its shot ends, and end no later than the shot."""
    if start >= duration:
        return f"{where}: starts at {start}s, at or after the shot ({duration:.2f}s)"
    if end is not None and end > duration:
        return f"{where}: ends at {end}s, after the shot ({duration:.2f}s)"
    return None


def _check_windows(reel: Reel, rep: Report) -> None:
    """Callout and annotation windows against each shot's resolved length. ``auto`` and ``beats:N`` shots only have a
    length once the timeline is built, so this runs after it."""
    for i, sh in enumerate(reel.shots):
        sp = _shot_span(rep, i)
        if sp is None:
            continue
        for kind, items in (("callouts", sh.callouts), ("annotations", sh.annotations)):
            for j, it in enumerate(items):
                err = _window_error(f"shots[{i}] ({sh.id}).{kind}[{j}]", it.start, it.end, sp.duration)
                if err:
                    rep.errors.append(err)


def _check_countdowns(reel: Reel, rep: Report, beats: list[float] | None) -> None:
    """Every number of a countdown must start before its shot ends, and must fit on screen. A number that never
    appears would be a silent hole in the count."""
    shots = [(i, sh) for i, sh in enumerate(reel.shots) if sh.countdown is not None]
    if not shots:
        return
    period = None
    try:
        period = _beat_period(reel, beats)
    except Exception as e:  # noqa: BLE001 - reported below if a countdown needs the grid
        rep.warnings.append(f"countdown: no beat grid ({e})")
    from . import captions

    fonts = _fonts(reel)
    for i, sh in shots:
        where = f"shots[{i}] ({sh.id}).countdown"
        cd = sh.countdown
        try:
            step = timeline.countdown_step(cd, period)
            style = captions.load_style(cd.style)
            widest = max((str(v) for v in cd.values), key=len)
            if fonts is not None:
                _layout(reel, fonts, "countdown", widest, style, "center")
        except (ValueError, timeline.TimelineError) as e:
            rep.errors.append(f"{where}: {e}")
            continue
        sp = _shot_span(rep, i)
        last = (len(cd.values) - 1) * step
        if sp is not None and last > sp.duration - 1.0 / reel.settings.fps:
            rep.errors.append(
                f"{where}: {len(cd.values)} numbers at {step:.2f}s each do not fit the shot ({sp.duration:.2f}s); "
                f"the last would start at {last:.2f}s"
            )


def _check_callout_lines(reel: Reel, rep: Report, beats: list[float] | None) -> None:
    """A leader line that repeats: ``beats:N`` needs a beat grid, and the path must fit inside its repeat."""
    lines = [
        (f"shots[{i}] ({sh.id}).callouts[{j}].line_every", co)
        for i, sh in enumerate(reel.shots)
        for j, co in enumerate(sh.callouts)
        if co.line_every is not None
    ]
    period = None
    if any(isinstance(co.line_every, str) for _, co in lines):
        try:
            period = _beat_period(reel, beats)
        except Exception as e:  # a broken beat grid: the line cannot be placed
            rep.errors.append(f"{lines[0][0]}: no beat grid ({e})")
            return
    for where, co in lines:
        try:
            callouts.repeat_seconds(co, period)
        except ValueError as e:
            rep.errors.append(f"{where}: {e}")


def _check_grid(reel: Reel, rep: Report, beats: list[float] | None) -> None:
    """A grid's ``beats:N`` stagger needs a beat grid; a cell that cannot finish arriving before its
    shot ends is an error (it is never drawn, or cut mid-fade, and its label is never audited)."""
    shots = [(i, sh) for i, sh in enumerate(reel.shots) if sh.source.grid is not None]
    if not shots:
        return
    period = None
    try:
        period = _beat_period(reel, beats)
    except (ImportError, ValueError, OSError, RuntimeError, timeline.TimelineError):
        period = None  # the timeline check reports a broken beat grid
    for i, sh in shots:
        g = sh.source.grid
        assert g is not None
        try:
            stagger = grid_mod.stagger_seconds(g, period)
        except ValueError as e:
            if not (reel.audio.music or reel.audio.bpm):  # with music or bpm set, the timeline check has the cause
                rep.errors.append(f"shots[{i}] ({sh.id}).source.grid.stagger: {e}")
            continue
        sp = _shot_span(rep, i)
        if g.reveal != "sequence" or sp is None:
            continue
        late = [
            j
            for j in range(len(g.cells))
            if not grid_mod.arrives_in_time(grid_mod.arrival(g, j, stagger), sp.duration, reel.settings.fps)
        ]
        if late:
            rep.errors.append(
                f"shots[{i}] ({sh.id}).source.grid: cell(s) {late} arrive at "
                f"{grid_mod.arrival(g, late[0], stagger):.2f}s or later but the shot lasts "
                f"{sp.duration:.2f}s: they could not finish arriving (a cell is drawn from the frame "
                f"after its arrival, and its label is audited); shorten the stagger or lengthen the shot"
            )


def _check_grid_geometry(reel: Reel, rep: Report) -> None:
    """A grid whose gap leaves no room in the frame, or whose cells would be tiny, cannot be laid out: an error."""
    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        g = sh.source.grid
        if g is None:
            continue
        err = grid_mod.geometry_error(g.cols, g.rows, g.gap, W, H)
        if err:
            rep.errors.append(f"shots[{i}] ({sh.id}).source.grid: {err}")


def _check_grid_label_crops(reel: Reel, rep: Report) -> None:
    """Warn when the shot's motion (it moves the whole composed grid) cuts a cell label off at the frame edge."""
    from . import captions

    assert rep.deck is not None
    fonts = _fonts(reel)
    if fonts is None:
        return
    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        g = sh.source.grid
        sp = _shot_span(rep, i)
        if g is None or sp is None or sh.motion.type not in ("kenburns", "frame"):
            continue
        for j, (cell, rect) in enumerate(zip(g.cells, grid_mod.cell_rects(g.cols, g.rows, g.gap, W, H))):
            if cell.label and cell.label not in rep.deck.lines:
                continue
            lab = grid_mod.label_for(cell, j, rep.deck.text)
            if lab is None:
                continue
            try:
                lay = grid_mod.layout_label(
                    lab[0],
                    lab[1],
                    cell.label_style,
                    fonts,
                    reel.brand,
                    rect,
                    W,
                    H,
                    reel.settings.safe_area,
                )
            except (captions.CaptionFitError, ValueError):
                continue  # reported by the fit check
            if grid_mod.motion_crops(
                sh.motion, (rect[0] + lay.x0, rect[1] + lay.y0, lay.box_w, lay.box_h), W, H, sp.duration
            ):
                rep.warnings.append(
                    f"shots[{i}] ({sh.id}).source.grid.cells[{j}].label: the shot's "
                    f"{sh.motion.type} motion (it moves the whole grid) cuts this label off at the "
                    f"frame edge; use a smaller zoom/frame, or no motion on a labelled grid"
                )


def _check_framing(reel: Reel, rep: Report) -> None:
    """Warn when a `frame` rectangle cannot be shown whole at this aspect (cover fit crops it), and when a
    trimmed / sped-up clip runs out before its shot ends (its last frame is held)."""
    from . import framing

    W, H = reel.settings.width, reel.settings.height
    for i, sh in enumerate(reel.shots):
        src = sh.source
        if src.kind not in ("image", "video"):
            continue
        try:
            path = _res(src.value, reel)
            if src.kind == "video":
                info = framing.probe_video(path)
                sw, shh = framing.decode_size(info)
            else:
                sw, shh = framing.image_size(path)
                info = None
        except (ValueError, OSError):
            continue
        where = f"shot {sh.id}"
        if sh.motion.type == "frame" and src.fit == "cover":
            worst = max(
                (
                    framing.window(k.rect, sw, shh, W, H, fit="cover").cut
                    for k in sh.motion.keys
                    if k.rect != framing.FULL
                ),
                default=0.0,
            )  # the full frame is the normal cover crop
            if worst > 0.02:
                rep.warnings.append(
                    f"{where}: at {W}x{H} a framed rectangle is {worst:.0%} cut off (the rect is too wide "
                    f'or too tall for this aspect); use fit "contain" (with pad) or a per-format '
                    f"motion override"
                )
        if info is not None and info.duration and not src.loop:
            start, end = src.trim if src.trim else (0.0, info.duration)
            sp = _shot_span(rep, i)
            if sp is not None:
                need = framing.source_time(sp.duration, sp.duration, src.speed)
                if need > (end - start) + 0.05:
                    rep.warnings.append(
                        f"{where}: plays {need:.2f}s of {src.value} at speed {list(src.speed)} but only "
                        f"{end - start:.2f}s are available; the last frame is held (set loop, trim "
                        f"or a faster speed)"
                    )
        if info is not None and min(src.speed) < 1 and not src.smooth:
            if smooth.rate_for(info.fps, reel.settings.fps, src.speed):
                rep.warnings.append(
                    f"{where}: at speed {min(src.speed):g} a {info.fps:g} fps clip repeats frames; "
                    f'"smooth": true draws the ones in between'
                )


def _check_reveal_timing(reel: Reel, rep: Report) -> None:
    """Warn when a typewriter/words caption cannot finish before its shot ends (the audit would flag it)."""
    from . import captions

    assert rep.deck is not None
    fonts = _fonts(reel)
    if fonts is None:
        return
    for sp in rep.spans:
        if sp.kind != "shot":
            continue
        sh = reel.shots[sp.index]
        c = sh.caption
        if c is None or c.reveal not in ("typewriter", "words") or themed(reel, sh):
            continue
        try:
            lay = _layout(reel, fonts, c.copy_id, rep.deck.text(c.copy_id), captions.load_style(c.style), c.anchor)
        except (captions.CaptionFitError, ValueError):
            continue
        need = captions.CAPTION_DELAY + captions.reveal_seconds(lay, c.reveal, sp.vo_dur, sp.duration)
        if need > sp.duration + 1e-6:
            rep.warnings.append(
                f"shot {sh.id}: caption {c.copy_id!r} needs {need:.2f}s to finish its "
                f"{c.reveal} reveal but the shot lasts {sp.duration:.2f}s"
            )
