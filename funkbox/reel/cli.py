"""``funkbox reel`` and ``funkbox project``: shot list -> vertical video ad, and projects (drop files in
inbox/, get an ad).

    funkbox reel validate X.reel.json
    funkbox reel storyboard X.reel.json -o out/sb.png
    funkbox reel still X.reel.json --shot s3 --t 0.5
    funkbox reel render X.reel.json [--draft] [--audit]
    funkbox reel setup-models
    funkbox reel cutout photo.jpg -o inputs/brand/bottle.png
    funkbox reel beats music.mp3
    funkbox reel voices X.reel.json [--line hook] [--voices kokoro:af_heart,kokoro:bm_george]
    funkbox reel activity clips/screen.mp4 [--trim 2 10] [--windows N | --idle [--shots [--idle-speed 4]]]
    funkbox reel sources X.reel.json [--json]
    funkbox reel validate|storyboard|render --project glowmop

    funkbox project new "Glowmop"                 then put files in inbox/ (see: project shortcuts)
    funkbox project ingest glowmop [--source FOLDER]
    funkbox project set-product glowmop FILE      (only when ingest reports an ambiguous product)
    funkbox project brand glowmop                 (+ set-brand glowmop --primary #c8102e ...)
    funkbox project propose-copy glowmop --file lines.json   then: project approve-copy glowmop --from-draft
    funkbox project copy-diff glowmop
    funkbox project auto glowmop [--length 20 --pace fast]
    funkbox project render glowmop [--full]
    funkbox project shortcuts                     (desktop links "funk inbox" and "funk projects")
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from funkbox.config import cli_path


def _err(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 1


def _reel_arg(a) -> str:
    """The reel path, or a project's <slug>.reel.json for --project."""
    if getattr(a, "project", None):
        from funkbox.reel import project

        p = project.project_dir(a.project) / f"{a.project}.reel.json"
        if not p.is_file():
            raise ValueError(f"project {a.project!r} has no reel yet; run: funkbox project auto {a.project}")
        return str(p)
    if not a.reel:
        raise ValueError("give a reel file or --project NAME")
    return cli_path(a.reel)


def _output_name(a, src: str) -> str:
    """--name, else the reel file's name without .reel.json / .json."""
    return a.name or Path(src).name.replace(".reel.json", "").replace(".json", "")


def _output_dir(a, src: str) -> str | None:
    """--out, else a project's out/ folder for --project, else None (the default output folder)."""
    return a.out or (str(Path(src).parent / "out") if getattr(a, "project", None) else None)


def cmd_validate(a) -> int:
    from funkbox.reel.validate import validate

    rep = validate(_reel_arg(a))
    print(rep.text())
    return 0 if rep.ok else 1


def cmd_still(a) -> int:
    from PIL import Image

    from funkbox.config import funk_out
    from funkbox.reel import render

    plan = render.prepare(_reel_arg(a), fmt=a.format)
    st = plan.reel.settings
    w = a.width or st.width
    h = round(w * st.height / st.width)
    r = render.Renderer(plan.reel, plan.deck, plan.spans, width=w, height=h, depth_mode="off" if a.no_depth else "auto")
    try:
        out = Path(a.output) if a.output else funk_out() / f"still-{a.shot}.{'ora' if a.ora else 'png'}"
        out.parent.mkdir(parents=True, exist_ok=True)
        if a.ora:
            r.still_ora(a.shot, a.t, out)
        else:
            Image.fromarray(r.still(a.shot, a.t)).save(out)
    finally:
        r.release()
    print(out)
    return 0


def cmd_pictures(a) -> int:
    from funkbox.config import funk_out
    from funkbox.reel import pictures, render

    src = _reel_arg(a)
    name = a.project or Path(src).name.removesuffix(".json").removesuffix(".reel")
    out = Path(a.output) if a.output else funk_out() / "pictures" / name
    if a.themes:
        path, left_off = pictures.theme_sheet(render.prepare(src), out / "themes.png", a.themes, a.sizes)
        print(path)
        for line in left_off:
            print(f"left off: {line}")
        return 0
    for path in pictures.export(render.prepare(src), out, a.sizes):
        print(path)
    return 0


