"""The `relief` post pass: volume from brightness, on any look. `--post relief=VAL` sets its first value (strength)."""

import numpy as np
from PIL import Image

from funkbox.gl import render_recipe
from funkbox.gl.recipe import PostPass
from funkbox.gl.shader import ShaderSource
from funkbox.loops import presets

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
SZ = 96


def _small(**kw):
    return presets.preset_recipe("acid-plasma", 1, width=SZ, fps=10, seconds=1.0, **kw)


def _render(rec, tmp_path, name):
    rec.post = [p for p in rec.post if p.name != "grain"]  # grain is seeded noise; keep the comparison exact
    res = render_recipe(rec, tmp_path, name, mp4=False, gif=False)
    return np.asarray(Image.open(res.paths["png"]).convert("RGB")).astype(int)


def test_relief_declares_strength_first_so_cli_value_sets_it():
    params = ShaderSource.from_file(ROOT / "funkbox" / "gl" / "post" / "relief.frag").params
    assert [p.name for p in params] == ["u_strength", "u_px", "u_angle", "u_elev"]
    assert params[0].type == "float" and params[0].min == 0 and params[0].max == 1


def test_relief_at_zero_strength_is_the_plain_picture(gl, tmp_path):
    plain = _render(_small(), tmp_path, "plain")
    rec = _small()
    rec.post = [*rec.post, PostPass("relief", {"strength": 0.0})]
    out = _render(rec, tmp_path, "zero")
    assert np.abs(out - plain).max() <= 1  # factor is 1 everywhere: only float rounding may differ


def test_relief_changes_a_textured_picture(gl, tmp_path):
    plain = _render(_small(), tmp_path, "plain2")
    rec = _small()
    rec.post = [*rec.post, PostPass("relief", {"strength": 0.8})]
    out = _render(rec, tmp_path, "relief")
    assert out.shape == plain.shape
    assert np.abs(out - plain).mean() > 2  # edges and slopes brighten or darken; this is not a no-op


def test_v1_recipe_key_adds_the_pass_after_scanlines_before_vignette():
    from funkbox.gl.recipe import recipe_from_v1

    v1 = {"v": 1, "effect": "plasma", "palette": "vapor", "relief": 0.6, "relief_angle": 45.0, "vignette": 0.2}
    names = [(p.name, p.params) for p in recipe_from_v1(v1).post]
    assert names == [
        ("relief", {"strength": 0.6, "angle": 45.0}),
        ("vignette", {"amount": 0.2}),
    ]
