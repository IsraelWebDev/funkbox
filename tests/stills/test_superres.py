"""Super-resolution: the tiling and the choice of method, with a stand-in model; the real one only where installed."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from funkbox.stills import superres


class Nearest:
    """A stand-in for the model that doubles by repeating pixels."""

    def __init__(self):
        self.shapes = []

    def get_inputs(self):
        return [type("I", (), {"name": "x"})()]

    def run(self, _, feed):
        x = feed["x"]
        self.shapes.append(x.shape)
        return [x.repeat(2, axis=2).repeat(2, axis=3)]


@pytest.fixture
def fake(monkeypatch):
    s = Nearest()
    monkeypatch.setattr(superres, "_SESSION", s)
    return s


def _noise(w, h):
    return Image.fromarray(np.random.default_rng(1).integers(0, 256, (h, w, 3), np.uint8))


@pytest.mark.parametrize("factor", [2, 4])
def test_tiles_join_without_a_gap_or_a_shift(fake, factor):
    im = _noise(superres.TILE * 2 + 37, superres.TILE + 5)
    out = superres.upscale(im, factor)
    assert out.size == (im.width * factor, im.height * factor)
    assert np.array_equal(np.asarray(out), np.asarray(im.resize(out.size, Image.NEAREST)))
    assert max(s[2] for s in fake.shapes) <= superres.TILE + 2 * superres.PAD


def test_factor_and_size_are_checked(fake):
    with pytest.raises(ValueError, match="2 or 4"):
        superres.upscale(_noise(8, 8), 3)
    with pytest.raises(ValueError, match="megapixels"):
        superres.upscale(Image.new("RGB", (2000, 2000)), 4)
    assert fake.shapes == []


def test_without_the_model_4x_is_refused(monkeypatch, tmp_path):
    from funkbox import config
    from funkbox.studio import images

    monkeypatch.setattr(superres, "models_dir", lambda: tmp_path)
    cfg = config.get()
    cfg.inputs.mkdir(parents=True, exist_ok=True)
    src = cfg.inputs / "superres-src.png"
    _noise(8, 8).save(src)
    try:
        with pytest.raises(ValueError, match="setup-models"):
            images.upscale(str(src), factor=4)
    finally:
        src.unlink()


@pytest.mark.skipif(not superres.available(), reason="EDSR model not installed (funkbox reel setup-models)")
def test_real_model_tiles_match_one_pass(monkeypatch):
    im = _noise(120, 96)
    whole = np.asarray(superres.upscale(im, 2), np.int16)
    monkeypatch.setattr(superres, "TILE", 48)
    tiled = np.asarray(superres.upscale(im, 2), np.int16)
    assert np.abs(whole - tiled).max() <= 1
