"""The one funkbox command line: ``python -m funkbox <area> <verb>`` (or ``python funkbox.py ...``).

    funkbox loop    list | render | still | sheet | check | write-shader
    funkbox reel    validate | storyboard | still | render | beats | cutout | setup-models
    funkbox project new | list | ingest | set-product | brand | set-brand | propose-copy | approve-copy
                    | copy-diff | auto | render | shortcuts
    funkbox poster  presets | preview | render | vary | export-ora | ora-check
    funkbox image   generate | restyle | upscale | edit
    funkbox apps    status | start | stop
    funkbox doctor  GL, ffmpeg, models, FastSD/GIMP paths and the resolved config (--bench: time this machine)
    funkbox serve   the MCP server (stdio)
    funkbox catalog write docs/catalog.json from the MCP registry (--check only verifies it)

Each area module exposes ``add_cli(subparsers)``; this file only wires them together. On Linux with no display
FUNK_GL_BACKEND defaults to egl. Exit codes: 0 ok, 1 failure (message on stderr), 2 bad usage.
"""

from __future__ import annotations

import argparse
import sys


def cmd_doctor(args) -> int:
    from funkbox import config

    cfg = config.get()
    print("CONFIG (env var, then funkbox.toml, then default)")
    for row in cfg.describe():
        print("  " + row)
    problems = 0

    def line(ok: bool | None, what: str, detail: str) -> None:
        nonlocal problems
        if ok:
            mark = "ok  "
        elif ok is None:
            mark = "--  "
        else:
            mark = "FAIL"
        problems += ok is False
        print(f"  {mark} {what:<12} {detail}")

    print("\nCHECKS")
    try:
        from funkbox.gl import context as gl_context
        from funkbox.gl import hints

        probes = gl_context.probe()
        working = [p for p in probes if p.ok]
        for p in probes:  # a failed variant is a diagnostic unless nothing works
            if p.ok:
                status = True
            elif working:
                status = None
            else:
                status = False
            line(status, "GL " + p.label, p.detail)
        if working:
            line(True, "OpenGL", "software only: renders work but are slower" if working[0].software else "GPU")
        else:
            hint = hints.install_hint([p.detail for p in probes])
            line(False, "OpenGL", hint or "could not create an OpenGL 3.3 context")
    except Exception as e:  # noqa: BLE001
        line(False, "OpenGL", f"{type(e).__name__}: {e}")
    try:
        from funkbox.media import ffmpeg_exe

        line(True, "ffmpeg", str(ffmpeg_exe()))
    except Exception as e:  # noqa: BLE001
        line(False, "ffmpeg", str(e))
    try:
        from funkbox.reel import models

        for key, v in models.status().items():
            line(
                True if v["ready"] else None,
                f"model {key}",
                ("ready" if v["ready"] else "not installed (funkbox reel setup-models)") + f"; licence {v['license']}",
            )
    except Exception as e:  # noqa: BLE001
        line(None, "models", f"{type(e).__name__}: {e}")
    line(
        True if cfg.fastsd_dir.exists() else None,
        "FastSD",
        f"{cfg.fastsd_dir}" + ("" if cfg.fastsd_dir.exists() else " (not installed)"),
    )
    line(
        True if cfg.gimp_mcp_dir.exists() else None,
        "gimp-mcp",
        f"{cfg.gimp_mcp_dir}" + ("" if cfg.gimp_mcp_dir.exists() else " (not installed)"),
    )
    from funkbox.video import rife

    line(True if rife.program() else None, "RIFE", str(rife.program() or f"{cfg.rife_dir} (not installed)"))
    line(True if cfg.gimp_exe else None, "GIMP", cfg.gimp_exe or "not found")
    line(None, "image tools", "stub (STUDIO_FAKE_SD)" if cfg.fake_sd else "FastSD")
    if getattr(args, "bench", False):
        print("\nBENCH")
        try:
            from funkbox.gl import bench

            res = bench.run(frames=args.bench_frames)
            print(bench.report(res, video_seconds=getattr(args, "bench_seconds", 20.0)))
        except Exception as e:  # noqa: BLE001
            line(False, "bench", f"{type(e).__name__}: {e}")
    return 1 if problems else 0


def cmd_serve(args) -> int:
    from funkbox import server

    server.serve()
    return 0


def cmd_catalog(args) -> int:
    from funkbox import catalog

    if args.check:
        if catalog.is_current(args.out):
            print(f"ok: {args.out} matches the MCP registry")
            return 0
        print(f"error: {args.out} is out of date; run: python -m funkbox catalog", file=sys.stderr)
        return 1
    catalog.write(args.out)
    print(f"wrote {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="funkbox", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="area", required=True, metavar="AREA")
    from funkbox.loops import cli as loops_cli
    from funkbox.music import cli as music_cli
    from funkbox.reel import cli as reel_cli
    from funkbox.stills import cli as stills_cli
    from funkbox.studio import apps, images
    from funkbox.video import cli as video_cli

    loops_cli.add_cli(sub)
    reel_cli.add_cli(sub)
    stills_cli.add_cli(sub)  # poster + image edit
    images.add_cli(sub)  # image generate/restyle/upscale (same `image` group)
    apps.add_cli(sub)
    music_cli.add_cli(sub)
    video_cli.add_cli(sub)
    doc = sub.add_parser("doctor", help="GL info, ffmpeg, models, FastSD/GIMP paths, config")
    doc.add_argument(
        "--bench",
        action="store_true",
        help="also time a few 1080x1920 frames on this machine and estimate a 20 s Short's render",
    )
    doc.add_argument("--bench-frames", type=int, default=30, metavar="N", help="frames to time (default 30)")
    doc.add_argument(
        "--bench-seconds",
        type=float,
        default=20.0,
        metavar="S",
        help="length of the video to estimate, in seconds (default 20)",
    )
    doc.set_defaults(fn=cmd_doctor)
    sub.add_parser("serve", help="run the MCP server (stdio)").set_defaults(fn=cmd_serve)
    from pathlib import Path

    from funkbox import catalog

    cat = sub.add_parser("catalog", help="write docs/catalog.json from the MCP registry")
    cat.add_argument("--out", type=Path, default=catalog.CATALOG_PATH, help="where to write the catalog")
    cat.add_argument("--check", action="store_true", help="verify the file instead of writing it")
    cat.set_defaults(fn=cmd_catalog)
    return ap


def _fail(e: Exception) -> int:
    from funkbox.gl.shader import ShaderError
    from funkbox.loops.cli import UsageError
    from funkbox.reel.schema import ReelError
    from funkbox.stills.schema import PosterError

    if isinstance(e, UsageError):
        print(f"usage error: {e}", file=sys.stderr)
        return 2
    if isinstance(e, (ReelError, PosterError)):
        for m in e.errors:
            print(f"error: {m}", file=sys.stderr)
        return 1
    if isinstance(e, ShaderError):
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:  # argparse: --help is 0, bad usage is 2
        return int(e.code) if isinstance(e.code, int) else 2
    try:
        return int(args.fn(args) or 0)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001
        return _fail(e)


if __name__ == "__main__":
    sys.exit(main())
