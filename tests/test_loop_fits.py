"""`funkbox loop fits FILE --target canvas|square`: a finished file checked against a target's rules and its seam."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from funkbox.loops.fits import check, passed, seam_rule
from funkbox.media import ffmpeg_exe

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = ffmpeg_exe()
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")


def _frames(n: int, w: int, h: int, cycles: float) -> np.ndarray:
    """A horizontal wave that moves ``cycles`` periods over the ``n`` frames: 1.0 wraps seamlessly, less jumps."""
    x = np.linspace(0, 2 * np.pi, w, endpoint=False)
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        row = (127.5 + 127.5 * np.sin(x + 2 * np.pi * cycles * i / n)).astype(np.uint8)
        out[i] = row[None, :, None]
    return out


def _encode(path: Path, frames: np.ndarray, fps: int = 10, audio: bool = False, codec: str = "libx264") -> Path:
    n, h, w, _ = frames.shape
    cmd = [FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps)]
    cmd += ["-i", "-"]
    if audio:
        cmd += ["-f", "lavfi", "-t", f"{n / fps}", "-i", "anullsrc=r=44100:cl=stereo", "-shortest"]
    cmd += ["-c:v", codec, "-pix_fmt", "yuv420p"]
    if codec == "libx264":
        cmd += ["-preset", "ultrafast", "-crf", "18"]
    cmd += [str(path)]
    subprocess.run(cmd, input=frames.tobytes(), check=True)
    return path


def _by_name(rules):
    return {r.name: r for r in rules}


def test_seam_rule_passes_a_wave_that_wraps_and_fails_one_that_jumps():
    assert seam_rule(_frames(30, 64, 32, 1.0)).status == "ok"
    bad = seam_rule(_frames(30, 64, 32, 0.6))  # stops 60% of the way round: a jump back at the wrap
    assert bad.status == "FAIL" and "jumps at the loop point" in bad.detail


def test_seam_rule_calls_a_still_picture_static_and_refuses_too_few_frames():
    still = np.full((10, 16, 16, 3), 80, np.uint8)
    assert seam_rule(still).status == "ok" and "static" in seam_rule(still).detail
    assert seam_rule(still[:2]).status == "FAIL"


@needs_ffmpeg
def test_a_seamless_canvas_file_fits(tmp_path):
    f = _encode(tmp_path / "ok.mp4", _frames(30, 720, 1280, 1.0))
    rules = check(f, "canvas")
    r = _by_name(rules)
    assert passed(rules)
    for name in ("shape", "size", "length", "format", "codec", "audio", "seam"):
        assert r[name].status == "ok", r[name].line()
    assert r["file"].status == "info" and r["file"].detail.endswith("MB")


@needs_ffmpeg
def test_a_canvas_file_that_jumps_at_the_wrap_fails_only_the_seam(tmp_path):
    f = _encode(tmp_path / "cut.mp4", _frames(30, 720, 1280, 0.6))
    r = _by_name(check(f, "canvas"))
    assert r["seam"].status == "FAIL"
    assert all(x.status != "FAIL" for k, x in r.items() if k != "seam")


@needs_ffmpeg
def test_canvas_names_each_rule_a_file_breaks(tmp_path):
    f = _encode(tmp_path / "wide.mp4", _frames(20, 640, 360, 1.0))  # 16:9, short side 360, 2 s
    rules = check(f, "canvas")
    r = _by_name(rules)
    assert not passed(rules)
    assert r["shape"].status == "FAIL" and "needs 9:16" in r["shape"].detail
    assert r["size"].status == "FAIL" and "360 px" in r["size"].detail
    assert r["length"].status == "FAIL" and "needs 3-8 s" in r["length"].detail


@needs_ffmpeg
def test_canvas_warns_about_an_audio_track_but_still_fits(tmp_path):
    f = _encode(tmp_path / "loud.mp4", _frames(30, 720, 1280, 1.0), audio=True)
    rules = check(f, "canvas")
    assert _by_name(rules)["audio"].status == "warn"
    assert passed(rules)


@needs_ffmpeg
def test_canvas_wants_h264_in_an_mp4(tmp_path):
    f = _encode(tmp_path / "loop.mkv", _frames(30, 720, 1280, 1.0), codec="mpeg4")
    r = _by_name(check(f, "canvas"))
    assert r["format"].status == "FAIL" and r["codec"].status == "FAIL"


@needs_ffmpeg
def test_square_has_no_length_or_size_rule(tmp_path):
    f = _encode(tmp_path / "sq.mp4", _frames(12, 240, 240, 1.0))  # 240 px, 1.2 s
    rules = check(f, "square")
    assert passed(rules)
    assert set(_by_name(rules)) == {"shape", "format", "codec", "seam", "file"}


@needs_ffmpeg
def test_signage_checks_16_9_and_a_15_to_30_s_length(tmp_path):
    ok = _encode(tmp_path / "screen.mp4", _frames(150, 1280, 720, 1.0))  # 15 s at 10 fps
    rules = check(ok, "signage")
    assert passed(rules), [r.line() for r in rules]
    short = _encode(tmp_path / "short.mp4", _frames(40, 1280, 720, 1.0))  # 4 s
    r = _by_name(check(short, "signage"))
    assert r["length"].status == "FAIL" and "needs 15-30 s" in r["length"].detail
    r = _by_name(check(ok, "signage-portrait"))
    assert r["shape"].status == "FAIL" and "needs 9:16" in r["shape"].detail
    assert "audio" not in r  # the screen's own sound is the shop's business: no audio rule


@needs_ffmpeg
def test_unknown_target(tmp_path):
    f = _encode(tmp_path / "sq.mp4", _frames(12, 240, 240, 1.0))
    with pytest.raises(ValueError, match="unknown target"):
        check(f, "billboard")


@needs_ffmpeg
def test_cli_exit_codes_and_json(tmp_path):
    good = _encode(tmp_path / "ok.mp4", _frames(30, 720, 1280, 1.0))
    bad = _encode(tmp_path / "cut.mp4", _frames(30, 720, 1280, 0.6))
    env = {**os.environ, "PYTHONPATH": str(ROOT)}

    def run(*a):
        return subprocess.run(
            [sys.executable, "-m", "funkbox", "loop", "fits", *a], capture_output=True, text=True, env=env
        )

    r = run(str(good), "--target", "canvas")
    assert r.returncode == 0 and "fits --target canvas" in r.stdout
    r = run(str(bad), "--target", "canvas", "--json")
    assert r.returncode == 1
    out = json.loads(r.stdout)
    assert out["ok"] is False and any(x["name"] == "seam" and x["status"] == "FAIL" for x in out["rules"])
    assert run(str(tmp_path / "missing.mp4"), "--target", "canvas").returncode == 2
