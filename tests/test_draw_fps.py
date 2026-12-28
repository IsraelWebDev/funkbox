"""settings.draw_fps: held drawings, as in hand-drawn animation, and the sketch pass that redraws each one."""

from __future__ import annotations

import numpy as np
import pytest

from funkbox import cli
from funkbox.gl.encode import blurred_frame
from funkbox.gl.engine import Engine
from funkbox.gl.loopcheck import validate_loop
from funkbox.gl.recipe import PostPass, Recipe2
from funkbox.loops import presets, styles

SZ = 96


@pytest.fixture(scope="module")
def eng():
    e = Engine(SZ, SZ)
    yield e
    e.release()


def look(draw_fps=0.0, *, fps=30, seconds=1.0, post=()):
    r = presets.preset_recipe("liquid-disco", 3, width=SZ, fps=fps, seconds=seconds, text="HI")
    r.settings.draw_fps, r.post = draw_fps, [PostPass(n, {}) for n in post]
    return r


def changes(eng, rec):
    fr = [eng.render(rec, i) for i in range(rec.settings.frames)]
    return [i for i in range(1, len(fr)) if (fr[i] != fr[i - 1]).any()], fr


def test_each_drawing_is_held_text_and_grain_included(eng):
    at, _ = changes(eng, look(10, post=("grain",)))
    assert at == list(range(3, 30, 3))  # ten drawings, three frames each


def test_off_or_faster_than_the_video_changes_nothing(eng):
    plain = look()
    for d in (30, 60):
        assert (eng.render(look(d), 7) == eng.render(plain, 7)).all()
    assert "draw_fps" not in plain.to_dict()["settings"]


def test_a_held_loop_passes_the_loop_check_and_a_broken_one_does_not(eng):
    rep = validate_loop(look(10), engine=eng)
    assert rep.ok and rep.reason == "seamless", rep.reason
    bad = look(10)
    bad.layers[0].shader = None
    bad.layers[0].params = {}
    bad.layers[0].source = "vec4 effect(vec2 p) { return vec4(vec3(fract(iTime * 0.37)), 1.0); }"
    assert not validate_loop(bad, engine=eng).ok


@pytest.mark.parametrize("seconds, fps, want", [(4, 30, 40), (0.05, 30, 1), (4, 8, 32)])
def test_drawings_per_loop(seconds, fps, want):
    r = look(10, fps=fps, seconds=seconds)
    assert r.settings.drawings == (want if want < r.settings.frames else r.settings.frames)


def test_motion_blur_does_not_mix_two_drawings(eng):
    rec = look(10)
    assert (blurred_frame(eng, rec, 3, 30, 8) == eng.render(rec, 3)).all()


@pytest.mark.parametrize("bad", [-1, 61, True, "10"])
def test_a_bad_draw_fps_is_refused(bad):
    d = look().to_dict()
    d["settings"]["draw_fps"] = bad
    with pytest.raises(ValueError, match="draw_fps"):
        Recipe2.from_dict(d)


def test_the_lines_boil_even_when_the_picture_stands_still(eng):
    rec = styles.apply_style(look(), "handdrawn")
    rec.text, rec.cycles = None, 0
    rec.layers[0].shader = None
    rec.layers[0].params = {}
    rec.layers[0].source = "vec4 effect(vec2 p) { return vec4(vec3(step(length(p), 0.6)), 1.0); }"
    at, fr = changes(eng, rec)
    assert at == list(range(3, 30, 3))
    assert np.abs(fr[0].astype(int) - fr[3].astype(int)).mean() < 12  # the line moves, the drawing stays
    rep = validate_loop(rec, engine=eng)
    assert rep.ok, rep.reason


def test_the_cli_flag_wins_over_the_pack(tmp_path):
    import json

    out = tmp_path / "x"
    args = ["loop", "render", "--style", "handdrawn", "--draw-fps", "5", "--size", "96", "--seconds", "1"]
    assert cli.main([*args, "--out", str(out), "--name", "a"]) == 0
    side = json.loads(next(out.glob("a*.json")).read_text(encoding="utf-8"))
    assert side.get("recipe", side)["settings"]["draw_fps"] == 5
    assert cli.main([*args[:4], "--draw-fps", "99"]) == 2


def test_the_web_page_holds_the_same_drawings():
    from funkbox.loops import webexport

    src = webexport._PAGE
    assert "u.drawings" in src
