"""`source.hide`: regions of an image or video source are blurred out before framing, motion and captions, so a
generated picture whose lettering came out garbled can be used with the real words on top as an audited caption."""

import json

import numpy as np
import pytest
from PIL import Image

from conftest import make_plain_reel
from funkbox.reel import framing, render
from funkbox.reel.validate import load_reel, validate

RECT = [0.25, 0.25, 0.5, 0.25]  # x, y, w, h: a band across the middle of the picture


def _noise(path, w=270, h=480):
    """Fine black/white noise: unreadable once blurred, so a hidden region shows up as a drop in contrast."""
    rng = np.random.default_rng(3)
    Image.fromarray((rng.integers(0, 2, (h, w, 1)) * 255).repeat(3, 2).astype(np.uint8)).save(path)
    return path


def _reel(demo, source, motion=None):
    d = make_plain_reel(demo)
    d["settings"] = {"width": 270, "height": 480, "fps": 10, "safe_area": "none"}
    shot = dict(d["shots"][0])
    shot["source"] = source
    shot["motion"] = motion or {"type": "none"}
    shot.pop("product", None)
    shot.pop("caption", None)
    shot["duration"] = 1.0
    d["shots"] = [shot]
    d.pop("formats", None)
    return d


def _band(fr, rect=RECT):
    h, w = fr.shape[:2]
    x, y, rw, rh = rect
    return fr[int(y * h) + 4 : int((y + rh) * h) - 4, int(x * w) + 4 : int((x + rw) * w) - 4]


# ------------------------------------------------------------------ the blur itself
def test_hide_regions_blurs_inside_and_leaves_the_rest_untouched(tmp_path):
    im = Image.open(_noise(tmp_path / "n.png"))
    out = np.asarray(framing.hide_regions(im, [tuple(RECT)])).astype(float)
    src = np.asarray(im).astype(float)
    assert _band(out).std() < 0.25 * _band(src).std()  # the noise (lettering, say) is gone
    assert out.mean() == pytest.approx(src.mean(), abs=8)  # the colours stay: grey, not a black box
    outside = np.ones(src.shape[:2], bool)
    outside[120:240, 67:203] = False  # the rect, in pixels, with the edge rows/cols included
    assert np.array_equal(out[outside], src[outside])


def test_hide_regions_takes_an_array_and_several_rects():
    rng = np.random.default_rng(0)
    arr = (rng.integers(0, 2, (100, 200, 3)) * 255).astype(np.uint8)
    out = np.asarray(framing.hide_regions(arr, [(0.0, 0.0, 0.2, 0.2), (0.8, 0.8, 0.2, 0.2)])).astype(float)
    assert out[:20, :40].std() < 0.3 * arr[:20, :40].std()
    assert out[80:, 160:].std() < 0.3 * arr[80:, 160:].std()
    assert np.array_equal(out[30:70, 60:140], arr[30:70, 60:140])


# ------------------------------------------------------------------ the shot list
def test_hide_parses_on_image_and_video_sources(demo):
    reel = load_reel(_reel(demo, {"image": "inputs/brand/logo.png", "hide": [RECT, [0, 0, 1, 0.1]]}), demo)
    assert reel.shots[0].source.hide == (tuple(RECT), (0.0, 0.0, 1.0, 0.1))
    assert framing.needs_windowing(reel.shots[0].source, reel.shots[0].motion)  # a video takes the CPU path


@pytest.mark.parametrize(
    "source, msg",
    [
        ({"color": "#102030", "hide": [RECT]}, "only an image or video source"),
        ({"image": "inputs/brand/logo.png", "hide": []}, "non-empty list"),
        ({"image": "inputs/brand/logo.png", "hide": [[0.5, 0.5, 0.6, 0.2]]}, "inside the source"),
        ({"image": "inputs/brand/logo.png", "hide": [[0.1, 0.1, 0, 0.2]]}, "inside the source"),
        ({"image": "inputs/brand/logo.png", "hide": [[0.1, 0.1, 0.2]]}, "[x, y, w, h]"),
        ({"image": "inputs/brand/logo.png", "hide": [[0.1, 0.1, 0.2, True]]}, "[x, y, w, h]"),
    ],
)
def test_validate_rejects_a_bad_hide(demo, source, msg):
    rep = validate(_reel(demo, source), demo)
    assert not rep.ok and any(msg in e and ".hide" in e for e in rep.errors), rep.errors


# ------------------------------------------------------------------ rendered frames and the audit
@pytest.mark.parametrize(
    "motion",
    [
        {"type": "none"},  # GL camera path
        {"type": "frame", "from": [0, 0, 1, 1], "to": [0, 0, 1, 1]},  # CPU framing path
    ],
)
def test_a_hidden_region_is_blurred_in_the_rendered_frame(demo, gl, motion):
    _noise(demo / "hide_noise.png")
    plain = _reel(demo, {"image": "hide_noise.png"}, motion)
    hidden = _reel(demo, {"image": "hide_noise.png", "hide": [RECT]}, motion)
    frames = []
    for d in (plain, hidden):
        plan = render.prepare(d, demo)
        r = render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480, depth_mode="off")
        try:
            frames.append(r.frame(0).astype(float))
        finally:
            r.release()
    a, b = frames
    assert _band(b).std() < 0.3 * _band(a).std()
    assert b[400:470].std() == pytest.approx(a[400:470].std(), rel=0.05)  # below the rect: the same picture


def test_the_text_audit_lists_what_was_hidden(demo, gl, work):
    _noise(demo / "hide_noise.png")
    d = _reel(demo, {"image": "hide_noise.png", "hide": [RECT]})
    render.render_reel(d, "hidden", base_dir=demo, out_dir=work, audit=True, with_audio=False)
    doc = json.loads((work / "hidden.text_audit.json").read_text(encoding="utf-8"))
    assert doc["hidden"] == [{"shot": d["shots"][0]["id"], "rects": [RECT]}]
    render.render_reel(
        _reel(demo, {"image": "hide_noise.png"}), "plain", base_dir=demo, out_dir=work, audit=True, with_audio=False
    )
    assert "hidden" not in json.loads((work / "plain.text_audit.json").read_text(encoding="utf-8"))


def test_a_hidden_region_is_blurred_in_a_video_source(demo, gl):
    from funkbox import media

    if media.ffmpeg_exe() is None:
        pytest.skip("needs ffmpeg")
    rng = np.random.default_rng(5)
    frames = ((rng.integers(0, 2, (480, 270, 1)) * 255).repeat(3, 2).astype(np.uint8) for _ in range(10))
    media.encode(frames, 270, 480, 10, demo / "hide_clip", mp4=True, gif=False, poster=False)
    out = []
    for src in ({"video": "hide_clip.mp4"}, {"video": "hide_clip.mp4", "hide": [RECT]}):
        plan = render.prepare(_reel(demo, src), demo)
        r = render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480, depth_mode="off")
        try:
            out.append(r.frame(2).astype(float))
        finally:
            r.release()
    assert _band(out[1]).std() < 0.3 * _band(out[0]).std()
