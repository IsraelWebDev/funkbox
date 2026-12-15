"""funkbox loop import-glsl: a numbered study from an MIT shader collection becomes a loop shader, with its licence."""

import pytest

from funkbox.cli import main
from funkbox.loops import cli as loop_cli
from funkbox.loops.glsl_import import NotAStudy, rewrite

STUDY = """#version 300 es
// A numbered study: its own main, uResolution and uTime, an out colour, one cycle every 3 s.
precision highp float;
precision highp int;
uniform float uTime, uOpen;
uniform int uCamMode;
uniform vec2 uResolution;
const float PI=3.14159265, TAU=6.28318531;
out vec4 myColor;
float ring(vec2 p){return 0.5+0.5*sin(TAU*fract(uTime/3.)*2.+length(p)*8.);}
void main(){
  vec2 p=(gl_FragCoord.xy*2.-uResolution)/uResolution.y;
  float f=ring(p)*(1.+0.*uOpen);
  myColor=vec4(f,0.4,1.-f,1.);
}
"""


def test_rewrite_maps_the_study_onto_funkbox_names():
    out = rewrite(STUDY, source="demo/lib/01_ring.glsl", period=3.0, licence="MIT, Copyright (c) 2026 Test Author")
    t = out.text
    assert "#version" not in t and "precision highp" not in t
    assert "#define uResolution iResolution.xy" in t
    assert "#define uTime (iLoop * 3)" in t and "#define iTime (iLoop * 3)" in t
    assert "#define myColor fragColor" in t  # the study's own colour output
    assert "void study_main()" in t and "void main(" not in t
    assert "void mainImage(out vec4 c, in vec2 fc)" in t and "study_main(); c = fragColor;" in t
    assert "uniform float uOpen;" in t and "uniform int uCamMode;" in t  # not funkbox's: kept, unset (zero)
    assert "uniform float uTime" not in t and "uniform vec2 uResolution" not in t
    assert "const float PI" not in t  # funkbox defines PI and TAU itself
    assert "demo/lib/01_ring.glsl" in t and "MIT, Copyright (c) 2026 Test Author" in t
    assert any("uTime = iLoop * 3" in n for n in out.notes)
    assert any("uOpen" in n for n in out.notes)


def test_a_comma_list_keeps_only_its_own_names():
    s = "uniform float uTime, uSpeed;\nuniform vec2 uResolution;\nvoid main(){}\n"
    t = rewrite(s, source="x.glsl", period=1.0).text
    assert "uniform float uSpeed;" in t and "uTime," not in t.split("void study_main")[0].split("#define uTime")[-1]


@pytest.mark.parametrize(
    "src, why",
    [
        ("float helper(){return 1.;}\n", "library module"),  # no main: a module, not a study
        ("void main(){}\nvoid mainImage(out vec4 c, in vec2 f){c=vec4(1.);}\n", "Shadertoy"),
        ('#include "common.glsl"\nvoid main(){}\n', "#include"),
    ],
)
def test_refuses_what_it_cannot_rewrite(src, why):
    with pytest.raises(NotAStudy, match=why):
        rewrite(src, source="x.glsl", period=3.0)


def test_refuses_a_period_that_makes_no_sense():
    with pytest.raises(NotAStudy, match="period"):
        rewrite(STUDY, source="x.glsl", period=0)


def test_import_saves_the_shader_and_its_licence(tmp_path, monkeypatch, gl):
    study_root = tmp_path / "upstream"
    (study_root / "demo" / "lib").mkdir(parents=True)
    (study_root / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 Test Author\n", encoding="utf-8")
    (study_root / "THIRD_PARTY_NOTICES.md").write_text("# Notices\n", encoding="utf-8")
    src = study_root / "demo" / "lib" / "01_ring.glsl"
    src.write_text(STUDY, encoding="utf-8")
    shaders = tmp_path / "shaders"
    monkeypatch.setattr(loop_cli, "_shaders_dir", lambda: shaders)

    assert main(["loop", "import-glsl", str(src), "--name", "ring_study", "--period", "3"]) == 0

    saved = (shaders / "ring_study.frag").read_text(encoding="utf-8")
    assert "Imported from" in saved and "demo/lib/01_ring.glsl" in saved
    lic = shaders / "licenses" / "upstream"
    assert "Copyright (c) 2026 Test Author" in (lic / "LICENSE.txt").read_text(encoding="utf-8")
    assert (lic / "THIRD_PARTY_NOTICES.txt").is_file()


def test_import_refuses_a_module_and_saves_nothing(tmp_path, monkeypatch):
    root = tmp_path / "upstream"
    root.mkdir()
    (root / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 Test Author\n", encoding="utf-8")
    src = root / "helper.glsl"
    src.write_text("float helper(){return 1.;}\n", encoding="utf-8")
    shaders = tmp_path / "shaders"
    monkeypatch.setattr(loop_cli, "_shaders_dir", lambda: shaders)
    assert main(["loop", "import-glsl", str(src), "--name", "helper"]) == 1
    assert not (shaders / "helper.frag").exists()


def test_import_needs_a_licence_root(tmp_path, monkeypatch):
    src = tmp_path / "loose.glsl"
    src.write_text(STUDY, encoding="utf-8")
    monkeypatch.setattr(loop_cli, "_shaders_dir", lambda: tmp_path / "shaders")
    assert main(["loop", "import-glsl", str(src)]) == 2  # a usage error: no LICENSE above the study
    assert not (tmp_path / "shaders").exists()