def cmd_storyboard(a) -> int:
    import time

    from funkbox.config import funk_out
    from funkbox.reel import render
    from funkbox.reel.storyboard import ALL_FORMATS, formats_storyboard, print_beat_grid, storyboard

    if a.format == ALL_FORMATS:  # one sheet, a row per declared format
        src = _reel_arg(a)
        t0 = time.perf_counter()
        out = Path(a.output) if a.output else funk_out() / "storyboard-all.png"
        _, fids = formats_storyboard(lambda f: render.prepare(src, fmt=f), out)
        print(f"{out}  ({len(fids)} formats: {' '.join(fids)}, in {time.perf_counter() - t0:.1f}s)")
        print_beat_grid(render.prepare(src))
        return 0
    plan = render.prepare(_reel_arg(a), fmt=a.format)
    t0 = time.perf_counter()
    out = Path(a.output) if a.output else funk_out() / "storyboard.png"
    storyboard(plan, out, tile_w=a.tile)
    print(f"{out}  ({len(plan.spans)} tiles in {time.perf_counter() - t0:.1f}s)")
    print_beat_grid(plan)
    return 0


def cmd_export_timeline(a) -> int:
    from funkbox.reel.fcpxml import write_timeline

    src = _reel_arg(a)
    out = a.output or str(Path(_output_dir(a, src) or ".") / (_output_name(a, src) + ".fcpxml"))
    xml, srt, ex = write_timeline(src, out, fmt=a.format)
    print(f"fcpxml: {xml}")
    print(f"srt: {srt}")
    print(f"{ex.clips} clip(s), {ex.duration_s:.2f}s")
    for n in ex.notes:
        print(f"not carried over: {n}")
    return 0


def _print_beat_audit(out) -> None:
    from funkbox.reel.beataudit import report_line

    line = report_line(out)
    if line:
        print(line)


def cmd_render(a) -> int:
    from funkbox.reel import render

    src = _reel_arg(a)
    name = _output_name(a, src)
    out_dir = _output_dir(a, src)
    outs = render.render_formats(
        src,
        name,
        fmt=a.format,
        out_dir=out_dir,
        draft=a.draft,
        audit=a.audit,
        depth_mode=None,
        with_audio=not a.no_audio,
        gif=a.gif,
        progress=True,
    )
    for out in outs:
        for k, v in out.paths.items():
            print(f"{k}: {v}")
        print(out.report_line())
        for w in out.warnings:
            print(f"warning: {w}")
        if a.audit:
            print(f"text audit: {'OK' if out.audit_ok else 'PROBLEMS (see the JSON)'}")
        _print_beat_audit(out)
    if getattr(a, "compare", False):
        from funkbox.reel.compare import compare_outputs

        cmp = compare_outputs(outs, name)
        print(f"formats: {cmp}" if cmp else "formats: nothing to compare (the reel rendered fewer than two formats)")
    return 2 if any(o.audit_ok is False for o in outs) else 0  # every format's text audit, not only the last


def cmd_variants(a) -> int:
    from funkbox.config import funk_out
    from funkbox.reel import variants_render
    from funkbox.reel.variants import ReelVariantError

    src = _reel_arg(a)
    reel = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    vary = json.loads(Path(a.vary).read_text(encoding="utf-8-sig"))
    name = _output_name(a, src)
    if not re.match(r"^[A-Za-z0-9_\-]{1,60}$", name):
        return _err("bad name: use 1-60 chars of A-Z a-z 0-9 _ -")
    if a.count is not None:
        if not isinstance(vary, dict) or not all(isinstance(v, list) for v in vary.values()):
            return _err("--vary must be a JSON object whose values are lists")
        lengths = {len(v) for v in vary.values()}
        if lengths != {a.count}:
            return _err(f"--count {a.count} must equal the length of every vary list (got {sorted(lengths) or 'none'})")
    out_dir = _output_dir(a, src)
    try:
        manifest = variants_render.render_variants(
            reel,
            vary,
            name,
            base_dir=Path(src).parent,
            out_dir=out_dir,
            draft=not a.full,
            audit=True,
            with_audio=not a.no_audio,
            sheet=a.sheet or a.sheet_video,
            sheet_video=a.sheet_video,
        )
    except ReelVariantError as e:
        for problem in e.problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    for entry in manifest["variants"]:
        state = {True: "audit OK", False: "audit FAILED", None: "no audit"}[entry["audit_ok"]]
        print(f"v{entry['index']:02d} {entry['label']}: {state}; {', '.join(entry['outputs'])}")
        for fname, res in (entry.get("loudness") or {}).items():
            if res["lufs"] is None:
                flag = " - MISSES" if res["within_tolerance"] is False else ""
                print(f"    loudness {fname}: {res['reason'] or 'not measured'}{flag}")
            elif res["within_tolerance"]:
                print(f"    loudness {fname}: {res['lufs']:.2f} LUFS, target {res['target']:g}: ok")
            else:
                print(
                    f"    loudness {fname}: {res['lufs']:.2f} LUFS, target {res['target']:g}: "
                    f"MISSES by {res['off_by_lu']:+.2f} LU"
                )
    if "sheet" in manifest:
        ok = manifest["sheet"].get("audit_ok")
        print(f"contact sheet: {'audit OK' if ok else 'audit FAILED' if ok is False else 'no audit'}")
    root = Path(out_dir) if out_dir else funk_out()
    print(f"manifest: {root / (name + '-variants') / 'variants.json'}")
    return 0


