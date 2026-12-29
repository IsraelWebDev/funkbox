"""The ``draw`` transition: the incoming shot sketches itself in. Ink lines of the picture appear on paper, swept
from the top left to the bottom right with an uneven front, then the colours wash in the same way. It only chooses,
pixel by pixel, between paper, ink and the frame as rendered, so the last frame of the transition is that frame."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

PAPER = np.array([246, 241, 230], np.uint8)
INK = np.array([33, 31, 41], np.uint8)
LINES_UNTIL = 0.6  # share of the transition spent drawing lines; the rest washes the colour in
EDGE = 24  # a step in brightness (0..255) across one line width that counts as an edge
WOBBLE = 0.08  # how uneven the front is, as a share of the sweep


@lru_cache(maxsize=4)
def _front(h: int, w: int) -> np.ndarray:
    """When each pixel is reached, 0..1: the diagonal position, pushed back and forth by coarse fixed noise."""
    diagonal = (np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None] + np.linspace(0.0, 1.0, w, dtype=np.float32)) / 2
    cell = max(2, w // 24)
    noise = np.random.default_rng(7).random((h // cell + 2, w // cell + 2), dtype=np.float32)
    ys, xs = np.arange(h) / cell, np.arange(w) / cell
    y0, x0 = ys.astype(int), xs.astype(int)
    fy, fx = (ys - y0).astype(np.float32)[:, None], (xs - x0).astype(np.float32)
    top = noise[y0][:, x0] * (1 - fx) + noise[y0][:, x0 + 1] * fx
    bottom = noise[y0 + 1][:, x0] * (1 - fx) + noise[y0 + 1][:, x0 + 1] * fx
    out = diagonal + WOBBLE * (2 * (top * (1 - fy) + bottom * fy) - 1)
    out = (out - out.min()) / max(float(out.max() - out.min()), 1e-6)
    out.setflags(write=False)
    return out


def _lines(frame: np.ndarray) -> np.ndarray:
    """Where the picture's edges are: brightness steps, about 2 px thick at a 540 px wide frame."""
    step = max(1, round(frame.shape[1] / 540))
    lum = (frame @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.float32)
    padded = np.pad(lum, step, mode="edge")
    dx = np.abs(padded[step:-step, 2 * step :] - padded[step:-step, : -2 * step])
    dy = np.abs(padded[2 * step :, step:-step] - padded[: -2 * step, step:-step])
    return np.maximum(dx, dy) > EDGE


def draw_on(frame: np.ndarray, p: float) -> np.ndarray:
    """``frame`` (H x W x 3, uint8) at progress ``p`` (0..1) of its drawing."""
    if p >= 1.0:
        return frame
    front = _front(frame.shape[0], frame.shape[1])
    out = np.empty_like(frame)
    out[:] = PAPER
    out[_lines(frame) & (front <= p / LINES_UNTIL)] = INK
    if p > LINES_UNTIL:
        washed = front <= (p - LINES_UNTIL) / (1.0 - LINES_UNTIL)
        out[washed] = frame[washed]
    return out
