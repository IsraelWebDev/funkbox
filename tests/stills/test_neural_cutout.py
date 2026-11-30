"""Neural cut-out (u2netp): opt-in `remove_background {neural: true}` and `funkbox reel cutout --neural`."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from funkbox.reel import models, neural_cutout
from funkbox.stills import edit
from funkbox.stills.raster import RCtx
from stills_fixtures import work  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent.parent
W, H = 200, 120


class FakeSession:
    """Answers with a 320x320 'saliency' map: high inside a centre box, low elsewhere (7 outputs, like u2net)."""

    def __init__(self):
        self.feeds = []

    def get_inputs(self):
        return [type("I", (), {"name": "input.1"})()]

    def run(self, _names, feed):
        self.feeds.append(feed)
        m = np.full((1, 1, 320, 320), -4.0, np.float32)
        m[0, 0, 80:240, 80:240] = 4.0
        return [m] * 7


@pytest.fixture
def fake(monkeypatch):
    s = FakeSession()
    monkeypatch.setattr(neural_cutout, "_SESSION", s)
    return s


def _photo():
    """A busy, non-plain picture: noise everywhere, so the colour cut-out has no plain background to find."""
    rng = np.random.default_rng(1)
    return Image.fromarray(rng.integers(0, 255, (H, W, 3), dtype=np.uint8), "RGB")


def test_preprocess_gives_the_models_input_shape_and_normalises():
    x = neural_cutout.preprocess(Image.new("RGB", (50, 30), (255, 255, 255)))
    assert x.shape == (1, 3, 320, 320) and x.dtype == np.float32
    assert x[0, 0, 0, 0] == pytest.approx(
        (1.0 - 0.485) / 0.229, abs=1e-4
    )  # white after max-scaling, then ImageNet-normalised


def test_to_alpha_stretches_resizes_and_survives_a_flat_map():
    raw = np.zeros((320, 320), np.float32)
    raw[:, 160:] = 1.0
    a = neural_cutout.to_alpha(raw, (64, 32))
    assert a.size == (64, 32) and a.mode == "L"
    assert a.getpixel((2, 16)) == 0 and a.getpixel((62, 16)) == 255
    flat = neural_cutout.to_alpha(np.ones((320, 320), np.float32), (8, 8))
    assert flat.getextrema() == (0, 0)  # no contrast in the map: nothing is claimed as subject


def test_cutout_keeps_the_subject_and_clears_the_rest(fake):
    out = neural_cutout.cutout(_photo())
    assert out.mode == "RGBA" and out.size == (W, H)
    a = out.getchannel("A")
    assert a.getpixel((W // 2, H // 2)) == 255 and a.getpixel((2, 2)) == 0
    assert len(fake.feeds) == 1 and fake.feeds[0]["input.1"].shape == (1, 3, 320, 320)


def test_remove_background_neural_uses_the_model_and_reports_the_method(fake, work):  # noqa: F811
    ctx = RCtx(w=W, h=H)
    out = edit.apply_pre(_photo().convert("RGBA"), [{"op": "remove_background", "neural": True}], ctx)
    assert ctx.info["remove_background"]["method"] == "neural"
    assert out.getchannel("A").getbbox() is not None
    assert len(fake.feeds) == 1


def test_remove_background_default_does_not_touch_the_model(fake, work):  # noqa: F811
    ctx = RCtx(w=W, h=H)
    plain = Image.new("RGBA", (W, H), (240, 240, 240, 255))
    plain.paste((200, 30, 30, 255), (70, 40, 130, 80))
    edit.apply_pre(plain, [{"op": "remove_background"}], ctx)
    assert fake.feeds == [] and ctx.info["remove_background"]["method"] == "cutout"


def test_neural_must_be_a_bool(work):  # noqa: F811
    with pytest.raises(edit.EditError, match="true or false"):
        edit.apply_pre(Image.new("RGBA", (W, H)), [{"op": "remove_background", "neural": "yes"}], RCtx(w=W, h=H))


def test_neural_is_a_known_key_and_other_keys_still_are_not():
    assert edit.normalize([{"op": "remove_background", "neural": True}])[0]["neural"] is True
    with pytest.raises(edit.EditError, match="unknown keys"):
        edit.normalize([{"op": "remove_background", "model": "bria"}])


def test_missing_model_gives_a_clear_edit_error(monkeypatch, tmp_path, work):  # noqa: F811
    monkeypatch.setattr(neural_cutout, "_SESSION", None)
    monkeypatch.setattr(neural_cutout, "models_dir", lambda: tmp_path)
    pytest.importorskip("onnxruntime")
    with pytest.raises(edit.EditError, match="setup-models --only u2netp"):
        edit.apply_pre(_photo().convert("RGBA"), [{"op": "remove_background", "neural": True}], RCtx(w=W, h=H))


def test_manifest_pins_the_model_with_a_hash_a_licence_and_no_bria():
    m = models.models_manifest()["u2netp"]
    f = m["files"][0]
    assert len(f["sha256"]) == 64 and f["url"].endswith("u2netp.onnx") and f["size"] > 1_000_000
    assert m["license"] == "Apache-2.0"
    assert "bria" not in (f["url"] + m["repo"]).lower()


def test_cli_cutout_neural_flag_and_missing_model_exit(tmp_path):
    h = subprocess.run(
        [sys.executable, "-m", "funkbox", "reel", "cutout", "--help"], capture_output=True, text=True, cwd=ROOT
    )
    assert "--neural" in h.stdout
    src = tmp_path / "p.png"
    _photo().save(src)
    env = {"FUNK_MODELS": str(tmp_path / "none")}
    import os

    r = subprocess.run(
        [sys.executable, "-m", "funkbox", "reel", "cutout", str(src), "-o", str(tmp_path / "o.png"), "--neural"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, **env},
    )
    assert r.returncode == 2 and "u2netp" in r.stderr


@pytest.mark.skipif(bool(neural_cutout.unavailable_reason()), reason="u2netp or onnxruntime missing (setup-models)")
def test_real_u2netp_finds_a_bright_square_on_a_dark_scene():
    """Runs the real ONNX model. Skipped in CI; run locally after `funkbox reel setup-models --only u2netp`."""
    im = Image.new("RGB", (300, 200), (20, 20, 20))
    im.paste((250, 250, 250), (100, 50, 200, 150))
    a = np.asarray(neural_cutout.cutout(im).getchannel("A"))
    assert a[100, 150] > 200 and a[5, 5] < 60
