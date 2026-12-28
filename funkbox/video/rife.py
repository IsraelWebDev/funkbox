"""In-between frames with RIFE, a small neural network, when its program is installed (optional).

funkbox runs the released ``rife-ncnn-vulkan`` program (MIT) from ``rife_dir`` as a separate process on whatever GPU
Vulkan finds. It draws fast motion much better than ffmpeg's block matching, but it would also morph one shot into
the next, so the frames are split at the cuts first.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Iterator

import numpy as np
from PIL import Image

from funkbox.media import require_ffmpeg

MODEL = "rife-v4.6"  # the newest one in the release, and the only kind that draws any number of frames
CHUNK = 60  # source frames per run, so a long piece does not fill the disk with pictures
CUT = 18.0  # a cut: the picture changes by this much more (0..255, on a thumbnail) than it did a frame earlier


def program() -> Path | None:
    """The installed RIFE program, or None. Its folder comes from the configuration, never from a tool call."""
    from funkbox import config

    d = config.get().rife_dir
    exe = d / ("rife-ncnn-vulkan.exe" if os.name == "nt" else "rife-ncnn-vulkan")
    return exe if exe.is_file() and (d / MODEL).is_dir() else None


def read_frames(path: Path, start: float, length: float, fps: float, size: tuple[int, int]) -> Iterator[np.ndarray]:
    w, h = size
    cmd = [require_ffmpeg(), "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path)]
    cmd += ["-vf", f"setpts=PTS-STARTPTS,fps={fps:g},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert p.stdout
    try:
        while len(buf := p.stdout.read(w * h * 3)) == w * h * 3:
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.kill()
        p.stdout.close()
        p.wait()


def chunks(frames: Iterator[np.ndarray]) -> Iterator[tuple[list[np.ndarray], np.ndarray | None]]:
    """Runs of frames without a cut, at most CHUNK long, each with the frame that follows it in the same shot (what
    its last frame moves towards), or None when the shot ends there."""
    run: list[np.ndarray] = []
    thumb, moved = None, 0.0
    for fr in frames:
        small = np.asarray(Image.fromarray(fr).resize((64, 36), Image.BOX)).astype(np.float32)
        change = 0.0 if thumb is None else float(np.abs(small - thumb).mean())
        cut = min(change, change - moved) > CUT
        thumb, moved = small, 0.0 if cut else change
        if run and cut:
            yield run, None
            run = []
        elif len(run) == CHUNK:
            yield run, fr
            run = []
        run.append(fr)
    if run:
        yield run, None


def _draw(exe: Path, run: list[np.ndarray], count: int, tmp: Path) -> list[Path]:
    """``count`` pictures spread evenly over ``run``, the first one on its first frame."""
    a, b = tmp / "in", tmp / "out"
    a.mkdir()
    b.mkdir()
    for i, fr in enumerate(run):
        Image.fromarray(fr).save(a / f"{i:08d}.png", compress_level=1)
    model = exe.parent / MODEL
    r = subprocess.run(
        [str(exe), "-i", str(a), "-o", str(b), "-n", str(count), "-m", str(model)], capture_output=True, cwd=exe.parent
    )
    got = sorted(b.glob("*.png"))
    if r.returncode != 0 or len(got) != count:
        why = r.stderr.decode("utf-8", "replace").strip()[-300:]
        raise RuntimeError(f"RIFE drew {len(got)} of {count} frames (exit code {r.returncode}): {why}")
    return got


def interpolate(exe: Path, frames: Iterator[np.ndarray], ratio: float) -> Iterator[np.ndarray]:
    """``ratio`` frames out for each one in, on the same timeline."""
    done = seen = 0
    for run, after in chunks(frames):
        seen += len(run)
        want = round(seen * ratio) - done
        done += want
        if len(run) == 1 and after is None:
            yield from [run[0]] * want  # a one-frame shot: nothing to move towards
            continue
        shown = [*run, after] if after is not None else run
        with tempfile.TemporaryDirectory(prefix="funkbox-rife-") as td:
            for p in _draw(exe, shown, round(want * len(shown) / len(run)), Path(td))[:want]:
                yield np.asarray(Image.open(p).convert("RGB"))
