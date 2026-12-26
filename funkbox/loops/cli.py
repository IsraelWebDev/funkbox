"""``funkbox loop``: seamless shader loops. list | render | still | sheet | check | write-shader | import-glsl.

    funkbox loop list
    funkbox loop render --preset liquid-disco --text FUNK --set kaleido=8 --seconds 4
    funkbox loop render --shader shaders/plasma.frag --palette vapor --post chroma=4 grain=0.03
    funkbox loop still  --recipe r.json --t 0.25 -o out/x.png
    funkbox loop sheet  --shader shaders/voronoi_pop.frag --seeds 1-9
    funkbox loop check  shaders/plasma.frag
    funkbox loop fits   my-canvas.mp4 --target canvas       (check a finished file against a target, and its seam)
    funkbox loop extend loop.mp4 --minutes 60 --audio mix.mp3 -o long.mp4   (repeat a seamless loop, no re-encode)
    funkbox loop rig    --out rig-out                       (render the fixed quality-rig set; fill in rig-out/scores.csv)
    funkbox loop export-html --shader x.frag -o loop.html     (the loop as one web page that plays it live, WebGL2)
    funkbox loop write-shader --ports                       (rewrite shaders/{plasma,moire,warp,tunnel,blobs,rings}.frag)
    funkbox loop import-glsl STUDY.glsl --period 3          (a numbered study from a MIT shader collection, with its licence)

A loop comes from one of: ``--recipe r.json`` (v2 recipe, or a funk v1 sidecar), ``--shader x.frag``, or a
named look (``--preset NAME``, default liquid-disco, or ``--random`` for a whole random look from ``--seed``).
``--set key=value`` overrides a look (kaleido=8 palette=toxic chroma=6 ...).
Exit codes: 0 ok, 1 validation/compile failure (message on stderr), 2 bad usage.
"""

from __future__ import annotations

import argparse
import copy
import glob
import math
import sys
from pathlib import Path

from funkbox import config
from funkbox.loops.styles import apply_style, list_styles, load_style


class UsageError(Exception):
    """Bad command-line usage (exit code 2)."""


def _target_names() -> list[str]:
    from funkbox.loops.targets import TARGETS

    return list(TARGETS)


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


