"""Reel stills as OpenRaster: one layer per visible element, merged image equal to the still PNG."""

from pathlib import Path

import numpy as np
from PIL import Image

from funkbox.reel import render
from funkbox.stills.ora import recomposite, validate_ora

from conftest import make_plain_reel

#: merged image vs. the reel still: mean absolute difference per channel, and the largest single-channel difference.
#: Overlay alpha is recovered from 8-bit renders over black and white, so a level or two of rounding are expected.
MEAN_TOL = 0.05  # measured on the demo reel: at most 0.007
MAX_TOL = 3  # measured: 2


def _renderer(demo):
    plan = render.prepare(make_plain_reel(demo), demo)
    return plan, render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480, depth_mode="off")


def test_ora_layers_validate_and_match_still(demo, gl, work):
    plan, r = _renderer(demo)
    names_seen: set[str] = set()
    try:
        for span in plan.spans:
            shot = span.id
            local_t = 1.0  # past any transition into the shot
            path = work / f"{shot}.ora"
            r.still_ora(shot, local_t, path)
            info = validate_ora(path)
            assert (info["w"], info["h"]) == (270, 480)
            names = [lay["name"] for lay in info["layers"]][::-1]  # bottom first
            assert names[0] in ("source", "end_card")
            names_seen.update(names)
            local = min(int(round(local_t * r.fps)), span.end_frame - span.start_frame - 1)
            want = r.shot_frame(span, local)
            merged = np.asarray(Image.open(_merged(path)).convert("RGB"), np.int16)
            diff = np.abs(merged - want.astype(np.int16))
            assert diff.mean() <= MEAN_TOL, (shot, diff.mean())
            assert diff.max() <= MAX_TOL, (shot, diff.max())
            assert np.abs(recomposite(path)[..., :3].astype(np.int16) - merged).max() <= 1
    finally:
        r.release()
    assert {"source", "caption", "end_card"} <= names_seen
    assert "product" in names_seen


def test_ora_matches_the_still_png_when_there_is_no_transition(demo, gl, work):
    plan, r = _renderer(demo)
    try:
        first = plan.spans[0].id
        r.still_ora(first, 0.8, work / "a.ora")
        png = r.still(first, 0.8)
    finally:
        r.release()
    merged = np.asarray(Image.open(_merged(work / "a.ora")).convert("RGB"), np.int16)
    assert np.abs(merged - png.astype(np.int16)).mean() <= MEAN_TOL


def _merged(path):
    import io
    import zipfile

    with zipfile.ZipFile(path) as z:
        return io.BytesIO(z.read("mergedimage.png"))


def test_cli_still_ora_flag(demo, gl, work):
    import json
    import subprocess
    import sys

    reel = demo / "plain_ora.reel.json"
    reel.write_text(json.dumps(make_plain_reel(demo)))
    out = work / "cli.ora"
    root = Path(__file__).resolve().parents[2]
    p = subprocess.run(
        [
            sys.executable,
            "-m",
            "funkbox",
            "reel",
            "still",
            str(reel),
            "--shot",
            "s3",
            "--t",
            "1.0",
            "--ora",
            "-o",
            str(out),
        ],
        capture_output=True,
        text=True,
        cwd=root,
    )
    assert p.returncode == 0, p.stderr[-500:]
    names = [lay["name"] for lay in validate_ora(out)["layers"]]
    assert names[-1] == "source" and "caption" in names
