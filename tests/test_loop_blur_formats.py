"""`funkbox loop render --blur N / --webm / --apng`: temporal supersampling and the extra containers."""

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from funkbox.gl.encode import MAX_BLUR, SHUTTER, blurred_frame, render_recipe
from funkbox.gl.recipe import Recipe2, Settings2
from funkbox.media import encode

ROOT = Path(__file__).resolve().parent.parent
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


class FakeEngine:
    """Stands in for the GL engine: a frame is a flat colour equal to its loop time x 255, so means are checkable."""

    w, h = 4, 4

    def __init__(self):
        self.ts = []

    def render(self, recipe, frame, grain=True):
        return self.render_at_t(recipe, frame / recipe.settings.frames)

    def render_at_t(self, recipe, t, grain=True):
        self.ts.append(t)
        return np.full((self.h, self.w, 3), round(t * 200), np.uint8)


def _rec(frames=10):
    return Recipe2(settings=Settings2(width=4, height=4, fps=10, seconds=frames / 10))


def test_blur_one_is_the_plain_frame_and_renders_once():
    eng = FakeEngine()
    out = blurred_frame(eng, _rec(), 3, 10, 1)
    assert len(eng.ts) == 1 and out[0, 0, 0] == round(0.3 * 200)


def test_blur_renders_that_many_subframes_inside_the_shutter():
    eng = FakeEngine()
    blurred_frame(eng, _rec(), 5, 10, 4)
    assert len(eng.ts) == 4
    spread = (max(eng.ts) - min(eng.ts)) * 10  # in frames
    assert 0 < spread < SHUTTER
    assert sum(eng.ts) / 4 == pytest.approx(0.5)  # centred on the frame


def test_blur_wraps_at_the_seam_so_frame_zero_blends_the_end_of_the_loop():
    eng = FakeEngine()
    blurred_frame(eng, _rec(), 0, 10, 4)
    assert all(0.0 <= t < 1.0 for t in eng.ts)
    assert max(eng.ts) > 0.9 and min(eng.ts) < 0.1  # some sub-frames come from the end of the loop


@pytest.mark.parametrize("bad", [0, -1, MAX_BLUR + 1])
def test_render_recipe_refuses_a_blur_outside_1_to_16(bad, tmp_path):
    with pytest.raises(ValueError, match="blur must be between"):
        render_recipe(_rec(), tmp_path, "x", blur=bad)


def _frames(n=6, w=16, h=16):
    for i in range(n):
        yield np.full((h, w, 3), i * 30, np.uint8)


@needs_ffmpeg
def test_encode_writes_webm_and_apng_beside_the_mp4(tmp_path):
    paths = encode(_frames(), 16, 16, 10, tmp_path / "a", gif=False, webm=True, apng=True)
    assert set(paths) == {"mp4", "webm", "apng", "png"}
    assert Path(paths["webm"]).read_bytes()[:4] == b"\x1aE\xdf\xa3"  # EBML header
    assert Path(paths["apng"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert b"acTL" in Path(paths["apng"]).read_bytes()  # animation control chunk: it really is animated


@needs_ffmpeg
def test_encode_webm_only_drops_the_mp4(tmp_path):
    paths = encode(_frames(), 16, 16, 10, tmp_path / "b", mp4=False, gif=False, webm=True)
    assert "mp4" not in paths and "webm" in paths
    assert not (tmp_path / "b.mp4").exists()


def test_cli_exposes_the_flags():
    r = subprocess.run(
        [sys.executable, "-m", "funkbox", "loop", "render", "--help"], capture_output=True, text=True, cwd=ROOT
    )
    assert r.returncode == 0
    for flag in ("--blur", "--webm", "--apng"):
        assert flag in r.stdout


def test_cli_refuses_webm_with_a_delivery_target():
    r = subprocess.run(
        [sys.executable, "-m", "funkbox", "loop", "render", "--target", "square", "--webm"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert r.returncode != 0
    assert "MP4" in (r.stderr + r.stdout)
