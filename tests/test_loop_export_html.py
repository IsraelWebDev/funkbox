"""funkbox loop export-html: a shader loop as one self-contained WebGL2 page."""

import json
import re

import pytest

from funkbox.cli import main
from funkbox.gl.recipe import PALETTES, Layer, PostPass, Recipe2, Settings2, TextSpec, resolve_recipe
from funkbox.gl.shader import ShaderSource
from funkbox.loops import presets
from funkbox.loops.webexport import ES_HEADER, export_html, shader_es, unsupported

SRC = """uniform int k_arms; // @param 2 7 4
uniform float u_glow; // @param 0.1 0.9 0.5
uniform vec3 u_tint; // @param color #ff2bd6
vec4 effect(vec2 p) {
  float r = length(p) + 1e-3, a = atan(p.y, p.x);
  float f = 0.5 + 0.5 * sin(float(k_arms) * a + 6.0 * log(r) - 2.0 * iPhase);
  return vec4(palette(f) * u_glow + 0.1 * u_tint, 1.0);
}
"""


def _rec(**kw) -> Recipe2:
    return Recipe2(
        settings=Settings2(width=270, height=480, seconds=kw.pop("seconds", 3.0), seed=kw.pop("seed", 5)),
        palette=kw.pop("palette", "vapor"),
        layers=kw.pop("layers", None) or [Layer(type="shader", source=SRC)],
        **kw,
    )


def _loop_data(page: str) -> dict:
    return json.loads(re.search(r"const LOOP = (\{.*\});", page).group(1))


def _frag(page: str) -> str:
    return re.search(r'<script id="frag" type="x-shader/x-fragment">(.*?)</script>', page, re.S).group(1)


def test_page_carries_the_shader_as_glsl_es_and_the_resolved_values(tmp_path):
    rec = _rec()
    out = export_html(rec, tmp_path / "spiral.html")
    page = out.read_text(encoding="utf-8")
    frag = _frag(page)
    assert frag.startswith(ES_HEADER)
    assert re.findall(r"^#version.*$", frag, re.M) == ["#version 300 es"]
    assert SRC in frag and "void main() { fragColor = effect(uv()); }" in frag
    data = _loop_data(page)
    assert data["seconds"] == 3.0
    u = data["uniforms"]
    a, b, c, d = PALETTES["vapor"]
    assert (u["u_pal_a"], u["u_pal_b"], u["u_pal_c"], u["u_pal_d"]) == (list(a), list(b), list(c), list(d))
    assert u["u_pal_cycles"] == 1 and u["iSeed"] == 5.0 and u["u_frames"] == 90
    # the same seeded values the engine renders with
    resolved = resolve_recipe(rec).layers[0].params
    assert u["params"]["k_arms"] == {"type": "int", "value": resolved["k_arms"]}
    assert u["params"]["u_glow"]["value"] == pytest.approx(resolved["u_glow"])
    assert u["params"]["u_tint"]["type"] == "vec3"
    assert u["params"]["u_tint"]["value"] == pytest.approx([1.0, 0x2B / 255, 0xD6 / 255])
    assert "<title>spiral</title>" in page


def test_es_shader_is_the_engine_shader_with_a_webgl2_header():
    desktop, _ = ShaderSource(SRC).assemble()
    es = shader_es(SRC)
    assert es[len(ES_HEADER) :] == desktop[len("#version 330\n") :]


def test_shadertoy_style_shader_gets_the_shadertoy_wrapper():
    toy = "void mainImage(out vec4 c, in vec2 f) { c = vec4(palette(f.x / iResolution.x), 1.0); }\n"
    assert "mainImage(c, gl_FragCoord.xy)" in shader_es(toy)


def test_layer_palette_and_cycles_override_the_recipe(tmp_path):
    rec = _rec(layers=[Layer(type="shader", source=SRC, extra={"palette": "ice", "cycles": 2})])
    u = _loop_data(export_html(rec, tmp_path / "x.html").read_text(encoding="utf-8"))["uniforms"]
    assert u["u_pal_a"] == list(PALETTES["ice"][0]) and u["u_pal_cycles"] == 2


@pytest.mark.parametrize(
    "kw, needle",
    [
        ({"layers": [Layer(type="shader", source=SRC), Layer(type="shader", source=SRC)]}, "one shader layer"),
        ({"layers": [Layer(type="shader", source=SRC, blend="add")]}, "blend normal"),
        ({"layers": [Layer(type="shader", source=SRC, opacity=0.5)]}, "blend normal"),
        ({"layers": [Layer(type="shader", source=SRC, channels=["a.png"])]}, "image channels"),
        ({"post": [PostPass("grain", {"amount": 0.03})]}, "post passes"),
        ({"text": TextSpec(text="HI")}, "loop text"),
    ],
)
def test_what_the_page_cannot_reproduce_is_refused_by_name(tmp_path, kw, needle):
    with pytest.raises(ValueError, match=needle):
        export_html(_rec(**kw), tmp_path / "x.html")
    assert not (tmp_path / "x.html").exists()


def test_audio_and_beats_are_refused():
    rec = _rec()
    rec.settings.audio = "song.wav"
    rec.settings.beats = 8
    problems = " ".join(unsupported(rec))
    assert "audio" in problems and "beat grid" in problems


def test_drop_post_exports_a_preset_without_its_post_passes(tmp_path):
    rec = presets.preset_recipe("lava-lamp", 1, width=64, fps=10, seconds=1.0)
    assert rec.post, "lava-lamp is expected to carry post passes"
    with pytest.raises(ValueError, match="drop_post"):
        export_html(rec, tmp_path / "lava.html")
    page = export_html(rec, tmp_path / "lava.html", drop_post=True).read_text(encoding="utf-8")
    assert _loop_data(page)["seconds"] == 1.0


def test_script_end_tag_in_the_source_cannot_close_the_block(tmp_path):
    rec = _rec(layers=[Layer(type="shader", source=SRC + "// </script><b>x</b>\n")])
    page = export_html(rec, tmp_path / "x.html").read_text(encoding="utf-8")
    assert page.count("</script>") == 2  # the frag block's own and the player's
    assert "<\\/script><b>x</b>" in page


def test_cli_writes_the_page_and_refuses_with_exit_1(tmp_path, capsys):
    frag = tmp_path / "spiral.frag"
    frag.write_text(SRC, encoding="utf-8")
    out = tmp_path / "web" / "spiral.html"
    rc = main(
        [
            "loop",
            "export-html",
            "--shader",
            str(frag),
            "--palette",
            "ice",
            "--seed",
            "4",
            "--seconds",
            "2",
            "-o",
            str(out),
        ]
    )
    assert rc == 0 and out.is_file()
    assert "one 2 s loop" in capsys.readouterr().out
    data = _loop_data(out.read_text(encoding="utf-8"))
    assert data["seconds"] == 2.0 and data["uniforms"]["iSeed"] == 4.0
    rc = main(["loop", "export-html", "--shader", str(frag), "--post", "grain=0.03", "-o", str(tmp_path / "n.html")])
    assert rc == 1
    assert "post passes are not exported" in capsys.readouterr().err
