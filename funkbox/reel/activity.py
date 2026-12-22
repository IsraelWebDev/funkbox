"""Where a clip changes: the box to push in on in a screen recording.

``active_rect`` samples a clip's frames (a few a second, small and grey), marks the pixels that change between
samples, and returns their bounding box as ``[x, y, w, h]`` fractions of the source: the same units as a shot's
``"motion": {"type": "frame", "to": ...}`` rectangle and ``source.focus``. On a screen recording that is the window
or panel where something happened (typing, output, a click), so framing a wide recording for a vertical Short needs
no measuring by hand. It only reads the clip; nothing is written.

    python -m funkbox reel activity clips/screen.mp4 --trim 2 10
    python -m funkbox reel activity clips/screen.mp4 --windows 3   (where it changes in each third, in order)
    python -m funkbox reel activity clips/screen.mp4 --idle        (the stretches where nothing changes)
"""

from __future__ import annotations

import math

import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from funkbox.media import require_ffmpeg

from .framing import probe_video

SAMPLE_WIDTH = 320  # frames are compared at this width: enough for UI-sized changes, cheap to decode


@dataclass(frozen=True)
class Activity:
    rect: tuple[float, float, float, float] | None  # [x, y, w, h] fractions of the source; None when nothing moved
    focus: tuple[float, float] | None  # the rect's centre, ready for source.focus
    frames: int  # samples compared
    changed: float  # fraction of the picture that changed at least once

    def as_dict(self) -> dict:
        return {
            "rect": list(self.rect) if self.rect else None,
            "focus": list(self.focus) if self.focus else None,
            "frames": self.frames,
            "changed": self.changed,
        }


def _gray_frames(path: Path, trim: tuple[float, float] | None, fps: float, w: int, h: int) -> np.ndarray:
    cmd = [require_ffmpeg(), "-hide_banner", "-loglevel", "error"]
    if trim:
        cmd += ["-ss", f"{trim[0]:.3f}", "-to", f"{trim[1]:.3f}"]
    cmd += ["-i", str(path), "-vf", f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=600)
    if r.returncode:
        raise ValueError(f"{path}: ffmpeg could not read it ({r.stderr.decode('utf-8', 'replace').strip()[-200:]})")
    n = len(r.stdout) // (w * h)
    return np.frombuffer(r.stdout[: n * w * h], dtype=np.uint8).reshape(n, h, w)


def active_mask(frames: np.ndarray, threshold: int = 12, min_frames: int = 1) -> np.ndarray:
    """True where a pixel's grey level moves by more than ``threshold`` between consecutive samples in at least
    ``min_frames`` of them. Sensor-free sources (screen recordings) barely flicker, so a small threshold works."""
    if len(frames) < 2:
        return np.zeros(frames.shape[1:], dtype=bool)
    diff = np.abs(np.diff(frames.astype(np.int16), axis=0)) > threshold
    return diff.sum(axis=0) >= min_frames


