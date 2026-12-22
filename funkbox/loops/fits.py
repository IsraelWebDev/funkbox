"""``funkbox loop fits FILE --target NAME``: check a finished video file against a delivery target's rules, and
whether it loops without a jump, before you upload it. Works on any MP4, made with funkbox or not.

One line per rule, each ``ok``, ``FAIL`` or ``warn``:

- shape (9:16 for ``canvas``, 1:1 for ``square``, 16:9 for ``signage``, 9:16 for ``signage-portrait``), the short
  side (``canvas``: 720-1080 px; ``signage``: 720-2160 px), the length (``canvas``: 3-8 s; ``signage``: 15-30 s), the
  container (MP4) and the video codec (H.264);
- an audio track is a ``warn`` for ``canvas`` (the song plays, not the clip's sound; upload guides report files with
  audio being turned away), never a FAIL;
- the seam: the step from the last frame to the first, measured on the decoded file and judged as
  ``funkbox.gl.loopcheck`` judges a render (against the typical step between frames);
- the file size is reported, not judged (Spotify's guidelines give no size limit).
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from funkbox.gl.loopcheck import SEAM_FACTOR, SEAM_SLACK, STATIC_STEP, seam_ratio
from funkbox.loops.targets import TARGETS
from funkbox.media import require_ffmpeg

SEAM_SIDE = 96  # frames are decoded with this short side for the seam test: enough to see a jump, fast
LENGTH_SLACK = 0.02  # s: container durations are rounded; 8.01 s still counts as 8 s


@dataclass(frozen=True)
class Rule:
    name: str
    status: str  # "ok" | "FAIL" | "warn" | "info"
    detail: str

    def line(self) -> str:
        return f"{self.status:<4} {self.name}: {self.detail}"


@dataclass(frozen=True)
class FileInfo:
    width: int
    height: int
    seconds: float | None
    container: str  # ffmpeg's input format list, e.g. "mov,mp4,m4a,3gp,3g2,mj2"
    codec: str  # the first video stream's codec, e.g. "h264"
    has_audio: bool
    size_bytes: int


def probe(path: Path) -> FileInfo:
    """Read size, length, container, codec and audio from ``ffmpeg -i`` (no ffprobe needed)."""
    r = subprocess.run([require_ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=30)
    err = r.stderr
    v = re.search(r"Stream #\S+.*?: Video: (\w+).*?(\d{2,5})x(\d{2,5})", err)
    if not v:
        raise ValueError(f"{path}: no video stream found")
    w, h = int(v.group(2)), int(v.group(3))
    rot = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?\d+)", err)
    if rot and abs(int(rot.group(1) or rot.group(2))) % 180 == 90:
        w, h = h, w
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", err)
    secs = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)) if d else None
    c = re.search(r"Input #0, ([\w,]+), from", err)
    return FileInfo(
        width=w,
        height=h,
        seconds=secs,
        container=c.group(1) if c else "",
        codec=v.group(1),
        has_audio=bool(re.search(r"Stream #\S+.*?: Audio:", err)),
        size_bytes=Path(path).stat().st_size,
    )


def decode_small(path: Path, info: FileInfo, side: int = SEAM_SIDE) -> np.ndarray:
    """Every frame of the file as an (n, h, w, 3) uint8 array, scaled so the short side is ``side`` px."""
    k = side / min(info.width, info.height)
    w, h = max(2, int(round(info.width * k)) // 2 * 2), max(2, int(round(info.height * k)) // 2 * 2)
    r = subprocess.run(
        [require_ffmpeg(), "-v", "error", "-i", str(path), "-an", "-vf", f"scale={w}:{h}:flags=area"]
        + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        timeout=300,
    )
    if r.returncode != 0:
        raise ValueError(f"{path}: could not decode: {r.stderr.decode(errors='replace')[-300:]}")
    n = len(r.stdout) // (w * h * 3)
    return np.frombuffer(r.stdout[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)


def _mad(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean())


def seam_rule(frames: np.ndarray) -> Rule:
    """The last-to-first step against the typical step, with loopcheck's thresholds."""
    if len(frames) < 3:
        return Rule("seam", "FAIL", f"only {len(frames)} frame(s): too short to loop")
    steps = [_mad(frames[i], frames[i + 1]) for i in range(len(frames) - 1)]
    typical = float(np.mean(steps))
    seam = _mad(frames[-1], frames[0])
    if typical < STATIC_STEP and seam < STATIC_STEP:
        return Rule("seam", "ok", "static: nothing moves, so it repeats without a jump")
    ratio = seam_ratio(seam, typical)
    times = f" ({ratio:.2f}x)" if ratio is not None else ""
    if seam > SEAM_FACTOR * typical + SEAM_SLACK:
        return Rule(
            "seam",
            "FAIL",
            f"jumps at the loop point: last frame to first is a step of {seam:.2f} vs a typical {typical:.2f}{times}",
        )
    return Rule(
        "seam", "ok", f"seamless: last frame to first is a step of {seam:.2f} vs a typical {typical:.2f}{times}"
    )


def check(path: Path, target: str, frames: np.ndarray | None = None) -> list[Rule]:
    """Every rule of ``target`` for the file at ``path``; ``frames`` skips decoding (tests)."""
    t = TARGETS.get(target)
    if t is None:
        raise ValueError(f"unknown target {target!r}; have {sorted(TARGETS)}")
    path = Path(path)
    info = probe(path)
    w, h = info.width, info.height
    out = []
    shape_ok = w * t.aspect[1] == h * t.aspect[0]
    out.append(Rule("shape", "ok" if shape_ok else "FAIL", f"{w}x{h}, needs {t.aspect[0]}:{t.aspect[1]}"))
    if t.short_side:
        lo, hi = t.short_side
        ok = lo <= min(w, h) <= hi
        out.append(Rule("size", "ok" if ok else "FAIL", f"short side {min(w, h)} px, needs {lo}-{hi} px"))
    if t.seconds:
        lo, hi = t.seconds
        if info.seconds is None:
            out.append(Rule("length", "FAIL", f"length unknown, needs {lo:g}-{hi:g} s"))
        else:
            ok = lo - LENGTH_SLACK <= info.seconds <= hi + LENGTH_SLACK
            out.append(Rule("length", "ok" if ok else "FAIL", f"{info.seconds:.2f} s, needs {lo:g}-{hi:g} s"))
    is_mp4 = "mp4" in info.container.split(",") and path.suffix.lower() == ".mp4"
    out.append(
        Rule("format", "ok" if is_mp4 else "FAIL", f"{path.suffix or 'no extension'} ({info.container}), needs MP4")
    )
    out.append(Rule("codec", "ok" if info.codec == "h264" else "FAIL", f"{info.codec}, needs H.264"))
    if target == "canvas":
        out.append(
            Rule("audio", "warn", "has an audio track: the song plays, not this; drop it with ffmpeg -an")
            if info.has_audio
            else Rule("audio", "ok", "no audio track")
        )
    if frames is None:
        frames = decode_small(path, info)
    out.append(seam_rule(frames))
    out.append(Rule("file", "info", f"{info.size_bytes / 1e6:.1f} MB"))
    return out


def passed(rules: list[Rule]) -> bool:
    return not any(r.status == "FAIL" for r in rules)
