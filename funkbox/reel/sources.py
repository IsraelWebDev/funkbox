"""Sources ledger: what every shot of a reel was made from, written down at render time.

A render with ``audit`` saves ``<name>.sources.json`` next to the text audit: one row per shot (and the end card)
with its time span, the source file, its kind, trim and loop, the file's sha256, and an ``origin`` read from a
sidecar when funkbox left one beside the file. A seamless loop rendered by funkbox has its recipe beside it
(``loop.mp4`` + ``loop.json``), so its row names the shader, the seed and the seam check; any file without a sidecar
is ``"supplied"``: funkbox did not make it and does not guess how it was made. ``funkbox reel sources`` prints the
same rows as a table without rendering, so a creator can write an honest "what made this" note under a post.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from funkbox.config import resolve_path

from .schema import Reel


def _sha256(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def loop_origin(path: Path) -> str | None:
    """The origin of a file funkbox's loop renderer made, read from the recipe it writes beside the video
    (``<stem>.json`` with shader layers). None when there is no such sidecar."""
    side = path.with_suffix(".json")
    if side == path or not side.is_file():
        return None
    try:
        doc = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("layers"), list):
        return None
    shaders = [
        str(ly.get("shader"))
        for ly in doc["layers"]
        if isinstance(ly, dict) and ly.get("type") == "shader" and ly.get("shader")
    ]
    if not shaders:
        return None
    out = f"shader loop: {', '.join(shaders)}"
    seed = (doc.get("settings") or {}).get("seed") if isinstance(doc.get("settings"), dict) else None
    if seed is not None:
        out += f", seed {seed}"
    check = doc.get("loop_check")
    if isinstance(check, dict) and check.get("reason"):
        out += f", seam: {check['reason']}"
    return out


def shot_row(shot, span, fps: float, base_dir) -> dict:
    """One ledger row: where the shot sits in the video and what it was made from."""
    src = shot.source
    row = {
        "shot": shot.id,
        "start_s": round(span.start_frame / fps, 3),
        "end_s": round(span.end_frame / fps, 3),
        "kind": src.kind,
    }
    if src.kind in ("image", "video"):
        row["file"] = src.value
        try:
            path = resolve_path(src.value, base_dir)
        except FileNotFoundError:  # listed, not hashed: the ledger never stops a render (validate reports it)
            path = None
        row["sha256"] = _sha256(path) if path else None
        if src.trim:
            row["trim"] = list(src.trim)
        if src.loop:
            row["loop"] = True
        row["origin"] = (loop_origin(path) if path else None) or "supplied"
    elif src.kind == "color":
        row["origin"] = f"solid colour {src.value}"
    elif src.kind == "funk2":
        row["file"] = src.value
        row["origin"] = "shader recipe, rendered with the reel"
    elif src.kind == "grid":
        row["origin"] = "grid of other sources"
    if getattr(shot, "product", None) is not None:
        row["overlay"] = "product overlay"
    return row


def sources_ledger(reel: Reel, spans, fps: float) -> dict:
    """The ledger document (without the reel name): one row per shot, then the end card."""
    shots = {s.id: s for s in reel.shots}
    rows = []
    for sp in spans:
        if sp.kind == "end":
            rows.append(
                {
                    "shot": sp.id,
                    "start_s": round(sp.start_frame / fps, 3),
                    "end_s": round(sp.end_frame / fps, 3),
                    "kind": "end_card",
                    "origin": f"end card template {reel.end_card.template}" if reel.end_card else "end card",
                }
            )
        elif sp.id in shots:
            rows.append(shot_row(shots[sp.id], sp, fps, reel.base_dir))
    return {"fps": fps, "shots": rows}


def write_sources(reel: Reel, spans, fps: float, name: str, out_dir: str | Path) -> dict:
    """Write ``<name>.sources.json`` and return ``{"path"}``."""
    doc = {"reel": name, **sources_ledger(reel, spans, fps)}
    path = Path(out_dir) / f"{name}.sources.json"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return {"path": str(path)}


def table(doc: dict) -> list[str]:
    """The ledger as printable lines: time span, shot, file (or kind) and origin."""
    lines = []
    for r in doc["shots"]:
        what = r.get("file") or r["kind"]
        lines.append(f"{r['start_s']:6.2f}-{r['end_s']:6.2f}s  {r['shot']:<12} {what}  ({r['origin']})")
    return lines