def _expand(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        hits = sorted(glob.glob(p)) if any(c in p for c in "*?[") else [p]
        out.extend(Path(h) for h in hits)
    return out


def _shaders_dir() -> Path:
    return config.get().shaders_dir


# --------------------------------------------------------------------------- #
# list
# --------------------------------------------------------------------------- #
def cmd_list(args) -> int:
    from funkbox.gl.recipe import BLEND_MODES, LAYER_TYPES, PALETTES
    from funkbox.gl.shader import ShaderSource
    from funkbox.loops import presets

    print("PRESETS (loop render --preset NAME; --set key=value overrides)")
    for k in presets.LOOKS:
        print("  " + presets.describe(k))
    print("\nSHADERS (shaders/<name>.frag; params go in a recipe layer's `params`)")
    for f in sorted(_shaders_dir().glob("*.frag")):
        try:
            ps = ShaderSource.from_file(f).params
            print(f"  {f.stem:<16} {len(ps)} params")
        except Exception as e:  # noqa: BLE001
            print(f"  {f.stem:<16} (unreadable: {e})")
    print("\nPALETTES\n  " + "  ".join(PALETTES))
    print("\nSTYLES (--style NAME, over any look, shader or recipe)")
    for k in list_styles():
        print(f"  {k:<15} {load_style(k)['description']}")
    print("\nBLEND MODES\n  " + "  ".join(BLEND_MODES))
    print("\nLAYER TYPES\n  " + "  ".join(LAYER_TYPES))
    print("\nLOOK KEYS (use with --set)\n  " + "  ".join(presets.LOOK_DEFAULTS))
    return 0


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #
def cmd_check(args) -> int:
    from funkbox.gl.context import create_context
    from funkbox.gl.loopcheck import seam_words, validate_loop
    from funkbox.gl.recipe import Layer, Recipe2, Settings2
    from funkbox.gl.shader import ShaderError, ShaderSource

    files = _expand(args.files)
    if not files:
        _err("check: no files given")
        return 2
    failed = 0
    ctx = create_context()
    for f in files:
        try:
            src = ShaderSource.from_file(f)
        except (OSError, ShaderError) as e:
            _err(f"{f}: {e}")
            failed += 1
            continue
        res = src.compile(ctx)
        if not res.ok:
            failed += 1
            for e in res.errors:
                _err(f"{f}:{e['line'] or '?'}: {e['message']}")
            continue
        if src.no_loopcheck:
            print(f"{f}: compiles; loop check skipped (@noloopcheck)")
            continue
        rec = Recipe2(
            settings=Settings2(width=args.size, height=args.size, fps=args.fps, seconds=args.seconds, seed=args.seed),
            layers=[Layer(source=src.source)],
        )
        rep = validate_loop(rec, size=args.size)
        flag = "OK  " if rep.ok else "FAIL"
        print(
            f"{flag} {f}: {rep.reason} (bad_px={rep.bad_pixel_frac:.4f} seam={rep.seam_step:.2f} "
            f"typical={rep.typical_step:.2f}); {seam_words(rep.seam_step, rep.typical_step)}"
        )
        if not rep.ok:
            failed += 1
            _err(f"{f}: {rep.reason}")
    return 1 if failed else 0


# --------------------------------------------------------------------------- #
# write-shader
# --------------------------------------------------------------------------- #
def cmd_write_shader(args) -> int:
    if args.ports:
        from funkbox.gl.ports import PORTS

        d = _shaders_dir()
        d.mkdir(parents=True, exist_ok=True)
        for name, src in PORTS.items():
            (d / f"{name}.frag").write_text(src, encoding="utf-8", newline="\n")
            print(f"wrote shaders/{name}.frag")
        return 0
    if not args.name or not args.file:
        raise UsageError("give NAME and --file SOURCE.frag (or --ports)")
    import re

    if not re.match(r"^[a-z0-9_\-]{1,40}$", args.name):
        raise UsageError(f"bad shader name {args.name!r}: use 1-40 chars of a-z 0-9 _ - (no paths, no dots)")
    source = Path(args.file).read_text(encoding="utf-8-sig")
    from funkbox.gl.context import create_context
    from funkbox.gl.loopcheck import validate_loop
    from funkbox.gl.recipe import Layer, Recipe2, Settings2
    from funkbox.gl.shader import ShaderSource

    src = ShaderSource(source, name=args.name)
    res = src.compile(create_context())
    if not res.ok:
        for e in res.errors:
            _err(f"{args.file}:{e['line'] or '?'}: {e['message']}")
        _err("not saved")
        return 1
    if not args.no_check and not src.no_loopcheck:
        rep = validate_loop(
            Recipe2(settings=Settings2(width=160, height=160, seed=1), palette="vapor", layers=[Layer(source=source)]),
            size=160,
        )
        print(f"loop check: {'OK' if rep.ok else 'FAIL'} - {rep.reason}")
        if not rep.ok:
            _err("not saved: it does not loop (animate with iPhase * integer, or loopNoise); --no-check saves anyway")
            return 1
    dest = _shaders_dir() / f"{args.name}.frag"
    dest.parent.mkdir(parents=True, exist_ok=True)
    existed = dest.exists()
    dest.write_text(source, encoding="utf-8", newline="\n")
    print(f"{'overwrote' if existed else 'saved'} {dest}")
    return 0


# --------------------------------------------------------------------------- #
# import-glsl
# --------------------------------------------------------------------------- #
_LICENCE_FILES = ("LICENSE", "THIRD_PARTY_NOTICES.md", "credit.md")


def _study_root(src: Path) -> Path | None:
    """The nearest folder above ``src`` that holds the project's LICENSE (the study's repository root)."""
    for d in [src.resolve().parent, *src.resolve().parents]:
        if (d / "LICENSE").is_file():
            return d
    return None


def cmd_import_glsl(args) -> int:
    import re

    from funkbox.loops import glsl_import

    src = Path(args.src)
    if not src.is_file():
        raise UsageError(f"no such file: {src}")
    root = Path(args.licenses).resolve() if args.licenses else _study_root(src)
    if root is None or not (root / "LICENSE").is_file():
        raise UsageError("no LICENSE found above the study: give --licenses DIR (the source repository's root)")
    name = args.name or re.sub(r"[^a-z0-9_]+", "_", src.stem.lower()).strip("_")
    if not re.match(r"^[a-z0-9_\-]{1,40}$", name):
        raise UsageError(f"bad shader name {name!r}: use 1-40 chars of a-z 0-9 _ - (give --name)")
    licence_text = (root / "LICENSE").read_text(encoding="utf-8")
    holder = re.search(r"Copyright \(c\)[^\n]*", licence_text)
    licence = "MIT, " + (holder.group(0).strip() if holder else "see LICENSE")
    try:
        label = src.resolve().relative_to(root).as_posix()
    except ValueError:
        label = src.name
    try:
        imp = glsl_import.rewrite(
            src.read_text(encoding="utf-8-sig"), source=label, period=args.period, licence=licence
        )
    except glsl_import.NotAStudy as e:
        _err(f"{src}: {e}")
        return 1
    for n in imp.notes:
        print(f"  {n}")
    source = imp.text
    from funkbox.gl.context import create_context
    from funkbox.gl.loopcheck import validate_loop
    from funkbox.gl.recipe import Layer, Recipe2, Settings2
    from funkbox.gl.shader import ShaderSource

    res = ShaderSource(source, name=name).compile(create_context())
    if not res.ok:
        for e in res.errors:
            _err(f"{src} (rewritten): line {e['line'] or '?'}: {e['message']}")
        _err("not saved")
        return 1
    if not args.no_check:
        rep = validate_loop(
            Recipe2(settings=Settings2(width=160, height=160, seed=1), palette="vapor", layers=[Layer(source=source)]),
            size=160,
        )
        print(f"loop check: {'OK' if rep.ok else 'FAIL'} - {rep.reason}")
        if not rep.ok:
            _err("not saved: it does not loop over one period; check --period against the study's own cycle")
            return 1
    d = _shaders_dir()
    lic = d / "licenses" / root.name
    lic.mkdir(parents=True, exist_ok=True)
    for f in _LICENCE_FILES:  # verbatim; .txt so their relative links to the upstream repo are not doc links here
        if (root / f).is_file():
            (lic / (Path(f).stem + ".txt")).write_text(
                (root / f).read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
            )
    dest = d / f"{name}.frag"
    dest.write_text(source, encoding="utf-8", newline="\n")
    print(f"saved {dest}  (licence and notices: {lic})")
    return 0


# --------------------------------------------------------------------------- #
# building a recipe from the command line
# --------------------------------------------------------------------------- #
def _parse_post(items: list[str] | None):
    from funkbox.gl.recipe import PostPass
    from funkbox.gl.shader import ShaderSource

    post_dir = Path(__file__).resolve().parents[1] / "gl" / "post"
    out = []
    for it in items or []:
        name, eq, val = it.partition("=")
        f = post_dir / f"{name}.frag"
        if not f.exists():
            raise UsageError(f"unknown post pass {name!r}; have {sorted(x.stem for x in post_dir.glob('*.frag'))}")
        params: dict = {}
        if eq:
            declared = ShaderSource.from_file(f).params
            if not declared:
                raise UsageError(f"post pass {name!r} takes no value")
            try:
                v = float(val)
            except ValueError:
                raise UsageError(f"--post {it!r}: value must be a number") from None
            params[declared[0].name[2:]] = int(v) if v == int(v) and declared[0].type == "int" else v
        out.append(PostPass(name, params))
    return out


def _scale(w: int, h: int, size: int) -> tuple[int, int]:
    """Longest side = size, aspect preserved."""
    if w >= h:
        return size, max(2, round(size * h / w))
    return max(2, round(size * w / h)), size


#: --set keys a style replaces (its palette and post passes), so setting them as well would be silently lost
_STYLED_KEYS = ("palette", "posterize", "halftone", "chroma", "scanlines", "vignette", "grain")


def _finish(rec, args, size: tuple[int, int] | None = None):
    """Dress the recipe in --style (scaled to ``size``, default the recipe's), then let --palette/--post win."""
    from funkbox.gl.recipe import PALETTES

    if args.style:
        rec = apply_style(rec, args.style, size)
    if args.palette:
        rec.palette = args.palette
    if args.post:
        rec.post = _parse_post(args.post)
    if rec.palette not in PALETTES:
        raise UsageError(f"unknown palette {rec.palette!r}; have {sorted(PALETTES)}")
    return rec


def _build_recipe(args, *, finish: bool = True):
    """The recipe the source args describe. ``finish=False`` leaves style/palette/post to the caller, for commands
    that change the render size afterwards (a style's pixel sizes follow the size)."""
    from funkbox.gl.recipe import Layer, Recipe2, Settings2, TextSpec, load_recipe
    from funkbox.loops import presets

    if args.recipe and args.shader:
        raise UsageError("use --recipe or --shader, not both")
    if args.set and (args.recipe or args.shader):
        raise UsageError("--set overrides a named look; with --recipe/--shader edit the recipe instead")
    if args.style and args.set and (lost := sorted({s.partition("=")[0] for s in args.set} & set(_STYLED_KEYS))):
        raise UsageError(f"--style replaces {', '.join(lost)}; drop them from --set, or use --palette / --post")
    seed = args.seed if args.seed is not None else 1
    if args.recipe:
        rec = load_recipe(args.recipe)
        label = Path(args.recipe).stem
    elif args.shader:
        # The CLI user owns their files: read the .frag here (no folder fence) and inline it.
        sp = Path(args.shader)
        if not sp.is_file():
            raise UsageError(f"shader file not found: {args.shader}")
        rec = Recipe2(
            settings=Settings2(),
            layers=[Layer(type="shader", shader=sp.as_posix(), source=sp.read_text(encoding="utf-8-sig"))],
        )
        rec.base_dir = str(Path.cwd())
        label = sp.stem
    else:
        d = presets.look(args.preset, seed, args.text or "", args.set, random=args.random)
        rec = presets.look_recipe(d)
        rec.settings = Settings2(seed=seed)
        label = "random" if args.random else args.preset
    st = rec.settings
    if args.seed is not None:
        st.seed = args.seed
    if args.size:
        st.width, st.height = _scale(st.width, st.height, args.size)
    for k in ("width", "height", "fps", "seconds"):
        if getattr(args, k, None):
            setattr(st, k, getattr(args, k))
    if getattr(args, "audio", None):
        from funkbox.gl.audio import wav_duration

        ap_ = Path(args.audio)
        if not ap_.is_file():
            raise UsageError(f"audio file not found: {args.audio}")
        st.audio = ap_.resolve().as_posix()
        if not getattr(args, "seconds", None):
            st.seconds = round(wav_duration(ap_), 3)
    if args.cycles is not None:
        rec.cycles = args.cycles
    if args.text and (args.recipe or args.shader):
        rec.text = TextSpec(text=args.text, wobble=6.0)
    return (_finish(rec, args) if finish else rec), label


def _default_out() -> Path:
    return config.get().out


def cmd_still(args) -> int:
    from PIL import Image

    from funkbox.gl.engine import Engine

    if args.canvas:  # a poster-sized still of a shader (was stills_cli.py still)
        if not args.shader:
            raise UsageError("--canvas needs --shader SOURCE.frag")
        from funkbox.stills import api

        paths, r = api.funk_still(str(Path(args.shader).resolve()), args.t, args.canvas, args.name or "", args.out)
        print(api.describe(r))
        for k, v in paths.items():
            print(f"{k}: {v}")
        return 0
    rec, _ = _build_recipe(args)
    out = Path(args.out) if args.out else _default_out() / "still.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    eng = Engine(rec.settings.width, rec.settings.height)
    try:
        arr = eng.render_at_t(rec, args.t)
    finally:
        eng.release()
    Image.fromarray(arr).save(out)
    print(out)
    return 0


def cmd_sheet(args) -> int:
    from PIL import Image, ImageDraw

    from funkbox.gl.engine import Engine
    from funkbox.gl.recipe import resample_params
    from funkbox.loops.presets import parse_seeds
    from funkbox.media import font

    rec, label = _build_recipe(args, finish=False)
    seeds = parse_seeds(args.seeds)
    pals: list[str] = []
    if args.palettes:  # one look and one seed, a tile per palette
        from funkbox.loops.presets import parse_palettes

        try:
            pals = parse_palettes(args.palettes)
        except ValueError as e:
            raise UsageError(str(e)) from None
        seeds = [args.seed if args.seed is not None else seeds[0]] * len(pals)
    st = rec.settings
    tw, th = _scale(st.width, st.height, min(max(st.width, st.height), args.tile))
    out = Path(args.out) if args.out else _default_out() / f"{label}-sheet.png"
    eng = Engine(tw, th)
    tiles = []
    try:
        for k, s in enumerate(seeds):
            r = copy.deepcopy(rec)
            if args.random and not pals and not (args.recipe or args.shader):  # a whole new look per seed
                from funkbox.loops import presets

                r = presets.preset_recipe(seed=s, text=args.text or "", random=True, width=tw, height=th)
            r = _finish(r, args, (tw, th))
            if pals:
                r.palette = pals[k]
            r.settings.seed = s
            if not args.keep_params:  # resample params per seed
                resample_params(r)
            im = Image.fromarray(eng.render_at_t(r, args.t))
            ImageDraw.Draw(im).text(
                (8, 6),
                f"{pals[k]} (seed {s})" if pals else f"seed {s}",
                font=font(max(12, eng.h // 18)),
                fill="#ffffff",
                stroke_width=2,
                stroke_fill="#000000",
            )
            tiles.append(im)
    finally:
        eng.release()
    cols = max(1, min(args.cols, len(tiles)))
    rows = math.ceil(len(tiles) / cols)
    sheet = Image.new("RGB", (cols * eng.w, rows * eng.h), "#000")
    for k, im in enumerate(tiles):
        sheet.paste(im, ((k % cols) * eng.w, (k // cols) * eng.h))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(out)
    return 0


def cmd_fits(args) -> int:
    import json

    from funkbox.loops.fits import check, passed

    path = Path(args.file)
    if not path.is_file():
        raise UsageError(f"{path}: no such file")
    try:
        rules = check(path, args.target)
    except ValueError as e:
        _err(str(e))
        return 1
    if args.json:
        print(
            json.dumps(
                {"file": str(path), "target": args.target, "ok": passed(rules), "rules": [r.__dict__ for r in rules]},
                indent=2,
            )
        )
    else:
        for r in rules:
            print(r.line())
        print(f"{path.name}: {'fits' if passed(rules) else 'does not fit'} --target {args.target}")
    return 0 if passed(rules) else 1


def cmd_extend(args) -> int:
    from funkbox.loops.extend import LARGE_BYTES, audio_seconds, extend, human_bytes, projected_bytes

    if args.minutes is not None and args.seconds is not None:
        raise UsageError("give --minutes or --seconds, not both")
    secs = args.minutes * 60 if args.minutes is not None else args.seconds
    src = Path(args.file)
    out = Path(args.out) if args.out else src.with_name(f"{src.stem}-extended.mp4")
    audio = Path(args.audio) if args.audio else None
    try:
        if src.is_file() and (secs is not None or (audio is not None and audio.is_file())):
            length = secs if secs is not None else audio_seconds(audio)
            est = projected_bytes(src, length, audio=audio is not None, bitrate=args.bitrate)
            hint = "" if args.bitrate or est <= LARGE_BYTES else "; --bitrate 8M re-encodes the loop once to shrink it"
            print(f"size: about {human_bytes(est)}{hint}")
        res = extend(src, out, seconds=secs, audio=audio, force=args.force, bitrate=args.bitrate)
    except ValueError as e:
        _err(str(e))
        return 1
    print(res.seam)
    if res.wraps:
        print(f"the loop point comes back {res.wraps} times in {res.seconds:g} s")
    tail = f", audio {res.audio}" if res.audio else ""
    rate = f", loop re-encoded at {res.bitrate}" if res.bitrate else ""
    print(f"{res.path}: {res.seconds:g} s, the loop {res.repeats:.1f} times, {human_bytes(res.size_bytes)}{rate}{tail}")
    return 0


def cmd_render(args) -> int:
    from funkbox.gl.encode import render_recipe
    from funkbox.gl.loopcheck import loop_check_entry, validate_loop

    rec, label = _build_recipe(args, finish=False)
    target = getattr(args, "target", None)
    if target:
        from funkbox.loops.targets import apply_target

        if args.gif or args.no_mp4 or args.webm or args.apng:
            raise UsageError(f"--target {target} delivers an MP4; drop --gif / --webm / --apng / --no-mp4")
        if args.size and not (args.width or args.height):  # --size keeps the target's shape, not the look's
            from funkbox.loops.targets import TARGETS

            rec.settings.width, rec.settings.height = _scale(*TARGETS[target].default_size, args.size)
        try:
            apply_target(
                rec.settings,
                target,
                explicit_size=bool(args.size or args.width or args.height),
                explicit_seconds=bool(args.seconds),
                length_fixed=bool(args.audio_loop or rec.settings.audio),
            )
        except ValueError as e:
            raise UsageError(str(e)) from None
    if args.preview:
        from funkbox.loops.preview import apply_preview

        if args.audio_loop:
            raise UsageError("--preview is silent and 2 s long; drop --audio-loop")
        try:
            apply_preview(rec)
        except ValueError as e:
            raise UsageError(str(e)) from None
    rec = _finish(rec, args)
    name = args.name or f"{label}-s{rec.settings.seed}"
    if args.preview:
        from funkbox.loops.preview import preview_name

        name = preview_name(name)
    out_dir = Path(args.out_dir) if args.out_dir else _default_out()
    section = None
    if args.audio_loop:
        from funkbox.loops import audioloop

        if not rec.settings.audio:
            raise UsageError("--audio-loop needs --audio TRACK.wav (or a recipe with settings.audio)")
        if args.seconds:
            raise UsageError("--audio-loop sets the length (a whole number of bars); use --audio-bars, not --seconds")
        try:
            section = audioloop.apply(
                rec, out_dir, name, start=args.audio_start, bars=args.audio_bars, meter=args.audio_meter
            )
        except ValueError as e:
            raise UsageError(str(e)) from None
        print(section.line())
    if target and not args.preview:  # a preview is 2 s on purpose, shorter than the target allows
        from funkbox.loops.targets import check_seconds

        try:
            check_seconds(rec.settings.seconds, target)
        except ValueError as e:
            raise UsageError(str(e)) from None
    skip_for_audio = bool(rec.settings.audio) and not rec.settings.audio_loop
    if skip_for_audio:
        _err(
            "warning: audio set; the loop check is skipped. A whole track does not loop: "
            "add --audio-loop to cut a section that does."
        )
    rep = None
    if not args.no_check and not skip_for_audio:
        rep = validate_loop(rec)
        if not rep.ok:
            _err(f"loop check failed: {rep.reason}")
            return 1
        if rep.reason.startswith("static"):
            _err(f"warning: {rep.reason}")
    res = render_recipe(
        rec,
        out_dir,
        name,
        mp4=not args.no_mp4,
        gif=args.gif,
        png=not args.no_png,
        gif_width=args.gif_width,
        loop_check=loop_check_entry(rep, "audio" if skip_for_audio else "no_check"),
        audio_section=section.to_dict() if section else None,
        preview=args.preview,
        webm=args.webm,
        apng=args.apng,
        blur=args.blur,
    )
    print(res.timing_line())
    for k, p in res.paths.items():
        print(f"  {k:<4} {p}")
    return 0


def cmd_rig(args) -> int:
    from funkbox.loops.rig import run_rig

    return run_rig(Path(args.out), size=args.size, seconds=args.seconds, fps=args.fps)


def cmd_export_html(args) -> int:
    from funkbox.loops.webexport import export_html

    rec, label = _build_recipe(args)
    out = Path(args.out) if args.out else _default_out() / f"{args.name or label}.html"
    try:
        path = export_html(rec, out, title=args.name or label, drop_post=args.drop_post)
    except ValueError as e:
        _err(str(e))
        return 1
    st = rec.settings
    print(f"{path}: one {st.seconds:g} s loop, played live with WebGL2 at the page's size (open it in a browser)")
    return 0


def _add_source_args(p: argparse.ArgumentParser, *, render: bool = False) -> None:
    p.add_argument("--preset", default="liquid-disco", help="a named look (see: loop list)")
    p.add_argument("--random", action="store_true", help="a whole random look from --seed")
    p.add_argument("--recipe", help="v2 recipe .json (or a funk v1 sidecar .json)")
    p.add_argument("--shader", help="build a one-layer recipe from this .frag")
    p.add_argument(
        "--set", nargs="*", metavar="KEY=VAL", help="override a look: kaleido=8 palette=toxic chroma=6 (presets only)"
    )
    p.add_argument("--seed", type=int)
    p.add_argument("--size", type=int, help="longest side in px (aspect preserved)")
    p.add_argument("--palette")
    p.add_argument("--cycles", type=int)
    p.add_argument("--post", nargs="*", metavar="NAME[=VAL]", help="post passes, e.g. chroma=4 grain=0.03 scanlines")
    p.add_argument("--text")
    p.add_argument("--style", choices=list_styles(), help="a style pack: its palette and post passes (see: loop list)")
    if render:
        p.add_argument("--fps", type=int)
        p.add_argument("--seconds", type=float)
        p.add_argument("--audio", help="WAV file: drives iAudio/iChannel3 and is muxed into the mp4")
        p.add_argument("--width", type=int)
        p.add_argument("--height", type=int)


def add_cli(sub) -> None:
    ap = sub.add_parser(
        "loop",
        help="seamless shader loops: list, render, still, sheet, check, write-shader",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    lsub = ap.add_subparsers(
        dest="verb", required=True, metavar="{list,render,still,sheet,check,fits,extend,export-html,write-shader,rig}"
    )
    lsub.add_parser("list", help="presets, shaders, palettes, blend modes").set_defaults(fn=cmd_list)

    c = lsub.add_parser("check", help="compile + loop-check shaders")
    c.add_argument("files", nargs="+")
    c.add_argument("--size", type=int, default=192)
    c.add_argument("--fps", type=int, default=30)
    c.add_argument("--seconds", type=float, default=4.0)
    c.add_argument("--seed", type=int, default=1)
    c.set_defaults(fn=cmd_check)

    ft = lsub.add_parser(
        "fits", help="check a finished video file against a --target's rules and that it loops without a jump"
    )
    ft.add_argument("file", help="the video file (any MP4, made with funkbox or not)")
    ft.add_argument("--target", required=True, choices=_target_names())
    ft.add_argument("--json", action="store_true", help="print the result as JSON")
    ft.set_defaults(fn=cmd_fits)

    ex = lsub.add_parser(
        "extend", help="repeat a seamless loop into a long video (no re-encode), optionally under one audio file"
    )
    ex.add_argument("file", help="the loop (an MP4; its seam is checked first)")
    ex.add_argument("--minutes", type=float, help="length of the long video")
    ex.add_argument("--seconds", type=float, help="length of the long video, in seconds")
    ex.add_argument("--audio", help="one continuous audio file under the whole video; sets the length if none is given")
    ex.add_argument("--force", action="store_true", help="repeat a clip even if it jumps at the join")
    ex.add_argument(
        "--bitrate", help="re-encode the short loop once at this bitrate (e.g. 8M, 2500k) before repeating it"
    )
    ex.add_argument("-o", "--out", help="output file (default: <loop>-extended.mp4 next to it)")
    ex.set_defaults(fn=cmd_extend)

    s = lsub.add_parser("still", help="one frame to a PNG")
    _add_source_args(s, render=True)
    s.add_argument("--t", type=float, default=0.25, help="loop position 0..1")
    s.add_argument("-o", "--out", help="output file (with --canvas: output folder)")
    s.add_argument(
        "--canvas", help="poster size preset (square, story, landscape ...): render --shader as a poster still"
    )
    s.add_argument("--name", help="with --canvas: output name")
    s.set_defaults(fn=cmd_still)

    h = lsub.add_parser("sheet", help="contact sheet across seeds (or across palettes with --palettes)")
    _add_source_args(h)
    h.add_argument("--seeds", default="1-9")
    h.add_argument(
        "--palettes",
        help="a tile per palette instead of per seed: 'ice,gold,sunset' or 'all'; one seed (--seed, else the first "
        "of --seeds), so only the colours change",
    )
    h.add_argument("--cols", type=int, default=3)
    h.add_argument("--t", type=float, default=0.25)
    h.add_argument("--tile", type=int, default=360, help="max tile side in px")
    h.add_argument(
        "--keep-params", action="store_true", help="keep the recipe's explicit params instead of resampling per seed"
    )
    h.add_argument("-o", "--out")
    h.set_defaults(fn=cmd_sheet)

    r = lsub.add_parser("render", help="render a seamless loop (mp4 + png + json; --gif for a GIF)")
    _add_source_args(r, render=True)
    r.add_argument(
        "--audio-loop",
        action="store_true",
        help="cut a 3-8 s section of whole bars from --audio, crossfaded at the wrap, so the loop check stays on",
    )
    r.add_argument("--audio-start", type=float, metavar="SECONDS", help="start the section at the beat nearest this")
    r.add_argument("--audio-bars", type=int, metavar="N", help="bars in the section (default: chosen, 3-8 s)")
    r.add_argument("--audio-meter", type=int, default=4, metavar="BEATS", help="beats per bar (default 4)")
    r.add_argument(
        "--target",
        choices=_target_names(),
        help="deliver for a place: canvas = Spotify Canvas (9:16, 720x1280 by default, 3-8 s, MP4); square = 1:1 "
        "(1080x1080 by default, length unchanged, MP4); signage / signage-portrait = a store screen (16:9 1920x1080 "
        "or 9:16 1080x1920 by default, 15-30 s, MP4); a size or length you give is checked against it",
    )
    r.add_argument(
        "--preview",
        action="store_true",
        help="a moving preview, not the final render: 2 s, 448 px short side, 12 fps, name gets -preview; "
        "the loop check still runs",
    )
    r.add_argument("--name")
    r.add_argument("--out-dir", help="default: $FUNK_OUT or <funkbox>/out")
    r.add_argument("--no-mp4", action="store_true")
    r.add_argument(
        "--gif",
        action="store_true",
        help="also write a GIF (off by default: on busy/grainy loops it is ~10x slower than the mp4 and ~10 MB)",
    )
    r.add_argument("--no-gif", action="store_true", help=argparse.SUPPRESS)  # v1 name; GIF is off by default now
    r.add_argument("--no-png", action="store_true")
    r.add_argument("--no-check", action="store_true", help="skip the automatic loop check")
    r.add_argument("--gif-width", type=int, default=400)
    r.add_argument("--webm", action="store_true", help="also write a VP9 .webm (made from the mp4)")
    r.add_argument("--apng", action="store_true", help="also write a looping .apng (silent, made from the mp4)")
    r.add_argument(
        "--blur",
        type=int,
        default=1,
        metavar="N",
        help="motion blur: average N sub-frames per frame (1-16, default 1 = off; renders N times slower)",
    )
    r.set_defaults(fn=cmd_render)

    g = lsub.add_parser("rig", help="render the fixed quality-rig loops into a folder, with a scores.csv to fill in")
    g.add_argument("--out", required=True, help="folder for the MP4/PNG/JSON files and scores.csv (not committed)")
    g.add_argument("--size", type=int, help="longest side in px (default: each entry's own)")
    g.add_argument("--seconds", type=float)
    g.add_argument("--fps", type=int)
    g.set_defaults(fn=cmd_rig)

    eh = lsub.add_parser(
        "export-html",
        help="write the loop as one self-contained .html page that plays it live (WebGL2), at any size",
    )
    _add_source_args(eh)
    eh.add_argument("--seconds", type=float, help="loop length (default: the recipe's)")
    eh.add_argument("--drop-post", action="store_true", help="leave post passes out instead of refusing the loop")
    eh.add_argument("--name", help="page title and default file name")
    eh.add_argument("-o", "--out", help="output .html (default: $FUNK_OUT/<name>.html)")
    eh.set_defaults(fn=cmd_export_html)

    w = lsub.add_parser("write-shader", help="compile, loop-check and save shaders/NAME.frag (or --ports)")
    w.add_argument("name", nargs="?")
    w.add_argument("--file", help="the GLSL source to save")
    w.add_argument("--no-check", action="store_true")
    w.add_argument("--ports", action="store_true", help="rewrite shaders/{plasma,moire,warp,tunnel,blobs,rings}.frag")
    w.set_defaults(fn=cmd_write_shader)
    im = lsub.add_parser(
        "import-glsl",
        help="import one numbered study (e.g. gokayfem/glsl-studies, MIT) as a loop shader, with its licence",
    )
    im.add_argument("src", help="the study's .glsl file (a numbered study with its own main)")
    im.add_argument("--name", help="shader name (default: the file name)")
    im.add_argument("--period", type=float, default=3.0, help="the study's own time cycle in seconds (default 3)")
    im.add_argument(
        "--licenses", help="the source repository's root, for LICENSE and the notices (default: found above SRC)"
    )
    im.add_argument("--no-check", action="store_true", help="save without the loop check")
    im.set_defaults(fn=cmd_import_glsl)
