"""``funkbox loop rig --out DIR``: render a fixed set of loops for the team to score.

``rig.json`` lists the entries (a look or a recipe, a seed, a note on what to look for). Each one goes through the
normal ``loop render`` path with the loop check on and lands in DIR as MP4, PNG poster and JSON sidecar. DIR/scores.csv
gets one row per entry with empty columns to fill in. Only entry ids are printed, never the look settings or text.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

RIG_FILE = Path(__file__).with_name("rig.json")
ROOT = Path(__file__).resolve().parents[2]
SCORE_COLUMNS = ["id", "note", "loop_seam", "motion", "colour", "comment"]
_ID = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,39}$")


def load_rig(path: Path = RIG_FILE) -> list[dict]:
    """The entries of the rig file, checked: unique ids, one source each, an integer seed, a note."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError("rig file needs a non-empty 'entries' list")
    seen: set[str] = set()
    for e in entries:
        eid = e.get("id") if isinstance(e, dict) else None
        if not isinstance(eid, str) or not _ID.match(eid):
            raise ValueError(f"bad entry id {eid!r}")
        if eid in seen:
            raise ValueError(f"duplicate entry id {eid!r}")
        seen.add(eid)
        if sum(k in e for k in ("look", "recipe", "random")) != 1:
            raise ValueError(f"{eid}: give exactly one of look, recipe, random")
        if type(e.get("seed")) is not int:
            raise ValueError(f"{eid}: seed must be an integer")
        if not isinstance(e.get("note"), str) or not e["note"].strip():
            raise ValueError(f"{eid}: needs a note on what to look for")
        if not isinstance(e.get("set", []), list):
            raise ValueError(f"{eid}: set must be a list of key=value strings")
    return entries


def _argv(e: dict, out_dir: Path, size: int | None, seconds: float | None, fps: int | None) -> list[str]:
    a = ["loop", "render", "--seed", str(e["seed"]), "--name", e["id"], "--out-dir", str(out_dir)]
    if "recipe" in e:
        a += ["--recipe", str(ROOT / e["recipe"])]
    elif e.get("random"):
        a += ["--random"]
    else:
        a += ["--preset", e["look"]]
    if e.get("set"):
        a += ["--set", *e["set"]]
    for flag, val in (("--size", size), ("--seconds", seconds), ("--fps", fps)):
        if val:
            a += [flag, str(val)]
    return a


def run_rig(out_dir: Path, size: int | None = None, seconds: float | None = None, fps: int | None = None) -> int:
    """Render every entry into out_dir and write scores.csv. Returns 0, or 1 if any entry failed."""
    from funkbox.loops import cli

    entries = load_rig()
    out_dir.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(prog="rig")
    cli.add_cli(parser.add_subparsers())
    failed = []
    for e in entries:
        print(f"rig {e['id']}")
        try:
            rc = cli.cmd_render(parser.parse_args(_argv(e, out_dir, size, seconds, fps)))
        except Exception as ex:  # noqa: BLE001 - one bad entry must not stop the others
            cli._err(f"{e['id']}: {type(ex).__name__}")
            rc = 1
        if rc:
            failed.append(e["id"])
    with open(out_dir / "scores.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(SCORE_COLUMNS)
        for e in entries:
            w.writerow([e["id"], e["note"], "", "", "", ""])
    print(f"rig: {len(entries) - len(failed)}/{len(entries)} rendered; scores: {out_dir / 'scores.csv'}")
    if failed:
        cli._err("rig failed: " + ", ".join(failed))
    return 1 if failed else 0