def cmd_setup_models(a) -> int:
    from funkbox.reel import models

    models.setup_models(only=a.only, force=a.force)
    for k, v in models.status().items():
        print(f"{k}: {'ready' if v['ready'] else 'MISSING'}  licence: {v['license']}")
    return 0


def cmd_cutout(a) -> int:
    from funkbox.reel.product import cutout

    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.neural:
        from funkbox.reel import neural_cutout

        try:
            neural_cutout.cutout(a.photo).save(out)
        except neural_cutout.NeuralCutoutUnavailable as e:
            print(f"--neural needs the u2netp model: {e}", file=sys.stderr)
            return 2
    else:
        cutout(a.photo, a.tolerance, a.feather).save(out)
    print(out)
    return 0


def cmd_beats(a) -> int:
    from funkbox.reel import audio

    info = audio.detect_beats(a.music)
    print(f"tempo: {info.bpm:.1f} BPM, {len(info.beats)} beats in {info.duration:.1f}s")
    print("first beats (s): " + ", ".join(f"{b:.3f}" for b in info.beats[:12]))
    return 0


def cmd_sources(a) -> int:
    from funkbox.reel import render
    from funkbox.reel.sources import sources_ledger, table

    plan = render.prepare(_reel_arg(a))
    doc = sources_ledger(plan.reel, plan.spans, plan.reel.settings.fps)
    if a.json:
        print(json.dumps(doc, indent=2))
    else:
        for line in table(doc):
            print(line)
    return 0


def cmd_voices(a) -> int:
    from funkbox.config import funk_out
    from funkbox.reel import audio
    from funkbox.reel.validate import load_deck, load_reel

    src = _reel_arg(a)
    reel = load_reel(src)
    deck = load_deck(reel)
    line = a.line or next(iter(audio.vo_ids(reel)), None)
    if not line:
        return _err('the reel has no spoken line (no shot has "vo"); name one with --line')
    voices = [v.strip() for v in a.voices.split(",") if v.strip()] if a.voices else list(audio.APPROVED_VOICES)
    if audio.tts_mode(voices[0]) == "none":
        return _err(audio.tts_unavailable_reason(voices[0]))
    speed = a.speed if a.speed is not None else reel.audio.voice_speed
    out = Path(a.out) if a.out else funk_out() / f"{_output_name(a, src)}.voices"
    print(f"line {line!r}: {deck.say(line)}")
    for v, path, sec in audio.audition(deck, line, voices, out, speed):
        print(f"{v}: {sec:.2f} s  {path}")
    return 0


