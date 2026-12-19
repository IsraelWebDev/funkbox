"""``funkbox loop extend LOOP.mp4 --minutes 60``: repeat a short seamless loop into a long video (a lo-fi or study
stream background, a long ambient upload) without re-encoding it.

The clip's seam is checked first, exactly as ``loop fits`` checks it (the last-to-first step against the typical
step between frames); a clip that jumps at the join is refused, since repeating it would jump every few seconds.
``--force`` repeats it anyway. The video is then repeated with ffmpeg's ``-stream_loop`` and a stream copy, so an
hour of video takes seconds, not a render. The clip's own audio is dropped. ``--audio mix.mp3`` lays one continuous
audio file under the whole video (encoded once to AAC, never cut where the picture repeats); without a length, the
video runs as long as that audio.

A stream copy keeps the loop's own bitrate, so a loop rendered at a high bitrate makes a very large hour (a 4 s,
24 MB loop repeated for an hour is about 21.8 GB). ``projected_bytes`` estimates the output size before anything is
written, and ``--bitrate 8M`` re-encodes only the short loop once (H.264, a keyframe on its first frame) before the
repeat, so the hour stays a stream copy and still takes seconds.
"""

from __future__ import annotations

import math

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from funkbox.loops.fits import decode_small, probe, seam_rule
from funkbox.media import require_ffmpeg

MAX_SECONDS = 12 * 3600  # a guard against a typo such as --minutes 6000
AUDIO_BPS = 192_000  # --audio is encoded to AAC at 192 kb/s
LARGE_BYTES = 4 * 1024**3  # above this, the CLI warns before writing and suggests --bitrate
_BITRATE = re.compile(r"^(\d+(?:\.\d+)?)([kKmM]?)$")


@dataclass(frozen=True)
class Extended:
    path: Path
    seconds: float
    repeats: float  # how many times the clip plays, e.g. 900.0 for a 4 s loop over an hour
    seam: str  # the seam check's line
    audio: str | None
    size_bytes: int = 0  # the written file's size
    bitrate: str | None = None  # the --bitrate the loop was re-encoded to, if any

    @property
    def wraps(self) -> int:
        """How many times the loop point (last frame into first) is seen: once between each two plays."""
        return max(0, math.ceil(self.repeats - 1e-6) - 1)


def parse_bitrate(text: str) -> int:
    """``"8M"``, ``"2500k"`` or ``"800000"`` as bits per second; raises ValueError for anything else."""
    m = _BITRATE.match(str(text).strip())
    if not m or float(m.group(1)) <= 0:
        raise ValueError(f"bitrate {text!r}: give bits per second such as 8M or 2500k")
    bps = float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()]
    if not 100_000 <= bps <= 200_000_000:
        raise ValueError(f"bitrate {text!r} is out of range (100k-200M)")
    return int(bps)


def projected_bytes(src: Path, seconds: float, *, audio: bool = False, bitrate: str | None = None) -> int:
    """About how large ``extend`` will make the output: the loop's bytes per second (or ``bitrate``) times the
    length, plus the AAC audio when ``audio`` is laid under it. Nothing is written."""
    info = probe(Path(src))
    if not info.seconds:
        raise ValueError(f"{src}: length unknown")
    video_bps = parse_bitrate(bitrate) if bitrate else info.size_bytes * 8 / info.seconds
    return int((video_bps + (AUDIO_BPS if audio else 0)) * seconds / 8)


def human_bytes(n: float) -> str:
    """``21801355946`` -> ``"21.8 GB"`` (decimal units, as upload limits are usually given)."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} GB"


def _reencode(src: Path, dst: Path, bitrate: str, frames: int) -> None:
    """The loop once, as H.264 at ``bitrate``: one closed GOP per loop, so every repeat starts on a keyframe."""
    bps = parse_bitrate(bitrate)
    cmd = [require_ffmpeg(), "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-an", "-c:v", "libx264"]
    cmd += ["-b:v", str(bps), "-maxrate", str(bps), "-bufsize", str(2 * bps), "-pix_fmt", "yuv420p"]
    cmd += ["-g", str(max(1, frames)), "-keyint_min", str(max(1, frames)), "-sc_threshold", "0", "-bf", "0", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError(f"ffmpeg could not re-encode {src.name} at {bitrate}: {r.stderr[-300:]}")


def audio_seconds(path: Path) -> float:
    """The length of an audio (or any media) file, read from ``ffmpeg -i``."""
    r = subprocess.run([require_ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=30)
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", r.stderr)
    if not d or not re.search(r"Stream #\S+.*?: Audio:", r.stderr):
        raise ValueError(f"{path}: no audio stream found")
    return int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))


def extend(
    src: Path,
    out: Path,
    *,
    seconds: float | None = None,
    audio: Path | None = None,
    force: bool = False,
    bitrate: str | None = None,
) -> Extended:
    """Repeat ``src`` to ``seconds`` long (or to the length of ``audio``) into ``out``, with a stream copy.

    With ``bitrate`` (e.g. ``"8M"``), the loop is first re-encoded once at that bitrate, then repeated."""
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise ValueError(f"{src}: no such file")
    if audio is not None and not Path(audio).is_file():
        raise ValueError(f"{audio}: no such file")
    if out.resolve() == src.resolve():
        raise ValueError("the output must be a new file, not the loop itself")
    if bitrate is not None:
        parse_bitrate(bitrate)  # a bad value stops before any work
    if seconds is None:
        if audio is None:
            raise ValueError("give a length (--minutes or --seconds) or --audio to run as long as the audio")
        seconds = audio_seconds(Path(audio))
    if not 0 < seconds <= MAX_SECONDS:
        raise ValueError(f"length {seconds:g} s is out of range (0-{MAX_SECONDS // 3600} h)")
    info = probe(src)
    if not info.seconds:
        raise ValueError(f"{src}: length unknown")
    seam = seam_rule(decode_small(src, info))
    if seam.status == "FAIL" and not force:
        raise ValueError(f"{src.name}: {seam.detail}; repeating it would jump every {info.seconds:.2f} s (--force)")
    out.parent.mkdir(parents=True, exist_ok=True)
    loop_src = src
    tmp = out.with_name(f".{out.stem}.loop.mp4")
    if bitrate is not None:
        _reencode(src, tmp, bitrate, _count_frames(src))
        loop_src = tmp
    try:
        _repeat(loop_src, out, seconds, audio)
    finally:
        tmp.unlink(missing_ok=True)
    return Extended(
        out,
        seconds,
        seconds / info.seconds,
        seam.line(),
        str(audio) if audio else None,
        size_bytes=out.stat().st_size,
        bitrate=bitrate,
    )


def _count_frames(src: Path) -> int:
    """The number of frames in ``src``, decoded with ffmpeg (``frame=N`` in its progress line)."""
    r = subprocess.run(
        [require_ffmpeg(), "-hide_banner", "-i", str(src), "-map", "0:v:0", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    found = re.findall(r"frame=\s*(\d+)", r.stderr)
    return int(found[-1]) if found else 0


def _repeat(src: Path, out: Path, seconds: float, audio: Path | None) -> None:
    cmd = [require_ffmpeg(), "-v", "error", "-y", "-stream_loop", "-1", "-i", str(src)]
    if audio is not None:
        cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-map", "0:v:0", "-an"]
    cmd += ["-c:v", "copy", "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError(f"ffmpeg could not extend {src.name}: {r.stderr[-300:]}")
