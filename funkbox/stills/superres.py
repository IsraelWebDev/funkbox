"""Super-resolution: EDSR-base x2 (ONNX, CPU), run once for 2x and twice for 4x.

Optional: needs ``onnxruntime`` and the model from ``funkbox reel setup-models``. Never downloads anything itself.
The picture goes through in overlapping tiles so that a large one does not need its whole size in memory at once.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image

from funkbox.reel.depth import models_dir, models_manifest

TILE = 512  # side of the part of a tile that is kept; bigger ones spend less of the time on the context
PAD = 40  # context around it; wider than the network can see (about 37 px), so tiles leave no seams
MAX_PIXELS = 40_000_000  # of the result

_SESSION = None


class UpscaleUnavailable(RuntimeError):
    pass


def model_path() -> Path:
    return models_dir() / models_manifest()["edsr"]["files"][0]["dest"]


def unavailable_reason() -> str:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return "onnxruntime is not installed (pip install -r requirements-reel.txt)"
    if not model_path().exists():
        return f"EDSR model not found at {model_path()} (run: funkbox reel setup-models --only edsr)"
    return ""


def available() -> bool:
    return not unavailable_reason()


def _session():
    global _SESSION
    if _SESSION is None:
        reason = unavailable_reason()
        if reason:
            raise UpscaleUnavailable(reason)
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("FUNKBOX_ORT_THREADS", "0") or 0)
        _SESSION = ort.InferenceSession(str(model_path()), so, providers=["CPUExecutionProvider"])
    return _SESSION


def _double(x: np.ndarray) -> np.ndarray:
    """(3, H, W) float32 in [0, 1] to (3, 2H, 2W)."""
    sess = _session()
    name = sess.get_inputs()[0].name
    _, h, w = x.shape
    out = np.empty((3, h * 2, w * 2), np.float32)
    for top in range(0, h, TILE):
        for left in range(0, w, TILE):
            y0, x0 = max(top - PAD, 0), max(left - PAD, 0)
            part = x[:, y0 : top + TILE + PAD, x0 : left + TILE + PAD]
            big = sess.run(None, {name: part[None]})[0][0]
            th, tw = min(TILE, h - top) * 2, min(TILE, w - left) * 2
            dy, dx = (top - y0) * 2, (left - x0) * 2
            out[:, top * 2 : top * 2 + th, left * 2 : left * 2 + tw] = big[:, dy : dy + th, dx : dx + tw]
    return np.clip(out, 0.0, 1.0)


def upscale(im: Image.Image, factor: int = 2) -> Image.Image:
    """An RGB picture, 2x or 4x larger."""
    if factor not in (2, 4):
        raise ValueError("factor must be 2 or 4")
    if im.width * im.height * factor * factor > MAX_PIXELS:
        raise ValueError(
            f"{im.width}x{im.height} at {factor}x is over {MAX_PIXELS // 1_000_000} megapixels; resize it first"
        )
    x = np.asarray(im.convert("RGB"), np.float32).transpose(2, 0, 1) / 255.0
    for _ in range(factor // 2):
        x = _double(x)
    return Image.fromarray((x.transpose(1, 2, 0) * 255.0 + 0.5).astype(np.uint8))