def cmd_activity(a) -> int:
    from funkbox.reel.activity import active_rect, active_windows, idle_shots, idle_stretches

    if a.shots and not a.idle:
        return _err("--shots needs --idle")
    if a.idle:
        try:
            spans = idle_stretches(
                a.clip, tuple(a.trim) if a.trim else None, fps=a.fps, threshold=a.threshold, min_idle=a.min_idle
            )
        except ValueError as e:
            return _err(str(e))
        total = round(sum(b - s for s, b in spans), 3)
        if a.shots:
            from funkbox.reel.framing import probe_video

            start, end = (a.trim[0], a.trim[1]) if a.trim else (0.0, probe_video(Path(a.clip)).duration or 0.0)
            try:
                shots = idle_shots(a.clip, spans, start, end, idle_speed=a.idle_speed)
            except ValueError as e:
                return _err(str(e))
            print(json.dumps(shots, indent=2))
            return 0
        if a.json:
            print(json.dumps({"idle": [list(x) for x in spans], "idle_seconds": total}))
            return 0
        if not spans:
            print(f"no still stretch of {a.min_idle:g} s or more; try a lower --min-idle or a higher --threshold")
            return 0
        for s, b in spans:
            print(f"{s:7.2f}-{b:.2f}s  still for {b - s:.2f} s")
        print(f"{len(spans)} still stretch(es), {total:.2f} s in all: trim them out, or speed-ramp through them")
        return 0
    if a.windows:
        try:
            wins = active_windows(
                a.clip, a.windows, tuple(a.trim) if a.trim else None, fps=a.fps, threshold=a.threshold
            )
        except ValueError as e:
            return _err(str(e))
        if a.json:
            print(json.dumps({"windows": [w.as_dict() for w in wins]}))
            return 0
        for w in wins:
            act = w.activity
            where = (
                f"{json.dumps(list(act.rect))}  focus {json.dumps(list(act.focus))}  ({act.changed:.1%} changed)"
                if act.rect
                else "nothing changed"
            )
            print(f"{w.start:7.2f}-{w.end:.2f}s  {where}")
        print("push in from one window's rect to the next, or split the shot at the window edges")
        return 0
    act = active_rect(a.clip, tuple(a.trim) if a.trim else None, fps=a.fps, threshold=a.threshold)
    if a.json:
        print(json.dumps(act.as_dict()))
        return 0
    if act.rect is None:
        print(f"nothing changed in {act.frames} sampled frames; try a longer --trim or a lower --threshold")
        return 0
    print(f"active area: {json.dumps(list(act.rect))}  ({act.changed:.1%} of the picture changed, {act.frames} frames)")
    print(f'push in on it: "motion": {{"type": "frame", "to": {json.dumps(list(act.rect))}}}')
    print(f'or crop around it: "focus": {json.dumps(list(act.focus))}')
    return 0


def cmd_project_approve_copy(a) -> int:
    """A PERSON at a terminal re-approves copy.json after a hand edit (or approves the pending draft with
    --from-draft). The agent must not run this: it is the user's own approval path."""
    from funkbox.reel import approval, project

    if not sys.stdin.isatty() and not a.stdin:
        return _err(
            "approve-copy must be typed by a person at a terminal. (If YOU are piping your own answer in, add --stdin.)"
        )
    slug = a.project
    project.project_dir(slug)
    if a.from_draft:
        data, deck = approval.read_draft(slug)
        sha = project.sha256_bytes(data)
        print(f"DRAFT copy for {slug!r}:\n\n{approval.listing(deck)}\n")
    else:
        state = project.copy_lock_error(slug)
        print(f"copy.json of {slug!r} as it stands now ({'LOCKED and intact' if state is None else state}):\n")
        print(approval.approved_listing(slug) + "\n")
    sys.stdout.write("Approve and lock exactly these lines? [y/N] ")
    sys.stdout.flush()
    ans = sys.stdin.readline().strip().lower()
    if ans not in ("y", "yes"):
        print("not approved; nothing changed")
        return 1
    out = approval.approve(slug, sha, "cli") if a.from_draft else approval.relock(slug, "cli")
    print(f"approved and locked ({out['lines']} lines, sha256 {out['copy_lock'][:12]}...)")
    return 0


def cmd_project_new(a) -> int:
    from funkbox.reel import project

    meta = project.new_project(a.name)
    print(f"project {meta['slug']!r} created at {project.project_dir(meta['slug'])}")
    print(f"inbox (drop files here): {project.inbox_dir()}")
    print(f"next: funkbox project ingest {meta['slug']}")
    return 0


def cmd_project_list(a) -> int:
    from funkbox.reel import project

    ps = project.list_projects()
    for p in ps:
        print(
            f"{p['slug']}: {p['status']}; product {'yes' if p['has_product'] else 'no'}, copy "
            f"{'approved' if p['copy_approved'] else 'not approved'}, {p['shots']} shots, {p['clips']} clips, {p['music']} music"
        )
    if not ps:
        print("no projects yet; run: funkbox project new NAME")
    print(f"inbox: {project.inbox_dir()}")
    return 0


def cmd_project_ingest(a) -> int:
    from funkbox.reel import ingest

    res = ingest.ingest(a.project, a.source, move=not a.copy)
    print(res.text())
    return 0


def cmd_project_set_product(a) -> int:
    from funkbox.reel import ingest

    pr = ingest.set_product(a.project, a.file)
    q = pr["cutout"]
    print(f"product set to {pr['file']}; cut-out score {q['score']} ({'OK' if q['ok'] else 'POOR'})")
    for p in q["problems"]:
        print(f"  problem: {p}")
    if q.get("advice"):
        print("  " + q["advice"])
    return 0


def cmd_project_brand(a) -> int:
    from funkbox.reel import brand

    print(brand.brand_text(brand.brand_from_assets(a.project)))
    return 0


