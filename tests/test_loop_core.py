"""``funkbox loop`` and the ``loop_*`` MCP tools share one core (loops/core.py): the same input gives the same result."""

import json

import numpy as np
import pytest
from PIL import Image

from funkbox import config
from funkbox.cli import main
from funkbox.loops import core, tools

LOOPS = "vec4 effect(vec2 p) { return vec4(0.5 + 0.5 * sin(p.x * 3.0 + iPhase), 0.0, 0.5, 1.0); }\n"
JUMPS = "vec4 effect(vec2 p) { return vec4(fract(iTime * 0.37), 0.0, 0.5, 1.0); }\n"
STATIC = "vec4 effect(vec2 p) { return vec4(p.x, p.y, 0.5, 1.0); }\n"


@pytest.fixture
def out(work, gl, monkeypatch):
    monkeypatch.setattr(tools, "on_gl", lambda fn, *a, **k: fn(*a, **k))  # share the test's GL thread
    return config.funk_out()


def pixels(path):
    return np.asarray(Image.open(path).convert("RGB"))


def saved(result):
    """The path a loop_sheet call reports."""
    return result[0].splitlines()[0].removeprefix("saved ")


def test_the_cli_and_the_tool_draw_the_same_sheet(out, capsys):
    argv = ["loop", "sheet", "--preset", "liquid-disco", "--tile", "300", "--seeds", "1-4", "--cols", "2", "--t", "0.5"]
    assert main([*argv, "--keep-params", "-o", str(out / "cli.png")]) == 0
    mcp = tools.loop_sheet(look="liquid-disco", seeds="1-4", cols=2, t=0.5, keep_params=True)
    assert np.array_equal(pixels(out / "cli.png"), pixels(saved(mcp)))
    assert pixels(out / "cli.png").shape == (600, 600, 3)


def test_keep_params_t_and_cols_change_the_tool_sheet_and_its_file(out):
    layer = {"type": "shader", "shader": "shaders/voronoi_pop.frag", "params": {"u_scale": 3.0}}
    base = {"recipe": {"layers": [layer]}, "seeds": "1-4"}
    paths = [saved(tools.loop_sheet(**base, **kw)) for kw in ({}, {"keep_params": True}, {"t": 0.5}, {"cols": 4})]
    assert len(set(paths)) == 4, "a different sheet must not overwrite the first"
    plain, kept, later, wide = (pixels(p) for p in paths)
    assert plain.shape == kept.shape == later.shape == (600, 900, 3) and wide.shape == (300, 1200, 3)
    assert not np.array_equal(plain, kept) and not np.array_equal(plain, later)


def test_the_tool_keeps_its_16_tile_limit_and_the_cli_has_none(out):
    assert "between 1 and 16" in tools.loop_sheet(look="op-art", seeds="1-17")
    argv = ["loop", "sheet", "--preset", "op-art", "--seeds", "1-17", "--tile", "32", "-o", str(out / "many.png")]
    assert main(argv) == 0 and (out / "many.png").is_file()


def test_the_tool_keeps_its_size_length_and_rate_limits(out):
    recipe = tools.presets_mod.PRESETS["op-art"]
    for key, value, want in (("width", 1082, "width/height"), ("seconds", 21, "seconds"), ("fps", 61, "fps")):
        r = json.loads(json.dumps(recipe))
        r["settings"][key] = value
        assert want in tools.loop_render(r, name="big")


@pytest.mark.parametrize("source, code, word", [(LOOPS, 0, "OK"), (JUMPS, 1, "FAIL"), (STATIC, 0, "OK")])
def test_both_front_ends_give_a_shader_the_same_verdict(out, monkeypatch, capsys, source, code, word):
    from funkbox.loops import cli

    monkeypatch.setattr(tools, "_shaders_dir", lambda: out / "mcp")
    monkeypatch.setattr(cli, "_shaders_dir", lambda: out / "cli")
    out.mkdir(parents=True, exist_ok=True)
    (out / "in.frag").write_text(source, encoding="utf-8")
    assert main(["loop", "write-shader", "mine", "--file", str(out / "in.frag")]) == code
    printed = capsys.readouterr()
    said = tools.loop_write_shader("mine", source)[0]
    line = next(ln for ln in said.splitlines() if ln.startswith("loop check:"))
    assert f"loop check: {word}" in line and line in printed.out
    assert (core.STATIC_HINT in said) == (core.STATIC_HINT in printed.err) == (source == STATIC)
    assert (out / "mcp" / "mine.frag").exists() == (out / "cli" / "mine.frag").exists() == (code == 0)


def test_a_loop_that_jumps_is_not_rendered(out):
    rec = core.shader_recipe(JUMPS)
    res, rep = core.render_loop(rec, out, "jump")
    assert res is None and not rep.ok and not (out / "jump.mp4").exists()
    rec.settings.seconds, rec.settings.fps = 0.5, 10
    res, rep = core.render_loop(rec, out, "jump", check=False)
    sidecar = json.loads((out / "jump.json").read_text(encoding="utf-8"))
    assert rep is None and (out / "jump.mp4").exists()
    assert sidecar["loop_check"] == {"status": "skipped", "reason": "no_check"}