def rect_of(mask: np.ndarray, margin: float = 0.01) -> tuple[float, float, float, float] | None:
    """Bounding box of the True pixels as [x, y, w, h] fractions, grown by ``margin`` on each side and clamped."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    h, w = mask.shape
    x0 = max(0.0, xs.min() / w - margin)
    y0 = max(0.0, ys.min() / h - margin)
    x1 = min(1.0, (xs.max() + 1) / w + margin)
    y1 = min(1.0, (ys.max() + 1) / h + margin)
    return tuple(round(v, 3) for v in (x0, y0, x1 - x0, y1 - y0))  # type: ignore[return-value]


def active_rect(
    path: str | Path,
    trim: tuple[float, float] | None = None,
    fps: float = 4.0,
    threshold: int = 12,
    margin: float = 0.01,
) -> Activity:
    """Sample ``path`` (within ``trim`` seconds) at ``fps`` and return the box where it changes."""
    path = Path(path)
    info = probe_video(path)
    w = min(SAMPLE_WIDTH, info.width) // 2 * 2
    h = max(2, round(info.height * w / info.width) // 2 * 2)
    return _activity(_gray_frames(path, trim, fps, w, h), threshold, margin)


@dataclass(frozen=True)
class Window:
    start: float  # seconds in the clip (trim included)
    end: float
    activity: Activity

    def as_dict(self) -> dict:
        return {"start": self.start, "end": self.end, **self.activity.as_dict()}


def _activity(frames: np.ndarray, threshold: int, margin: float) -> Activity:
    mask = active_mask(frames, threshold)
    rect = rect_of(mask, margin)
    focus = (round(rect[0] + rect[2] / 2, 3), round(rect[1] + rect[3] / 2, 3)) if rect else None
    return Activity(rect, focus, len(frames), round(float(mask.mean()), 4))


def active_windows(
    path: str | Path,
    windows: int,
    trim: tuple[float, float] | None = None,
    fps: float = 4.0,
    threshold: int = 12,
    margin: float = 0.01,
) -> list[Window]:
    """Split the clip (within ``trim``) into ``windows`` equal parts and return where it changes in each, in order:
    the action moving across a wide recording, ready to plan a push-in from one window's rect to the next or to split
    a shot. The clip is decoded once and each sample belongs to one window, so a jump between windows (the action
    moving) counts in neither."""
    if windows < 1:
        raise ValueError("windows must be 1 or more")
    path = Path(path)
    info = probe_video(path)
    w = min(SAMPLE_WIDTH, info.width) // 2 * 2
    h = max(2, round(info.height * w / info.width) // 2 * 2)
    frames = _gray_frames(path, trim, fps, w, h)
    n = len(frames)
    if n < 2 * windows:  # each window compares at least two samples of its own
        raise ValueError(
            f"{path}: {n} sampled frames is too few for {windows} windows; use fewer windows, a longer --trim or a "
            "higher --fps"
        )
    t0 = trim[0] if trim else 0.0
    bounds = [round(i * n / windows) for i in range(windows + 1)]
    return [
        Window(round(t0 + a / fps, 3), round(t0 + b / fps, 3), _activity(frames[a:b], threshold, margin))
        for a, b in zip(bounds, bounds[1:])
    ]


def idle_spans(
    frames: np.ndarray, fps: float, t0: float = 0.0, threshold: int = 12, min_idle: float = 1.0
) -> list[tuple[float, float]]:
    """The stretches of ``frames`` (sampled at ``fps``, the first at ``t0`` seconds) where no pixel's grey level moves
    by more than ``threshold`` from one sample to the next, lasting at least ``min_idle`` seconds, as (start, end)
    seconds in order. A stretch runs from the first still sample to the last one, so a wait that ends the clip ends
    at its last sample."""
    if len(frames) < 2:
        return []
    diff = np.abs(np.diff(frames.astype(np.int16), axis=0)) > threshold
    still = ~diff.reshape(len(diff), -1).any(axis=1)  # still[i]: nothing moved from sample i to i + 1
    spans, start = [], None
    for i, s in enumerate([*still, False]):
        if s and start is None:
            start = i
        elif not s and start is not None:
            a, b = t0 + start / fps, t0 + i / fps
            if b - a >= min_idle - 1e-9:
                spans.append((round(a, 3), round(b, 3)))
            start = None
    return spans


def idle_stretches(
    path: str | Path,
    trim: tuple[float, float] | None = None,
    fps: float = 4.0,
    threshold: int = 12,
    min_idle: float = 1.0,
) -> list[tuple[float, float]]:
    """Where ``path`` (within ``trim``) holds still for ``min_idle`` seconds or more: on an agent's or a person's
    screen recording, the page loads and waits between actions, ready to trim out or speed-ramp through. Times are
    seconds in the clip (trim included)."""
    if min_idle <= 0:
        raise ValueError("min_idle must be more than 0 seconds")
    path = Path(path)
    info = probe_video(path)
    w = min(SAMPLE_WIDTH, info.width) // 2 * 2
    h = max(2, round(info.height * w / info.width) // 2 * 2)
    frames = _gray_frames(path, trim, fps, w, h)
    return idle_spans(frames, fps, trim[0] if trim else 0.0, threshold, min_idle)


def idle_shots(
    clip: str,
    spans: list[tuple[float, float]],
    start: float,
    end: float,
    idle_speed: float = 4.0,
    min_shot: float = 0.2,
    fps: int = 30,
) -> list[dict]:
    """Reel shots that cover ``clip`` from ``start`` to ``end`` seconds in order: each still stretch in ``spans`` (as
    ``idle_stretches`` returns them) plays at ``idle_speed``, everything between at 1x. Each shot carries its
    ``trim``, its ``speed`` (left out at 1x) and its length in seconds, ready to paste into a reel's ``shots``. Lengths
    are whole frames at ``fps``, rounded down with half a frame to spare, so a shot never plays past its trim when the
    reel rounds its cuts to frames. A piece that would last less than ``min_shot`` seconds on screen (a reel shot's
    minimum) is left out."""
    if idle_speed <= 0:
        raise ValueError("idle_speed must be more than 0")
    if end <= start:
        raise ValueError("end must be after start")
    pieces, t = [], start
    for a, b in sorted(spans):
        a, b = max(a, start), min(b, end)
        if b <= a:
            continue
        if a > t:
            pieces.append((t, a, 1.0))
        pieces.append((a, b, float(idle_speed)))
        t = b
    if end > t:
        pieces.append((t, end, 1.0))
    shots = []
    for a, b, speed in pieces:
        seconds = round(math.floor(((b - a) / speed - 0.5 / fps) * fps + 1e-9) / fps, 3)
        if seconds < min_shot:
            continue
        src: dict = {"video": clip, "trim": [round(a, 3), round(b, 3)]}
        if speed != 1.0:
            src["speed"] = speed
        shots.append({"id": f"{'wait' if speed != 1.0 else 'act'}{len(shots) + 1}", "source": src, "duration": seconds})
    return shots


@lru_cache(maxsize=64)
def cached_focus(path: str, mtime_ns: int, trim: tuple[float, float] | None) -> tuple[float, float] | None:
    """``active_rect(path, trim).focus``, measured once per clip version and trim (a reel with several formats, or
    validate then render, loads the same shot more than once). ``mtime_ns`` is only part of the cache key."""
    f = active_rect(path, trim).focus
    return (float(f[0]), float(f[1])) if f else None
