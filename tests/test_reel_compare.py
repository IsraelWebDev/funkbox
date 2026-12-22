"""`funkbox reel render --compare`: every rendered format side by side in one labelled, in-sync video."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from funkbox.media import ffmpeg_exe
from funkbox.reel import compare

FFMPEG = ffmpeg_exe()
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")


def _clip(path: Path, w: int, h: int, seconds: float = 1.0, audio: bool = False) -> Path:
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={w}x{h}:r=30:d={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-t", str(seconds), "-i", "sine=f=440:r=44100", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


def _probe(path: Path) -> dict:
    exe = Path(FFMPEG)
    probe = exe.with_name(exe.name.replace("ffmpeg", "ffprobe"))
    if not probe.exists():
        pytest.skip("ffprobe not available")
    r = subprocess.run(
        [str(probe), "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True,
        check=True,
    )
    return json.loads(r.stdout)


def test_tile_widths_keep_aspect_and_are_even():
    assert compare.tile_widths([(1080, 1920), (1920, 1080), (1080, 1080), (1080, 1350)], 720) == [404, 1280, 720, 576]
    assert all(w % 2 == 0 for w in compare.tile_widths([(1001, 999), (333, 777)], 401))


def test_label_strip_spans_tiles_and_gaps():
    img = compare.label_strip(["9x16", "16x9"], [404, 1280], gap=24, height=72)
    assert img.size == (404 + 24 + 1280, 72)


def test_filtergraph_scales_pads_and_stacks():
    g = compare.filtergraph(3, [404, 1280, 720], 720, gap=24)
    assert "[0:v]scale=404:720" in g and "pad=428:720" in g  # all but the last get the gap on the right
    assert "[2:v]scale=720:720" in g and "pad=720:720" in g
    assert "hstack=inputs=3:shortest=1[row]" in g
    assert "[row][3:v]vstack=inputs=2:shortest=1" in g  # the label image is the input after the videos


def test_needs_two_formats(tmp_path):
    with pytest.raises(ValueError, match="two or more"):
        compare.compare_video([("9x16", tmp_path / "a.mp4", 1080, 1920)], tmp_path / "o.mp4")
    one = SimpleNamespace(paths={"mp4": str(tmp_path / "ad-9x16.mp4")}, width=1080, height=1920)
    assert compare.compare_outputs([one], "ad") is None


@needs_ffmpeg
def test_compare_outputs_writes_labelled_side_by_side(tmp_path):
    a = _clip(tmp_path / "ad-9x16.mp4", 108, 192, audio=True)
    b = _clip(tmp_path / "ad-16x9.mp4", 192, 108)
    outs = [
        SimpleNamespace(paths={"mp4": str(a)}, width=108, height=192),
        SimpleNamespace(paths={"mp4": str(b)}, width=192, height=108),
    ]
    out = compare.compare_outputs(outs, "ad", height=120)
    assert out == tmp_path / "ad-formats.mp4" and out.is_file()
    streams = _probe(out)["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (68 + compare.GAP + 214, 120 + compare.LABEL_H)
    assert any(s["codec_type"] == "audio" for s in streams)  # the first format's audio


def test_render_cli_has_compare_flag():
    from funkbox.cli import build_parser

    a = build_parser().parse_args(["reel", "render", "x.reel.json", "--compare"])
    assert a.compare is True
    assert build_parser().parse_args(["reel", "render", "x.reel.json"]).compare is False
