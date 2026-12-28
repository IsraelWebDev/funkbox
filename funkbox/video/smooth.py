"""In-between frames: slow motion that moves on every frame, and higher frame rates.

ffmpeg's motion interpolation (``minterpolate``) estimates how blocks move between two frames and draws the frames
between them. It starts afresh at a scene cut. Fast or crossing motion can smear, so look at the result.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

from funkbox.video import clip
from funkbox.video.clip import VideoError

MAX_FPS = 240  # interpolated frames per second of source
MAX_SOURCE_S = 120.0  # longer pieces take many minutes: trim first
MAX_SIDE = 1920
_MCI = "mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"


def _filter(rate: float, size: tuple[int, int] | None = None) -> str:
    """The filter chain to ``rate`` frames per second of source. The filter needs frames past the end to finish the
    last ones, so the last frame is repeated and the caller cuts to length."""
    scale = f"scale={size[0]}:{size[1]}," if size else ""
    return f"{scale}tpad=stop_mode=clone:stop=4,minterpolate=fps={rate:g}:{_MCI}"


def _fit(w: int, h: int) -> tuple[int, int] | None:
    """The size to work at when the video is over MAX_SIDE, else None (leave it)."""
    k = MAX_SIDE / max(w, h)
    return None if k >= 1 else (int(w * k) // 2 * 2, int(h * k) // 2 * 2)


def _atempo(speed: float) -> str:
    """Slow the sound with its pitch kept; one atempo goes down to half speed."""
    parts = []
    while speed < 0.5:
        parts.append("atempo=0.5")
        speed /= 0.5
    return ",".join([*parts, f"atempo={speed:g}"])


def smooth(path, speed: float = 1.0, fps: float | None = None, out_dir=None, name: str = "") -> Path:
    """A new file with in-between frames. ``speed`` under 1 plays slower (0.5 = half speed, twice as long); ``fps`` is
    the frame rate of the result (default: the source's when slowed, else 60). The sound is slowed at the same pitch."""
    inf = clip.info(path)
    if not 0.1 <= speed <= 1:
        raise VideoError(f"smooth: speed must be between 0.1 and 1 (got {speed:g})")
    if inf.fps <= 0:
        raise VideoError(f"{inf.path.name}: ffmpeg does not report its frame rate")
    out_fps = float(fps) if fps else (inf.fps if speed < 1 else 60.0)
    if not 1 <= out_fps <= 120:
        raise VideoError(f"smooth: fps must be between 1 and 120 (got {out_fps:g})")
    rate = out_fps / speed
    if rate <= inf.fps * 1.01:
        raise VideoError(f"smooth: {inf.path.name} already has {inf.fps:g} fps; nothing to add for {rate:g}")
    if rate > MAX_FPS:
        raise VideoError(
            f"smooth: {out_fps:g} fps at speed {speed:g} needs {rate:g} frames a second (at most {MAX_FPS})"
        )
    if inf.duration > MAX_SOURCE_S:
        raise VideoError(f"smooth: {inf.duration:.0f}s is long for this (at most {MAX_SOURCE_S:g}s); trim it first")
    tag = f"slow{speed:g}".replace(".", "_") if speed < 1 else f"{out_fps:g}fps".replace(".", "_")
    out = clip._out_path(inf.path, out_dir, name or clip._default_name(inf.path, tag))
    args = ["-i", str(inf.path), "-vf", f"{_filter(rate, _fit(inf.width, inf.height))},setpts=PTS/{speed:g}"]
    args += ["-r", f"{out_fps:g}", "-t", f"{inf.duration / speed:.3f}"]
    if inf.audio:
        args += [*(["-af", _atempo(speed)] if speed < 1 else []), "-c:a", "aac", "-b:a", "192k"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    _encode([*args, "-y", str(out)], out)
    return out


def _encode(args: list[str], out: Path) -> None:
    r = clip._run(args)
    if r.returncode != 0:
        out.unlink(missing_ok=True)
        raise VideoError("ffmpeg smooth failed: " + r.stderr.decode("utf-8", "replace").strip()[-300:])


def rate_for(source_fps: float, fps: int, speed: tuple[float, float]) -> int | None:
    """Frames per second of source a reel shot needs so that each output frame is a new picture; None when the clip
    already has them."""
    need = min(MAX_FPS, math.ceil(fps / min(speed)))
    return None if source_fps >= need * 0.99 else need


def cached_piece(path: Path, start: float, length: float, rate: int, size: tuple[int, int]) -> Path:
    """``length`` seconds of ``path`` from ``start`` at ``rate`` fps, made once and kept (a reel is rendered often)."""
    from funkbox.config import funk_out
    from funkbox.stills.render import fence_out

    if length > MAX_SOURCE_S:
        raise VideoError(f"smooth: {path.name}: the shot uses {length:.0f}s of source (at most {MAX_SOURCE_S:g}s)")
    d = fence_out(funk_out() / "video" / "smooth-cache")
    d.mkdir(parents=True, exist_ok=True)
    key = f"{clip._stab_key(path)}|{start:.3f}|{length:.3f}|{rate}|{size}|{_MCI}"
    out = d / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.mp4"
    if not out.is_file():
        part = out.with_suffix(".part.mp4")  # an interrupted render must not leave half a clip in the cache
        args = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path), "-an"]
        args += ["-vf", f"setpts=PTS-STARTPTS,{_filter(rate, size)}"]
        args += ["-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p"]
        _encode([*args, "-y", str(part)], part)
        part.replace(out)
    return out