def cmd_project_set_brand(a) -> int:
    from funkbox.reel import brand

    print(
        brand.brand_text(
            brand.set_brand(a.project, a.primary, a.secondary, a.text, a.font_caption, a.font_display, a.font_fallback)
        )
    )
    return 0


def cmd_project_propose_copy(a) -> int:
    """Draft copy from a JSON file {id: {text, say?}} (or the full copy-deck shape). Draft only: nothing is
    approved until you run approve-copy."""
    from funkbox.reel import approval

    raw = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
    lines, pron, bn = raw, None, None
    if isinstance(raw, dict) and "lines" in raw and isinstance(raw["lines"], dict):
        lines, pron, bn = raw["lines"], raw.get("pronounce"), raw.get("brand_name")
    res = approval.propose_copy(a.project, lines, pron, bn)
    print(approval.propose_text(res, a.project))
    print(f"\nto approve (you, at a terminal): funkbox project approve-copy {a.project} --from-draft")
    return 0


def cmd_project_copy_diff(a) -> int:
    from funkbox.reel import approval

    print(approval.copy_diff(a.project))
    return 0


def cmd_project_auto(a) -> int:
    from funkbox.reel import autoreel, render
    from funkbox.reel.storyboard import print_beat_grid, storyboard

    res = autoreel.auto_reel(
        a.project,
        a.length,
        a.style,
        a.pace,
        a.cta or None,
        a.music,
        clip_share=a.clip_share,
        product_every=a.product_every,
        formats=a.formats or None,
        bpm=a.bpm,
        theme=a.theme,
    )
    print(res.text())
    plan = render.prepare(str(res.path))
    sb = res.path.parent / "out" / f"{a.project}-storyboard.png"
    storyboard(plan, sb, tile_w=270)
    print(f"storyboard: {sb}")
    print_beat_grid(plan)
    return 0


def cmd_project_render(a) -> int:
    from funkbox.reel import project, render

    d = project.project_dir(a.project)
    reel = d / f"{a.project}.reel.json"
    if not reel.is_file():
        return _err(f"project {a.project!r} has no reel yet; run: funkbox project auto {a.project}")
    name = a.project if a.full else f"{a.project}-draft"
    outs = render.render_formats(
        str(reel), name, fmt=a.format, out_dir=d / "out", draft=not a.full, audit=True, progress=True
    )
    for o in outs:
        for k, v in o.paths.items():
            print(f"{k}: {v}")
        print(o.report_line())
    audit_ok = all(o.audit_ok for o in outs)  # every format's text audit, not only the last
    print(f"text audit: {'OK' if audit_ok else 'PROBLEMS (see the JSON)'}")
    _print_beat_audit(outs[-1])
    project.advance_status(a.project, "rendered")
    return 0 if audit_ok else 2


def cmd_project_shortcuts(a) -> int:
    from funkbox.reel import shortcuts

    for line in shortcuts.make_shortcuts(dry_run=a.dry_run):
        print(line)
    return 0


def cmd_timeline(a) -> int:
    import webbrowser
    from funkbox.reel import editor

    ed = editor.open_editor(_reel_arg(a), port=a.port)
    print(f"timeline: {ed.url}  (Ctrl+C to stop; edits log: {ed.log_path})")
    if not a.no_browser:
        webbrowser.open(ed.url)
    try:
        while True:
            ed.pump.pump(0.2)  # GL work (thumbnails, previews) runs on this thread
    except KeyboardInterrupt:
        ed.stop()
    return 0


def cmd_record(a) -> int:
    """Spec 3.1: drive a scene's page in Chromium and write its clip and marks. Off unless --record."""
    from funkbox.reel import marks

    try:
        res = marks.record_scene(a.scene, a.out, enabled=a.record)
    except marks.MarksError as e:
        return _err(str(e))
    print(f"clip:  {res['clip']}")
    print(f"marks: {res['marks']} ({', '.join(res['mark_names']) or 'none'})")
    print(f"length: {res['duration_s']:.2f}s")
    return 0


def cmd_review(a) -> int:
    """Spec 3.6: write the frame review sheet of a rendered reel. Look at it before calling the render done."""
    from funkbox.reel import review

    try:
        dest = review.review_sheet(a.reel, a.render, a.out)
    except (review.ReviewError, ValueError, OSError) as e:
        return _err(str(e))
    print(f"review sheet: {dest}")
    return 0


