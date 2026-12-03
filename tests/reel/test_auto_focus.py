"""`"focus": "auto"` on a video source: the cover crop centres on where the clip changes (reel activity)."""

import json

import numpy as np
import pytest

from funkbox import media

pytestmark = pytest.mark.skipif(media.ffmpeg_exe() is None, reason="needs ffmpeg")

FORMATS = [{"id": "tall", "width": 270, "height": 480}, {"id": "wide", "width": 480, "height": 270}]


def _clip(path, box=(560, 120, 200, 120), w=960, h=540, n=24, still=False):
    """A dark 'desktop' with one 'window' (x, y, w, h in pixels) whose content changes every frame."""
    x, y, bw, bh = box
    rng = np.random.default_rng(1)

    def frames():
        for i in range(n):
            f = np.full((h, w, 3), 30, np.uint8)
            if not still:
                k = (i % 4 + 1) * bh // 5
                f[y : y + k, x : x + bw] = rng.integers(100, 255, (k, bw, 1), dtype=np.uint8)
            yield f

    media.encode(frames(), w, h, 12, path.with_suffix(""), mp4=True, gif=False, poster=False)
    return path


def _reel(demo, clip_name, focus="auto", formats=None):
    d = json.loads((demo / "demo.reel.json").read_text())
    d["settings"] = {"width": 270, "height": 480, "fps": 10, "safe_area": "none"}
    shot = dict(d["shots"][0])
    shot["source"] = {"video": clip_name, "focus": focus}
    shot["motion"] = {"type": "none"}
    d["shots"] = [shot]
    d.pop("formats", None)
    if formats:
        d["formats"] = formats
    return d


def test_auto_focus_centres_on_the_changing_window(demo):
    from funkbox.reel.validate import load_reel

    _clip(demo / "af_screen.mp4")
    reel = load_reel(_reel(demo, "af_screen.mp4"), demo)
    src = reel.shots[0].source
    assert src.focus_auto
    fx, fy = src.focus
    assert fx == pytest.approx((560 + 100) / 960, abs=0.03)  # the window's centre, not the frame's (0.5)
    assert 120 / 540 <= fy <= 240 / 540


def test_auto_focus_applies_in_every_format_and_validate_prints_it(demo):
    from funkbox.reel.validate import load_reel, validate

    _clip(demo / "af_screen.mp4")
    d = _reel(demo, "af_screen.mp4", formats=FORMATS)
    plain = load_reel(d, demo).shots[0].source.focus
    for fid in ("tall", "wide"):
        assert load_reel(d, demo, fmt=fid).shots[0].source.focus == plain
    rep = validate(d, demo)
    assert rep.info["auto_focus"] == {d["shots"][0]["id"]: plain}
    assert 'focus "auto"' in rep.text() and json.dumps(list(plain)) in rep.text()


def test_a_per_format_override_can_ask_for_auto(demo):
    from funkbox.reel.validate import load_reel

    _clip(demo / "af_screen.mp4")
    d = _reel(demo, "af_screen.mp4", focus=[0.5, 0.5], formats=FORMATS)
    d["shots"][0]["formats"] = {"tall": {"source": {"focus": "auto"}}}
    assert load_reel(d, demo, fmt="wide").shots[0].source.focus == (0.5, 0.5)
    tall = load_reel(d, demo, fmt="tall").shots[0].source
    assert tall.focus_auto and tall.focus[0] > 0.6


def test_a_still_clip_stays_centred_with_a_warning(demo):
    from funkbox.reel.validate import load_reel

    _clip(demo / "af_still.mp4", still=True)
    reel = load_reel(_reel(demo, "af_still.mp4"), demo)
    assert reel.shots[0].source.focus is None
    assert any('focus "auto" found no change' in w for w in reel.warnings)


def test_auto_needs_a_video_source(demo):
    from funkbox.reel.schema import ReelError
    from funkbox.reel.validate import load_reel

    d = _reel(demo, "af_screen.mp4")
    d["shots"][0]["source"] = {"image": "inputs/shots/shot1.png", "focus": "auto"}
    with pytest.raises(ReelError) as e:
        load_reel(d, demo)
    assert any('"auto" needs a video source' in m for m in e.value.errors)


def test_a_bad_focus_value_is_still_an_error(demo):
    from funkbox.reel.schema import ReelError
    from funkbox.reel.validate import load_reel

    _clip(demo / "af_screen.mp4")
    with pytest.raises(ReelError):
        load_reel(_reel(demo, "af_screen.mp4", focus="left"), demo)
