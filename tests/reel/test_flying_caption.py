"""`caption.fly`: a caption slides in from a frame edge and settles. Only its position moves; the typed text (the
sprite's pixels) and the text audit are the same as for a caption that stays put."""

import json

import numpy as np
import pytest

from conftest import make_plain_reel
from funkbox.reel import captions, render
from funkbox.reel.validate import load_reel, validate

W, H = 270, 480


def _sprite(x=40, y=300, w=190, h=60):
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 3] = 255
    rgba[..., 0] = 200
    return captions.Sprite(rgba=rgba, x=x, y=y)


@pytest.mark.parametrize("direction", ["left", "right", "up", "down"])
def test_flown_starts_off_frame_and_settles_at_its_place(direction):
    spr = _sprite()
    start = captions.flown(spr, direction, 0.0, 0.6, W, H)
    end = captions.flown(spr, direction, 0.6, 0.6, W, H)
    h, w = spr.rgba.shape[:2]
    off = {
        "left": start.x + w <= 0,
        "right": start.x >= W,
        "up": start.y + h <= 0,
        "down": start.y >= H,
    }[direction]
    assert off, (direction, start.x, start.y)
    assert (end.x, end.y) == (spr.x, spr.y)
    assert captions.flown(spr, direction, 5.0, 0.6, W, H).x == spr.x  # holds after it has landed
    assert np.array_equal(end.rgba, spr.rgba)  # the pixels, i.e. the text, never change


def test_the_slide_is_monotonic_and_eases_out():
    spr = _sprite()
    xs = [captions.flown(spr, "right", t, 0.6, W, H).x for t in np.linspace(0, 0.6, 13)]
    assert all(a >= b for a, b in zip(xs, xs[1:]))  # moves toward its place only
    steps = np.diff(xs)
    assert abs(steps[0]) > abs(steps[-1])  # fast at first, then settles


def test_none_leaves_the_sprite_alone():
    spr = _sprite()
    assert captions.flown(spr, "none", 0.0, 0.6, W, H) is spr


def _caption_reel(demo, **cap):
    d = make_plain_reel(demo)
    d["settings"] = {"width": W, "height": H, "fps": 10, "safe_area": "none"}
    shot = dict(d["shots"][0])
    shot["caption"] = {"copy_id": "hook", "style": "red-box", "reveal": "none", "anchor": "top", **cap}
    shot["duration"] = 2.0
    d["shots"] = [shot]
    d.pop("formats", None)
    return d


def test_fly_parses_and_rejects_bad_values(demo):
    reel = load_reel(_caption_reel(demo, fly="left", fly_seconds=0.8), demo)
    c = reel.shots[0].caption
    assert (c.fly, c.fly_seconds) == ("left", 0.8)
    assert load_reel(_caption_reel(demo), demo).shots[0].caption.fly == "none"
    assert not validate(_caption_reel(demo, fly="sideways"), demo).ok
    assert not validate(_caption_reel(demo, fly="right", fly_seconds=0), demo).ok


def test_a_flying_caption_renders_the_same_text_and_passes_the_audit(demo, gl, work):
    d = _caption_reel(demo, fly="right", fly_seconds=0.5)
    render.render_reel(d, "flying", base_dir=demo, out_dir=work, audit=True, with_audio=False)
    doc = json.loads((work / "flying.text_audit.json").read_text(encoding="utf-8"))
    deck = json.loads((demo / "inputs/brand/copy.json").read_text(encoding="utf-8"))["lines"]
    assert doc["ok"] and not doc["inexact"]
    cap = [e for e in doc["entries"] if e["slot"] == "caption"]
    assert cap and all(e["text"].encode() == deck["hook"]["text"].encode() for e in cap)


def test_the_renderer_moves_the_caption_in_from_the_right(demo, gl):
    d = _caption_reel(demo, fly="right", fly_seconds=0.6)
    plan = render.prepare(d, demo)
    r = render.Renderer(plan.reel, plan.deck, plan.spans, width=W, height=H, depth_mode="off")
    try:
        span = r.span_for_shot(plan.reel.shots[0].id)
        start = round(captions.CAPTION_DELAY * r.fps)  # the frame the caption appears on
        early = r.caption_sprite(span, start)  # just appeared: still off to the right
        late = r.caption_sprite(span, start + round(0.9 * r.fps))  # past the 0.6 s slide: in its place
        assert early is not None and late is not None
        assert early.x > W // 2 and late.x < W // 2
        assert early.drawn == late.drawn and early.drawn  # same typed lines, only the place differs
    finally:
        r.release()
