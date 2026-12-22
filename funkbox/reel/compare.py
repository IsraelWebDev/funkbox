"""One sign-off video for a reel rendered in several formats: every format's render side by side, in sync.

``funkbox reel render X.reel.json --compare`` (and ``reel_render(compare=true)``) writes ``<name>-formats.mp4`` next to
the renders: each format scaled to a common height, left to right in the order the reel declares them, a label row
with each format id underneath, and the first format's audio. Nothing is re-rendered: it only tiles the files that
``render`` just wrote, so what you watch is exactly what you will post.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from funkbox.media import font, require_ffmpeg

GAP = 24  # px between tiles
LABEL_H = 72  # px label row under the tiles
BG = (18, 20, 28)


def tile_widths(sizes: list[tuple[int, int]], height: int) -> list[int]:
    """Each tile's width at ``height``, rounded to an even number (yuv420p needs even sizes)."""
    return [max(2, round(height * w / h / 2) * 2) for w, h in sizes]


def label_strip(labels: list[str], widths: list[int], gap: int = GAP, height: int = LABEL_H) -> Image.Image:
    """The label row: each label centred under its tile."""
    total = sum(widths) + gap * (len(widths) - 1)
    img = Image.new("RGB", (total, height), BG)
    d = ImageDraw.Draw(img)
    f = font(int(height * 0.55))
    x = 0
    for label, w in zip(labels, widths):
        tw = d.textlength(label, font=f)
        d.text((x + (w - tw) / 2, height * 0.18), label, font=f, fill=(235, 238, 245))
        x += w + gap
    return img


def filtergraph(n: int, widths: list[int], height: int, gap: int = GAP) -> str:
    """Scale every input to ``height`` (padding all but the last on the right by ``gap``), stack them left to right,
    and put the label image (input ``n``) underneath."""
    bg = "0x%02x%02x%02x" % BG
    parts = []
    for i, w in enumerate(widths):
        pad_w = w + (gap if i < n - 1 else 0)
        parts.append(f"[{i}:v]scale={w}:{height},setsar=1,fps=30,pad={pad_w}:{height}:0:0:color={bg}[v{i}]")
    ins = "".join(f"[v{i}]" for i in range(n))
    parts.append(f"{ins}hstack=inputs={n}:shortest=1[row]" if n > 1 else "[v0]copy[row]")
    parts.append(f"[row][{n}:v]vstack=inputs=2:shortest=1,format=yuv420p[out]")
    return ";".join(parts)


def compare_video(videos: list[tuple[str, str | Path, int, int]], out: str | Path, height: int = 720) -> Path:
    """Write ``out``: ``videos`` = [(label, path, width, height), ...] side by side at ``height`` with a label row,
    the first video's audio (if any). Needs two or more videos."""
    if len(videos) < 2:
        raise ValueError("a format comparison needs two or more rendered formats")
    height = max(2, height // 2 * 2)
    widths = tile_widths([(w, h) for _, _, w, h in videos], height)
    out = Path(out)
    with tempfile.TemporaryDirectory() as td:
        strip = Path(td) / "labels.png"
        label_strip([lbl for lbl, *_ in videos], widths).save(strip)
        cmd = [require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
        for _, p, _, _ in videos:
            cmd += ["-i", str(p)]
        cmd += ["-loop", "1", "-i", str(strip)]
        cmd += ["-filter_complex", filtergraph(len(videos), widths, height), "-map", "[out]", "-map", "0:a?"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-shortest", str(out)]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg compare failed: {r.stderr.decode('utf-8', 'replace').strip()[:400]}")
    return out


def compare_outputs(outs, name: str, height: int = 720) -> Path | None:
    """The comparison for a list of ``render.RenderOutput`` (one per format, named ``<name>-<format>.mp4``), written
    as ``<name>-formats.mp4`` beside them. None when fewer than two formats were rendered."""
    vids = []
    for o in outs:
        mp4 = o.paths.get("mp4")
        if not mp4:
            continue
        stem = Path(mp4).stem
        label = stem[len(name) + 1 :] if stem.startswith(name + "-") else stem
        vids.append((label, mp4, o.width, o.height))
    if len(vids) < 2:
        return None
    return compare_video(vids, Path(vids[0][1]).with_name(f"{name}-formats.mp4"), height)
