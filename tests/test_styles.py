"""Style packs (templates/styles): every pack is valid, loops, and only replaces palette and post."""

from __future__ import annotations

import json

import numpy as np
import pytest

from funkbox.gl.engine import Engine
from funkbox.gl.loopcheck import validate_loop
from funkbox.loops import presets, styles

SZ = 128


@pytest.fixture(scope="module")
def eng():
    e = Engine(SZ, SZ)
    yield e
    e.release()


def small(**kw):
    return presets.preset_recipe("liquid-disco", 3, width=SZ, fps=10, seconds=1.0, text="HI", **kw)


def test_the_shipped_packs():
    assert styles.list_styles() == ["gloss", "handdrawn", "papercraft", "print", "tape"]


@pytest.mark.parametrize("name", styles.list_styles())
def test_a_pack_replaces_only_the_finish(name):
    base = small()
    before = base.to_dict()
    out = styles.apply_style(base, name)
    pack = styles.load_style(name)
    assert out.palette == pack["palette"]
    assert [p.name for p in out.post] == [e["name"] for e in pack["post"]]
    assert out.layers == base.layers and out.text == base.text
    out.settings.draw_fps = base.settings.draw_fps  # the one setting a pack may change
    assert out.settings == base.settings
    assert base.to_dict() == before  # the input is not modified


@pytest.mark.parametrize("name", styles.list_styles())
def test_a_styled_loop_changes_the_picture_and_still_loops(eng, name):
    rec = styles.apply_style(small(), name)
    assert np.abs(eng.render_at_t(rec, 0.3).astype(int) - eng.render_at_t(small(), 0.3).astype(int)).mean() > 5
    rep = validate_loop(rec, engine=eng)
    assert rep.ok, rep.reason


def test_pixel_sizes_follow_the_render_size():
    def cell(size):
        rec = styles.apply_style(small(), "print", (size, size * 2))
        return next(p for p in rec.post if p.name == "halftone").params["cell"]

    assert cell(540) == 7 and cell(1080) == 14
    assert cell(64) == 3  # clamped to the shader's minimum


def test_scaled_params_include_the_shader_defaults():
    rec = styles.apply_style(small(), "tape", (1080, 1920))
    vhs = next(p for p in rec.post if p.name == "vhs")
    assert vhs.params == {"jitter": 6, "bleed": 8}


@pytest.mark.parametrize(
    "pack, message",
    [
        ({"palette": "nope"}, "unknown palette"),
        ({"palette": "acid", "fonts": []}, "unknown key"),
        ({"palette": "acid", "post": [{"name": "nope"}]}, "unknown post pass"),
        ({"palette": "acid", "draw_fps": 90}, "outside 0..60"),
        ({"palette": "acid", "post": [{"name": "grain", "amout": 0.1}]}, "no param"),
        ({"palette": "acid", "post": [{"name": "grain", "amount": 5}]}, "outside"),
    ],
)
def test_a_broken_pack_is_refused(tmp_path, monkeypatch, pack, message):
    (tmp_path / "bad.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setattr(styles, "STYLES_DIR", tmp_path)
    with pytest.raises(ValueError, match=message):
        styles.load_style("bad")


def test_unknown_style():
    with pytest.raises(ValueError, match="unknown style"):
        styles.load_style("nope")


def test_the_command_line_applies_a_style_and_explicit_flags_win(tmp_path, capsys):
    from funkbox import cli

    out = tmp_path / "a.png"
    assert cli.main(["loop", "still", "--style", "papercraft", "--size", "96", "-o", str(out)]) == 0 and out.is_file()
    args = cli.build_parser().parse_args(["loop", "still", "--style", "print", "--palette", "ice", "--post", "grain"])
    from funkbox.loops.cli import _build_recipe

    rec, _ = _build_recipe(args)
    assert rec.palette == "ice" and [p.name for p in rec.post] == ["grain"]
    assert cli.main(["loop", "still", "--style", "print", "--set", "chroma=4", "-o", str(out)]) == 2
    assert "--style replaces chroma" in capsys.readouterr().err


def test_promo_looks_keep_relief_under_a_style():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "promo" / "looks.py"
    spec = importlib.util.spec_from_file_location("promo_looks", path)
    looks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(looks)
    doc = looks.recipe(Path("x.frag"), 120, 4, 1, relief=0.5, style="print")
    assert [p["name"] for p in doc["post"]] == ["relief", "posterize", "halftone", "grain"]
    assert doc["palette"]["name"] == "candy"
    assert [p["name"] for p in looks.recipe(Path("x.frag"), 120, 4, 1)["post"]] == ["grain"]


def test_the_mcp_tools_take_a_style(tmp_path, monkeypatch):
    from funkbox.loops import tools

    monkeypatch.setenv("FUNK_OUT", str(tmp_path))
    monkeypatch.setattr(tools, "on_gl", lambda fn, *a, **k: fn(*a, **k))  # share the test's GL thread
    assert "papercraft" in tools.loop_list()
    styled, plain = (tools.loop_preview(look="liquid-disco", size=96, style=s) for s in ("papercraft", None))
    assert styled[1].data != plain[1].data
    assert "saved" in tools.loop_sheet(look="liquid-disco", seeds="1-2", style="print")[0]
    assert "png" in tools.loop_still(look="liquid-disco", style="gloss")[0]
    refused = tools.loop_still("shaders/plasma.frag", style="gloss")
    assert "style needs a look or a recipe object" in str(refused)


def test_promo_looks_styles_when_run_as_a_script(tmp_path):
    """The playbook runs the file, not a module, so the engine must be importable from there."""
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    day = tmp_path / "day"
    day.mkdir()
    (day / "assets.json").write_text('{"bpm": 120, "assets": []}', encoding="utf-8")
    cmd = [sys.executable, str(root / "promo" / "looks.py"), str(day), "cube_wave", "--still", "--style", "print"]
    r = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (day / "assets" / "look-cube_wave.png").is_file()


def test_still_style_all_writes_one_sheet_of_plain_and_every_pack(tmp_path, capsys):
    from PIL import Image

    from funkbox import cli

    out = tmp_path / "styles.png"
    args = ["loop", "still", "--preset", "liquid-disco", "--width", "128", "--height", "128", "-o", str(out)]
    assert cli.main([*args, "--style", "all"]) == 0
    with Image.open(out) as im:
        sheet = np.asarray(im.convert("RGB")).astype(int)
    assert sheet.shape == (128 * 2, 128 * 3, 3)  # plain + 4 packs, three to a row
    tiles = [sheet[y : y + 128, x : x + 128] for y in (0, 128) for x in (0, 128, 256)][:5]
    for tile in tiles[1:]:
        assert np.abs(tile[64:] - tiles[0][64:]).mean() > 5  # below the label: the finish itself differs


def test_still_style_all_refuses_a_poster_canvas(tmp_path, capsys):
    from funkbox import cli

    args = ["loop", "still", "--shader", "shaders/plasma.frag", "--canvas", "square", "--style", "all"]
    assert cli.main([*args, "-o", str(tmp_path)]) != 0
    assert "--canvas" in capsys.readouterr().err