def cmd_project_intake(a) -> int:
    """Spec 3.3: write projects/<name>/intake.json from a JSON file (checked first)."""
    from funkbox.reel import guard
    from funkbox.reel import project as P

    try:
        d = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
        f = guard.write_intake(P.project_dir(a.project), d)
    except (guard.GuardError, ValueError, OSError) as e:
        return _err(str(e))
    print(f"intake saved: {f}")
    return 0


def cmd_project_correct(a) -> int:
    """Spec 3.4: append a dated correction to the project's style file (read before the next copy draft)."""
    from funkbox.reel import project as P

    try:
        line = P.add_correction(a.project, a.text)
    except (P.ProjectError, ValueError, OSError) as e:
        return _err(str(e))
    print(f"saved to {P.STYLE_FILE}: {line}")
    return 0


def add_cli(sub) -> None:
    ap = sub.add_parser("reel", help="shot list -> vertical video ad: validate, storyboard, still, render, ...")
    rsub = ap.add_subparsers(
        dest="verb",
        required=True,
        metavar="{validate,storyboard,still,render,variants,timeline,beats,sources,activity,cutout,setup-models}",
    )
    p = rsub.add_parser("timeline", help="drag-and-drop timeline page for a reel (shared with Claude)")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_timeline)
    p = rsub.add_parser("validate", help="check a reel (copy ids, files, timing, caption fit)")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.set_defaults(fn=cmd_validate)
    p = rsub.add_parser("still", help="render one frame of a shot")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("--shot", required=True)
    p.add_argument("--t", type=float, default=0.5, help="seconds into the shot")
    p.add_argument("-o", "--output")
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--no-depth", action="store_true")
    p.add_argument("--format", help="one of the reel's formats (e.g. 16x9)")
    p.add_argument("--ora", action="store_true", help="write an OpenRaster file, one layer per visible element")
    p.set_defaults(fn=cmd_still)
    p = rsub.add_parser("pictures", help="still pictures from a themed reel, laid out for each size")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument(
        "--sizes", default="", help="story,portrait,square,landscape or WxH, comma separated (default: all four)"
    )
    p.add_argument(
        "--themes",
        default="",
        help="all, or names, comma separated: one sheet (themes.png) of the first page in each theme, to choose from",
    )
    p.add_argument("-o", "--output", help="the folder to write into")
    p.set_defaults(fn=cmd_pictures)
    p = rsub.add_parser("storyboard", help="contact sheet: one frame per shot + the end card")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("-o", "--output")
    p.add_argument("--tile", type=int, default=270, help="tile width in px")
    p.add_argument("--format", help="one of the reel's formats (e.g. 16x9), or 'all': a row per format on one sheet")
    p.set_defaults(fn=cmd_storyboard)
    p = rsub.add_parser(
        "export-timeline", help="write the reel's cut as FCPXML 1.10 (Final Cut Pro, DaVinci Resolve) plus an .srt"
    )
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("-o", "--output", help="the .fcpxml path (the .srt goes next to it)")
    p.add_argument("--format", help="one of the reel's formats (e.g. 16x9)")
    p.add_argument("--name")
    p.add_argument("--out", help="output folder (default FUNK_OUT / ./out)")
    p.set_defaults(fn=cmd_export_timeline)
    p = rsub.add_parser("render", help="render the reel to mp4")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("--draft", action="store_true", help="540 px wide, 24 fps, no depth model")
    p.add_argument("--format", help="render only this format (default: every format the reel declares)")
    p.add_argument(
        "--audit",
        action="store_true",
        help="also write <name>.text_audit.json (and <name>.beat_audit.json when cuts snap to beats)",
    )
    p.add_argument("--name")
    p.add_argument("--out", help="output folder (default FUNK_OUT / ./out)")
    p.add_argument("--no-audio", action="store_true")
    p.add_argument("--gif", action="store_true")
    p.add_argument(
        "--compare",
        action="store_true",
        help="also write <name>-formats.mp4: every rendered format side by side, labelled, in sync (one sign-off watch)",
    )
    p.set_defaults(fn=cmd_render)
    p = rsub.add_parser("variants", help="render N variants of a reel from a vary file (each validated and audited)")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project")
    p.add_argument("--vary", required=True, help='JSON file: {"shots.s1.source": [...], ...}, lists of equal length')
    p.add_argument("--count", type=int, help="must equal the length of every vary list")
    p.add_argument("--sheet", action="store_true", help="also build contact_sheet.png, one numbered cell per variant")
    p.add_argument("--sheet-video", action="store_true", help="also render contact_sheet.mp4 (implies --sheet)")
    p.add_argument("--full", action="store_true", help="full quality (default: draft, 540 px, 24 fps, no depth model)")
    p.add_argument(
        "--audit", action="store_true", help="accepted for symmetry with render: the text audit is always written"
    )
    p.add_argument("--name")
    p.add_argument("--out", help="output folder (default FUNK_OUT / ./out)")
    p.add_argument("--no-audio", action="store_true")
    p.set_defaults(fn=cmd_variants)
    p = rsub.add_parser(
        "setup-models", help="download + verify the depth, voice (Piper, Kokoro) and LaMa models (once)"
    )
    p.add_argument("--only", nargs="*", choices=["depth", "voice", "kokoro", "lama", "mobilesam", "u2netp", "edsr"])
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_setup_models)
    p = rsub.add_parser("cutout", help="alpha cut-out of a product photo on a plain background")
    p.add_argument("photo")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--tolerance", type=float, default=28.0)
    p.add_argument("--feather", type=float, default=22.0)
    p.add_argument(
        "--neural",
        action="store_true",
        help="find the subject with the u2netp model instead of a plain background (needs: setup-models --only u2netp)",
    )
    p.set_defaults(fn=cmd_cutout)
    p = rsub.add_parser("beats", help="tempo and beat grid of a music file")
    p.add_argument("music")
    p.set_defaults(fn=cmd_beats)
    p = rsub.add_parser("sources", help="what each shot is made from: file, sha256 and origin (no rendering)")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project", help="a project's reel instead of a file")
    p.add_argument("--json", action="store_true", help="print the ledger as JSON (as render --audit saves it)")
    p.set_defaults(fn=cmd_sources)
    p = rsub.add_parser("voices", help="hear one copy line in several local voices before you render")
    p.add_argument("reel", nargs="?")
    p.add_argument("--project", help="a project's reel instead of a file")
    p.add_argument("--line", help="the copy id to speak (default: the first shot's vo line)")
    p.add_argument("--voices", help="comma-separated voices (default: the approved ad voices)")
    p.add_argument("--speed", type=float, help="voice speed 0.7..1.4 (default: the reel's voice_speed)")
    p.add_argument("--out", help="output folder (default: <reel>.voices/ in the output folder)")
    p.add_argument("--name", help="name for the default output folder (default: the reel file's name)")
    p.set_defaults(fn=cmd_voices)
    p = rsub.add_parser("activity", help="where a clip changes: the [x, y, w, h] box to push in on")
    p.add_argument("clip")
    p.add_argument("--trim", nargs=2, type=float, metavar=("START", "END"), help="only look between these seconds")
    p.add_argument("--fps", type=float, default=4.0, help="frames sampled per second (default 4)")
    p.add_argument("--threshold", type=int, default=12, help="grey-level change that counts (0-255, default 12)")
    p.add_argument(
        "--windows",
        type=int,
        metavar="N",
        help="split the clip (or --trim) into N equal parts and print where it changes in each, in order",
    )
    p.add_argument(
        "--idle",
        action="store_true",
        help="print the stretches where nothing changes (page loads, waits), as start-end seconds",
    )
    p.add_argument(
        "--min-idle",
        type=float,
        default=1.0,
        metavar="SECONDS",
        help="with --idle: the shortest still stretch to list (default 1.0)",
    )
    p.add_argument(
        "--shots",
        action="store_true",
        help="with --idle: print reel shots (JSON) covering the clip in order, the still stretches sped up",
    )
    p.add_argument(
        "--idle-speed",
        type=float,
        default=4.0,
        metavar="N",
        help="with --shots: the speed of each still stretch (default 4)",
    )
    p.add_argument("--json", action="store_true", help="print rect, focus, frames and changed as JSON")
    p.set_defaults(fn=cmd_activity)
    p = rsub.add_parser("record", help="record a scene (Playwright) into <scene>.webm + <scene>.marks.json")
    p.add_argument("scene", help="a scene .json: url and steps with marks")
    p.add_argument("--record", action="store_true", help="required: runs the browser (off by default)")
    p.add_argument("--out", help="output folder (default: inputs/ beside the scene)")
    p.set_defaults(fn=cmd_record)
    p = rsub.add_parser("review", help="frame review sheet: first and last frame of each shot + the final frame")
    p.add_argument("reel")
    p.add_argument("--render", help="the rendered mp4 (default: out/<reel>.mp4)")
    p.add_argument("--out", help="output folder (default: out/ beside the reel)")
    p.set_defaults(fn=cmd_review)

    ap = sub.add_parser("project", help="projects: new, ingest, brand, copy, auto, render, shortcuts")
    psub = ap.add_subparsers(
        dest="verb",
        required=True,
        metavar="{new,intake,correct,list,ingest,set-product,brand,set-brand,propose-copy,approve-copy,"
        "copy-diff,auto,render,shortcuts}",
    )
    p = psub.add_parser("new", help="start a project (folder under projects/)")
    p.add_argument("name")
    p.set_defaults(fn=cmd_project_new)
    p = psub.add_parser("intake", help="write intake.json (audience, omit, footage, names, voice) from a JSON file")
    p.add_argument("project")
    p.add_argument("file")
    p.set_defaults(fn=cmd_project_intake)
    p = psub.add_parser("correct", help="record a correction in project-style.md (read before the next copy draft)")
    p.add_argument("project")
    p.add_argument("text")
    p.set_defaults(fn=cmd_project_correct)
    p = psub.add_parser("list", help="list projects and their status")
    p.set_defaults(fn=cmd_project_list)
    p = psub.add_parser("ingest", help="classify and file what is in the inbox (or --source FOLDER)")
    p.add_argument("project")
    p.add_argument("--source", help="a folder or file to copy from instead of the inbox")
    p.add_argument("--copy", action="store_true", help="copy instead of moving inbox files")
    p.set_defaults(fn=cmd_project_ingest)
    p = psub.add_parser("set-product", help="choose the product image")
    p.add_argument("project")
    p.add_argument("file")
    p.set_defaults(fn=cmd_project_set_product)
    p = psub.add_parser("brand", help="derive palette, text colour and fonts from the product/logo")
    p.add_argument("project")
    p.set_defaults(fn=cmd_project_brand)
    p = psub.add_parser("set-brand", help="override brand values")
    p.add_argument("project")
    for k in ("primary", "secondary", "text", "font-caption", "font-display", "font-fallback"):
        p.add_argument(
            "--" + k, help="a .ttf/.otf path or a font name like 'Rubik:800'" if k.startswith("font") else None
        )
    p.set_defaults(fn=cmd_project_set_brand)
    p = psub.add_parser("propose-copy", help="write a DRAFT of the copy from a JSON file (not approved)")
    p.add_argument("project")
    p.add_argument("--file", required=True)
    p.set_defaults(fn=cmd_project_propose_copy)
    p = psub.add_parser("approve-copy", help="(you, at a terminal) re-approve a hand-edited copy.json, or the draft")
    p.add_argument("project")
    p.add_argument("--from-draft", action="store_true", help="approve the pending copy.draft.json instead")
    p.add_argument("--stdin", action="store_true", help="read the y/N answer from a pipe (for scripts YOU run)")
    p.set_defaults(fn=cmd_project_approve_copy)
    p = psub.add_parser("copy-diff", help="draft vs approved copy, line by line")
    p.add_argument("project")
    p.set_defaults(fn=cmd_project_copy_diff)
    p = psub.add_parser("auto", help="build <project>.reel.json from the assets and the approved copy")
    p.add_argument("project")
    p.add_argument("--length", type=float, default=20.0)
    p.add_argument("--style", default="red-box")
    p.add_argument("--pace", choices=["fast", "calm"], default="fast")
    p.add_argument("--cta", nargs="*", help="copy ids for the end card (headline, sub, url)")
    p.add_argument("--music")
    p.add_argument(
        "--clip-share", type=float, default=None, help="fraction of shots that are clips (default: follows the assets)"
    )
    p.add_argument("--product-every", type=int, default=2, help="product in every Nth shot (0 = end card only)")
    p.add_argument("--formats", nargs="*", help="output formats, e.g. 9x16 16x9")
    p.add_argument("--bpm", type=float, default=None, help="fixed beat grid for the cuts")
    p.add_argument(
        "--theme",
        help="video theme: elegant, warm, soft, listing, drive, playful, proof, menu, event, cover or collage",
    )
    p.set_defaults(fn=cmd_project_auto)
    p = psub.add_parser("render", help="render a project's reel (draft unless --full)")
    p.add_argument("project")
    p.add_argument("--full", action="store_true")
    p.add_argument("--format", help="render only this format (default: every format the reel declares)")
    p.set_defaults(fn=cmd_project_render)
    p = psub.add_parser("shortcuts", help='desktop links "funk inbox" and "funk projects"')
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_project_shortcuts)
