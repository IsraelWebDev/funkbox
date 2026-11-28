"""`funkbox loop render --preview` / `loop_render(preview=True)`: a 2 s, 448 px, 12 fps moving preview."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from funkbox.gl.recipe import Recipe2, Settings2
from funkbox.loops.preview import apply_preview, preview_name, preview_size

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "size,want",
    [((1080, 1080), (448, 448)), ((720, 1280), (448, 796)), ((1920, 1080), (796, 448)), ((64, 64), (448, 448))],
)
def test_preview_size_puts_the_short_side_at_448_and_keeps_the_aspect(size, want):
    assert preview_size(*size) == want


def test_apply_preview_sets_size_length_and_rate():
    rec = Recipe2(settings=Settings2(width=1080, height=1920, fps=30, seconds=8.0))
    apply_preview(rec)
    st = rec.settings
    assert (st.width, st.height, st.seconds, st.fps) == (448, 796, 2.0, 12)


def test_apply_preview_refuses_audio():
    rec = Recipe2(settings=Settings2(audio="track.wav"))
    with pytest.raises(ValueError, match="silent"):
        apply_preview(rec)


def test_preview_name_adds_the_suffix_once():
    assert preview_name("a") == "a-preview" and preview_name("a-preview") == "a-preview"


def _run(tmp_path, *extra):
    env = {**os.environ, "FUNK_OUT": str(tmp_path / "out"), "FUNK_INPUTS": str(tmp_path)}
    cmd = [sys.executable, "-m", "funkbox", "loop", "render", "--preset", "lava-lamp", "--seconds", "6"]
    cmd += ["--out-dir", str(tmp_path / "out"), *extra]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, env=env)


def test_cli_preview_renders_a_suffixed_2_s_loop_and_marks_the_json(gl, tmp_path):
    r = _run(tmp_path, "--preview", "--name", "pv", "--target", "canvas")
    assert r.returncode == 0, r.stdout + r.stderr
    doc = json.loads((tmp_path / "out" / "pv-preview.json").read_text(encoding="utf-8"))
    st = doc["settings"]
    assert doc["preview"] is True and doc["loop_check"]["status"] == "ok"
    assert (st["width"], st["height"], st["seconds"], st["fps"]) == (448, 796, 2.0, 12)
    assert (tmp_path / "out" / "pv-preview.mp4").stat().st_size > 0
    assert not (tmp_path / "out" / "pv.mp4").exists()


def test_cli_without_preview_is_unmarked(gl, tmp_path):
    r = _run(tmp_path, "--name", "full", "--size", "96", "--fps", "8", "--seconds", "1", "--no-png")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "preview" not in json.loads((tmp_path / "out" / "full.json").read_text(encoding="utf-8"))


def test_cli_preview_refuses_audio_loop(tmp_path):
    r = _run(tmp_path, "--preview", "--audio-loop")
    assert r.returncode == 2 and "silent" in r.stderr, r.stderr
