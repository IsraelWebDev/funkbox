"""Neural cut-out: U-2-Net-P (ONNX, CPU) finds the subject of a picture and its soft mask becomes the alpha.

Opt-in beside the colour-based cut-out (``product.cutout``), which stays the default. It needs no plain background,
so it suits photos of a thing on a table or a busy wall. Optional: needs ``onnxruntime`` and the model file from
``funkbox reel setup-models --only u2netp``. Never downloads anything itself. The model sees a 320x320 picture, so
its edges are soft on large photos; the quality score still runs on the result.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from funkbox.config import models_dir

from .depth import models_manifest

SIDE = 320  # the model's fixed input side
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
LOW, HIGH = 0.15, 0.85  # saliency below LOW is background, above HIGH is subject; in between stays soft

_SESSION = None


class NeuralCutoutUnavailable(RuntimeError):
    pass


def model_path() -> Path:
    return models_dir() / models_manifest()["u2netp"]["files"][0]["dest"]


def unavailable_reason() -> str:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return "onnxruntime is not installed (pip install -r requirements-reel.txt)"
    if not model_path().exists():
        return f"u2netp model not found at {model_path()} (run: funkbox reel setup-models --only u2netp)"
    return ""


def _session():
    global _SESSION
    if _SESSION is None:
        reason = unavailable_reason()
        if reason:
            raise NeuralCutoutUnavailable(reason)
        import onnxruntime as ort

        _SESSION = ort.InferenceSession(str(model_path()), providers=["CPUExecutionProvider"])
    return _SESSION


def preprocess(rgb: Image.Image) -> np.ndarray:
    """(1, 3, 320, 320) float32 for the model: resize, scale by the picture's own maximum, then ImageNet-normalise."""
    arr = np.asarray(rgb.convert("RGB").resize((SIDE, SIDE), Image.BILINEAR), dtype=np.float32)
    arr = arr / max(float(arr.max()), 1e-6)
    return ((arr - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def to_alpha(raw: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """The model's (320, 320) output to an 'L' alpha of ``size`` (w, h): min-max normalise, stretch LOW..HIGH, resize."""
    lo, hi = float(raw.min()), float(raw.max())
    m = (raw - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros_like(raw)
    m = np.clip((m - LOW) / (HIGH - LOW), 0.0, 1.0)
    return Image.fromarray((m * 255).astype(np.uint8), "L").resize(size, Image.BICUBIC)


def cutout(photo: str | Path | Image.Image) -> Image.Image:
    """RGBA of the picture with the subject kept and the rest transparent (full size, not cropped)."""
    im = photo if isinstance(photo, Image.Image) else Image.open(photo)
    im = ImageOps.exif_transpose(im)
    rgb = im.convert("RGB")
    raw = _session().run(None, {_session().get_inputs()[0].name: preprocess(rgb)})[0][0, 0]
    out = rgb.convert("RGBA")
    out.putalpha(to_alpha(raw, rgb.size))
    return out
