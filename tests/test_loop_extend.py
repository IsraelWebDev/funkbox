"""`funkbox loop extend LOOP.mp4 --minutes N`: a seamless loop repeated into a long video, with a stream copy."""

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from funkbox.loops.extend import extend
from funkbox.loops.fits import probe
from funkbox.media import ffmpeg_exe

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ffmpeg_exe()
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")


def _frames(n: int, w: int, h: int, cycles: float) -> np.ndarray:
    """A wave moving ``cycles`` periods over ``n`` frames: 1.0 wraps seamlessly, less jumps at the wrap."""
    x = np.linspace(0, 2 * np.pi, w, endpoint=False)
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        out[i] = (127.5 + 127.5 * np.sin(x + 2 * np.pi * cycles * i / n)).astype(np.uint8)[None, :, None]
    return out


def _encode(path: Path, frames: np.ndarray, fps: int = 10, audio: bool = False) -> Path:
    n, h, w, _ = frames.shape
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps)]
    cmd += ["-i", "-"]
    if audio:
        cmd += ["-f", "lavfi", "-t", f"{n / fps}", "-i", "anullsrc=r=44100:cl=stereo", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, input=frames.tobytes(), check=True)
    return path


def _tone(path: Path, seconds: float) -> Path:
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}", str(path)]
    subprocess.run(cmd, check=True)
    return path


def test_repeats_a_seamless_loop_to_the_length_asked_without_audio(tmp_path):
    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0), audio=True)  # 2 s
    res = extend(src, tmp_path / "long.mp4", seconds=30)
    info = probe(res.path)
    assert abs(info.seconds - 30) < 0.3
    assert (info.width, info.height, info.codec) == (64, 112, "h264")
    assert not info.has_audio  # the clip's own sound is dropped
    assert abs(res.repeats - 15) < 0.1 and res.seam.startswith("ok")


def test_audio_sets_the_length_and_plays_under_the_whole_video(tmp_path):
    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0))
    mix = _tone(tmp_path / "mix.wav", 7.0)
    res = extend(src, tmp_path / "long.mp4", audio=mix)
    info = probe(res.path)
    assert info.has_audio and abs(info.seconds - 7.0) < 0.3


def test_refuses_a_clip_that_jumps_at_the_join_unless_forced(tmp_path):
    src = _encode(tmp_path / "cut.mp4", _frames(20, 64, 112, 0.6))
    with pytest.raises(ValueError, match="jumps at the loop point"):
        extend(src, tmp_path / "long.mp4", seconds=10)
    assert not (tmp_path / "long.mp4").exists()
    res = extend(src, tmp_path / "long.mp4", seconds=10, force=True)
    assert res.seam.startswith("FAIL") and res.path.is_file()


def test_needs_a_length_or_audio_and_a_new_output(tmp_path):
    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0))
    with pytest.raises(ValueError, match="give a length"):
        extend(src, tmp_path / "long.mp4")
    with pytest.raises(ValueError, match="out of range"):
        extend(src, tmp_path / "long.mp4", seconds=13 * 3600)
    with pytest.raises(ValueError, match="new file"):
        extend(src, src, seconds=10)


def test_cli(tmp_path):
    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0))
    env = {**os.environ, "PYTHONPATH": str(ROOT)}

    def run(*a):
        return subprocess.run(
            [sys.executable, "-m", "funkbox", "loop", "extend", *a], capture_output=True, text=True, env=env
        )

    r = run(str(src), "--minutes", "0.5")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "loop-extended.mp4").is_file() and "30 s" in r.stdout
    assert run(str(src), "--minutes", "1", "--seconds", "5").returncode == 2
    assert run(str(tmp_path / "missing.mp4"), "--seconds", "5").returncode == 1


def test_projected_bytes_scales_the_loop_and_adds_audio(tmp_path):
    from funkbox.loops.extend import AUDIO_BPS, projected_bytes

    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0))  # 2 s
    size = src.stat().st_size
    assert abs(projected_bytes(src, 60) - size * 30) <= 30
    assert projected_bytes(src, 60, audio=True) - projected_bytes(src, 60) == AUDIO_BPS * 60 // 8
    assert projected_bytes(src, 10, bitrate="8M") == 10_000_000


def test_parse_bitrate_and_human_bytes():
    from funkbox.loops.extend import human_bytes, parse_bitrate

    assert (
        parse_bitrate("8M") == 8_000_000 and parse_bitrate("2500k") == 2_500_000 and parse_bitrate("900000") == 900_000
    )
    for bad in ("fast", "8G", "-1M", "0", "50k", "500M"):
        with pytest.raises(ValueError):
            parse_bitrate(bad)
    assert (
        human_bytes(21_801_355_946) == "21.8 GB" and human_bytes(512) == "512 B" and human_bytes(3_600_000) == "3.6 MB"
    )


def test_bitrate_reencodes_the_loop_once_and_shrinks_the_output(tmp_path):
    frames = np.random.default_rng(1).integers(0, 255, (20, 112, 64, 3), dtype=np.uint8)
    frames[-1] = frames[0]  # noise is a hard case for the encoder; a matching last frame keeps the seam check happy
    src = _encode(tmp_path / "loop.mp4", frames)
    plain = extend(src, tmp_path / "plain.mp4", seconds=20, force=True)
    small = extend(src, tmp_path / "small.mp4", seconds=20, force=True, bitrate="200k")
    info = probe(small.path)
    assert abs(info.seconds - 20) < 0.3 and info.codec == "h264"
    assert small.size_bytes < plain.size_bytes * 0.6 and small.bitrate == "200k"
    assert not list(tmp_path.glob(".*.loop.mp4"))  # the re-encoded loop is cleaned up
    with pytest.raises(ValueError, match="bitrate"):
        extend(src, tmp_path / "bad.mp4", seconds=5, bitrate="fast")
    assert not (tmp_path / "bad.mp4").exists()


def test_cli_prints_the_size_and_warns_when_large(tmp_path, monkeypatch, capsys):
    src = _encode(tmp_path / "loop.mp4", _frames(20, 64, 112, 1.0))
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    r = subprocess.run(
        [sys.executable, "-m", "funkbox", "loop", "extend", str(src), "--seconds", "10", "--bitrate", "300k"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    assert "size: about 375.0 KB" in r.stdout and "re-encoded at 300k" in r.stdout and "--bitrate 8M" not in r.stdout

    import argparse

    import funkbox.loops.extend as ext
    from funkbox.loops import cli

    monkeypatch.setattr(ext, "LARGE_BYTES", 1)  # any size is "large" now
    args = argparse.Namespace(
        file=str(src), minutes=None, seconds=4.0, audio=None, force=False, bitrate=None, out=str(tmp_path / "w.mp4")
    )
    assert cli.cmd_extend(args) == 0
    assert "--bitrate 8M re-encodes the loop once" in capsys.readouterr().out
