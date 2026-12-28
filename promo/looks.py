#!/usr/bin/env python3
"""Render a look (one shader file) as a loop for today's promo, at the day's tempo, checked for a clean seam.

    python promo/looks.py $DAY my_look --still     # four small frames in one picture: LOOK at it, fix, repeat
    python promo/looks.py $DAY my_look             # assets/look-my_look.mp4, 1080x1920, 4 beats long
    python promo/looks.py $DAY my_look --beats 8   # slower or longer motion; --seed N for another variation
    python promo/looks.py $DAY my_look --style papercraft  # a style pack: its palette and post passes
    python promo/looks.py $DAY my_look --relief 0.6  # gives the flat shapes volume (the relief pass, 0 to 1)

A look is a fragment shader with `vec4 effect(vec2 p)` (docs/loops.md, "Shader contract"). The day's own looks are
written to $DAY/looks/NAME.frag, which the state repo keeps; the ones in promo/looks/ are worked examples and
stand-ins. Animate with whole multiples of iPhase and with iBeat (iBeat.x runs 0 to 1 within a beat, iBeat.z counts
beats), so the picture hits the day's song and still loops. A loop whose seam jumps is refused: fix the shader.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / "promo" / "looks"
SIZE = (1080, 1920)
STILL_TIMES = (0.02, 0.27, 0.52, 0.77)


class LookError(RuntimeError):
    pass


def bundled() -> list[str]:
    return sorted(p.stem for p in BUNDLED.glob("*.frag"))


def find(day: Path, name: str) -> tuple[Path, bool]:
    """(shader file, whether it is the day's own)."""
    own = day / "looks" / f"{name}.frag"
    if own.is_file():
        return own, True
    if (BUNDLED / f"{name}.frag").is_file():
        return BUNDLED / f"{name}.frag", False
    raise LookError(f"no look {name!r}: write {own}, or use one of {', '.join(bundled())}")


def recipe(
    shader: Path,
    bpm: float,
    beats: int,
    seed: int,
    size: tuple[int, int] = SIZE,
    relief: float = 0.0,
    style: str = "",
) -> dict:
    post = [{"name": "grain", "amount": 0.02}]
    if relief:  # volume from brightness, no depth model needed (funkbox/gl/post/relief.frag)
        post.insert(0, {"name": "relief", "strength": float(relief)})
    doc = {
        "version": 2,
        "settings": {
            "width": size[0],
            "height": size[1],
            "fps": 30,
            "seconds": round(beats * 60 / bpm, 4),
            "seed": seed,
            "beats": beats,
        },
        "palette": {"name": "vapor", "cycles": 1},
        "layers": [{"type": "shader", "shader": str(shader)}],
        "post": post,
    }
    if style:  # the pack replaces palette and post; --relief still applies on top
        if str(ROOT) not in sys.path:  # run as `python promo/looks.py`, only promo/ is on the path
            sys.path.insert(0, str(ROOT))
        from funkbox.gl.recipe import Recipe2
        from funkbox.loops.styles import apply_style

        styled = apply_style(Recipe2.from_dict(doc), style).to_dict()
        doc["palette"] = styled["palette"]
        doc["settings"] = styled["settings"]  # a pack may hold its drawings (draw_fps)
        doc["post"] = post[:-1] + styled["post"]  # keep relief (first), drop the default grain
    return doc


def _funkbox(day: Path, *args: str) -> None:
    env = {"FUNK_INPUTS": str(day.parent), "FUNK_OUT": str(day.parent), **os.environ}
    r = subprocess.run([sys.executable, "-m", "funkbox", *args], cwd=ROOT, capture_output=True, text=True, env=env)
    if r.returncode:
        raise LookError((r.stderr or r.stdout).strip()[-1500:])


def day_bpm(day: Path) -> float:
    try:
        return float(json.loads((day / "assets.json").read_text(encoding="utf-8"))["bpm"])
    except (OSError, ValueError, KeyError) as e:
        raise LookError(f"{day}/assets.json has no bpm: run promo/assets.py first (looks follow the song)") from e


def _write_recipe(day: Path, name: str, doc: dict) -> Path:
    out = day / "assets" / f"look-{name}.recipe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return out


def still(
    day: Path, name: str, bpm: float, beats: int = 4, seed: int = 7, relief: float = 0.0, style: str = ""
) -> Path:
    """Four moments of the look side by side (assets/look-NAME.png): cheap enough to redo after every edit."""
    from PIL import Image

    shader, _ = find(day, name)
    rec = _write_recipe(day, name, recipe(shader, bpm, beats, seed, (360, 640), relief, style))
    sheet = Image.new("RGB", (360 * len(STILL_TIMES), 640))
    for i, t in enumerate(STILL_TIMES):
        f = rec.with_name(f"_{name}-still{i}.png")
        _funkbox(day, "loop", "still", "--recipe", str(rec), "--t", str(t), "-o", str(f))
        with Image.open(f) as im:
            sheet.paste(im.convert("RGB"), (360 * i, 0))
        f.unlink()
    out = day / "assets" / f"look-{name}.png"
    sheet.save(out)
    return out


def render(
    day: Path,
    name: str,
    bpm: float,
    beats: int = 4,
    seed: int = 7,
    size: tuple[int, int] = SIZE,
    relief: float = 0.0,
    style: str = "",
) -> dict:
    """Render assets/look-NAME.mp4 and return its assets.json entry."""
    shader, own = find(day, name)
    rec = _write_recipe(day, name, recipe(shader, bpm, beats, seed, size, relief, style))
    a = day / "assets"
    _funkbox(day, "loop", "render", "--recipe", str(rec), "--no-png", "--name", f"look-{name}", "--out-dir", str(a))
    side = json.loads((a / f"look-{name}.json").read_text(encoding="utf-8"))
    seam = side.get("loop_check") or {}
    if seam.get("status") != "ok":
        raise LookError(f"look {name}: the loop check says {seam}; every motion must repeat in whole turns")
    who = "written for today" if own else "a bundled look (promo/looks/)"
    return {
        "id": f"look-{name}",
        "kind": "video",
        "path": f"assets/look-{name}.mp4",
        "note": f"shader loop, {who}, {beats} beats at {bpm:g} BPM, seed {seed}, seam checked"
        + (f", relief {relief:g}" if relief else "")
        + (f", style {style}" if style else ""),
        "seconds": side["settings"]["seconds"],
        "look": name,
        "new": own,
    }


def register(day: Path, entry: dict) -> None:
    p = day / "assets.json"
    man = json.loads(p.read_text(encoding="utf-8"))
    man["assets"] = [x for x in man["assets"] if x["id"] != entry["id"]] + [entry]
    p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("day")
    ap.add_argument("name")
    ap.add_argument("--beats", type=int, default=4, choices=(4, 8, 16))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--still", action="store_true", help="four small frames in one PNG instead of the loop")
    ap.add_argument("--relief", type=float, default=0.0, help="0 to 1: gives flat shapes volume (default off)")
    ap.add_argument(
        "--style", default="", help="a style pack (templates/styles): papercraft, print, tape, gloss, handdrawn"
    )
    x = ap.parse_args()
    d = Path(x.day).resolve()
    try:
        if x.still:
            print(still(d, x.name, day_bpm(d), x.beats, x.seed, x.relief, x.style))
        else:
            got = render(d, x.name, day_bpm(d), x.beats, x.seed, relief=x.relief, style=x.style)
            register(d, got)
            print(json.dumps(got, indent=2))
    except LookError as e:
        sys.exit(f"looks: {e}")
