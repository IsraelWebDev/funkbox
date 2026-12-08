"""``funkbox loop extend LOOP.mp4 --minutes 60``: repeat a short seamless loop into a long video (a lo-fi or study
stream background, a long ambient upload) without re-encoding it.

The clip's seam is checked first, exactly as ``loop fits`` checks it (the last-to-first step against the typical
step between frames); a clip that jumps at the join is refused, since repeating it would jump every few seconds.
``--force`` repeats it anyway. The video is then repeated with ffmpeg's ``-stream_loop`` and a stream copy, so an
hour of video takes seconds, not a render. The clip's own audio is dropped. ``--audio mix.mp3`` lays one continuous
audio file under the whole video (encoded once to AAC, never cut where the picture repeats); without a length, the
video runs as long as that audio.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from funkbox.loops.fits import decode_small, probe, seam_rule
from funkbox.media import require_ffmpeg

MAX_SECONDS = 12 * 3600  # a guard against a typo such as --minutes 6000


@dataclass(frozen=True)
class Extended:
    path: Path
    seconds: float
    repeats: float  # how many times the clip plays, e.g. 900.0 for a 4 s loop over an hour
    seam: str  # the seam check's line
    audio: str | None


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
) -> Extended:
    """Repeat ``src`` to ``seconds`` long (or to the length of ``audio``) into ``out``, with a stream copy."""
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise ValueError(f"{src}: no such file")
    if audio is not None and not Path(audio).is_file():
        raise ValueError(f"{audio}: no such file")
    if out.resolve() == src.resolve():
        raise ValueError("the output must be a new file, not the loop itself")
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
    cmd = [require_ffmpeg(), "-v", "error", "-y", "-stream_loop", "-1", "-i", str(src)]
    if audio is not None:
        cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-map", "0:v:0", "-an"]
    cmd += ["-c:v", "copy", "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError(f"ffmpeg could not extend {src.name}: {r.stderr[-300:]}")
    return Extended(out, seconds, seconds / info.seconds, seam.line(), str(audio) if audio else None)
