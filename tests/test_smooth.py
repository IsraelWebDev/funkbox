"""In-between frames: video smooth, and "smooth" on a slowed reel shot."""

import os
import subprocess
import sys

import numpy as np
import pytest

from funkbox import cli
from funkbox.media import require_ffmpeg
from funkbox.reel import framing
from funkbox.reel.schema import ReelError, parse_reel
from funkbox.reel.shotsource import VideoStream
from funkbox.video import clip, rife, smooth

W, H = 160, 90

#: stands in for the RIFE program: the same arguments, a plain cross-fade between the pictures
FAKE_RIFE = """#!{python}
import sys
from pathlib import Path
from PIL import Image
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
src, n = sorted(Path(a["-i"]).glob("*.png")), int(a["-n"])
with open(Path(__file__).parent / "runs.txt", "a") as f:
    f.write(f"{{len(src)}} {{n}}\\n")
if Path(__file__).with_name("broken").exists():
    sys.exit("vkCreateInstance failed")
for i in range(n):
    at = i * len(src) / n
    k = min(int(at), len(src) - 1)
    pair = [Image.open(src[j]) for j in (k, min(k + 1, len(src) - 1))]
    Image.blend(*pair, at - k).save(Path(a["-o"]) / f"{{i + 1:08d}}.png")
"""


@pytest.fixture(autouse=True)
def no_rife(monkeypatch):
    monkeypatch.setenv("FUNK_RIFE_DIR", "off")  # whatever this machine has installed


@pytest.fixture
def fake_rife(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("the stand-in is a script; Windows runs only .exe files")
    d = tmp_path / "rife"
    (d / "rife-v4.6").mkdir(parents=True)
    exe = d / "rife-ncnn-vulkan"
    exe.write_text(FAKE_RIFE.format(python=sys.executable))
    exe.chmod(0o755)
    monkeypatch.setenv("FUNK_RIFE_DIR", str(d))
    return d


def frames(path, fps, w=W, h=H):
    r = subprocess.run(
        [require_ffmpeg(), "-v", "error", "-i", str(path), "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo"]
        + ["-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3).astype(int)


def moving(path, fps, seconds=1.0, audio=False):
    """A soft textured patch crossing a grey frame at 60 px/s, drawn exactly at any frame rate."""
    yy, xx = np.mgrid[0:H, 0:W]
    out = []
    for i in range(round(fps * seconds)):
        x = 30 + 60 * i / fps
        d = np.hypot(xx - x, yy - 45)
        shade = 90 + 120 / (1 + np.exp((d - 22) / 2)) * (0.75 + 0.25 * np.sin((xx - x) / 3))
        out.append(np.repeat(shade[..., None], 3, 2).astype(np.uint8))
    args = [require_ffmpeg(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps)]
    args += ["-i", "-"] + (["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"] if audio else [])
    args += ["-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", "-y", str(path)]
    subprocess.run(args, input=np.stack(out).tobytes(), check=True)
    return path


def repeats(fr):
    return sum(np.abs(a - b).mean() < 0.05 for a, b in zip(fr, fr[1:]))


def test_the_new_frames_are_close_to_the_real_ones(work):
    """Drop every second frame of a 30 fps clip and draw it again: nearer to the truth than repeating a frame."""
    truth, low = frames(moving(work / "t.mp4", 30), 30), moving(work / "low.mp4", 15)
    got = frames(smooth.smooth(low, fps=30, name="sm-truth"), 30)
    assert len(got) == 30
    odd = range(3, 25, 2)
    new = np.mean([np.abs(got[i] - truth[i]).mean() for i in odd])
    repeated = np.mean([np.abs(truth[i - 1] - truth[i]).mean() for i in odd])
    assert new < 0.5 * repeated, (new, repeated)


def test_half_speed_is_twice_as_long_with_its_sound(work):
    p = smooth.smooth(moving(work / "a.mp4", 15, audio=True), speed=0.5, name="sm-half")
    i = clip.info(p)
    assert i.duration == pytest.approx(2.0, abs=0.12) and i.fps == 15 and i.audio
    assert not list(p.parent.glob("*.part.mp4"))
    assert repeats(frames(p, 15)[:-3]) == 0


@pytest.mark.parametrize(
    "kw, message",
    [
        ({"speed": 0}, "between 0.1 and 1"),
        ({"speed": 2}, "between 0.1 and 1"),
        ({"fps": 15}, "already has 15 fps"),
        ({"fps": 300}, "between 1 and 120"),
        ({"fps": 120, "speed": 0.2}, "at most 240"),
    ],
)
def test_bad_requests_say_why(work, kw, message):
    p = work / "b.mp4"
    if not p.exists():
        moving(p, 15)
    with pytest.raises(clip.VideoError, match=message):
        smooth.smooth(p, **kw)


def test_long_sources_are_refused(work, monkeypatch):
    monkeypatch.setattr(smooth, "MAX_SOURCE_S", 0.5)
    with pytest.raises(clip.VideoError, match="trim it first"):
        smooth.smooth(moving(work / "l.mp4", 15), fps=30)


def test_atempo_steps_multiply_to_the_speed():
    for s in (1.0, 0.5, 0.3, 0.1):
        steps = [float(x.removeprefix("atempo=")) for x in smooth._atempo(s).split(",")]
        assert np.prod(steps) == pytest.approx(s, abs=1e-4) and min(steps) >= 0.5


def test_which_shots_need_new_frames():
    assert smooth.rate_for(30, 30, (0.5, 0.5)) == 60
    assert smooth.rate_for(60, 30, (0.5, 0.5)) is None  # the clip has them
    assert smooth.rate_for(30, 30, (1.0, 2.0)) is None
    assert smooth.rate_for(30, 30, (0.1, 1.0)) == smooth.MAX_FPS
    assert framing.decode_fps(30, (0.5, 0.5), 60) == 60  # and slow motion reads them
    assert framing.decode_fps(30, (0.5, 0.5), 25) == 30


def test_a_cached_piece_is_made_once_and_cut_to_the_trim(work):
    src = moving(work / "c.mp4", 15, seconds=2.0)
    p = smooth.cached_piece(src, 0.5, 1.0, 60, (W, H), 15)
    stamp = p.stat().st_mtime_ns
    assert smooth.cached_piece(src, 0.5, 1.0, 60, (W, H), 15) == p and p.stat().st_mtime_ns == stamp
    assert smooth.cached_piece(src, 0.0, 1.0, 60, (W, H), 15) != p
    v = VideoStream(p, W, H, 60, None, False, "native")
    try:
        first = v.frame(0).astype(int)
    finally:
        v.close()
    assert np.abs(first - frames(src, 15)[8]).mean() < 1.5  # 0.5 s in (frame 7.5)
    assert len(frames(p, 60)) == 60


def reel(source):
    return {
        "version": 3,
        "settings": {"width": 90, "height": 160, "fps": 30},
        "copy": "copy.json",
        "audio": {"voiceover": False},
        "shots": [{"id": "s1", "duration": 1.0, "source": source}],
    }


def test_smooth_is_for_video_only():
    with pytest.raises(ReelError, match="only a video source"):
        parse_reel(reel({"color": "#101010", "smooth": True}))
    assert parse_reel(reel({"video": "a.mp4", "speed": 0.5, "smooth": True})).shots[0].source.smooth


def test_cli(work, capsys):
    p = moving(work / "d.mp4", 15)
    assert cli.main(["video", "smooth", str(p), "--fps", "30", "--name", "sm-cli"]) == 0
    assert "30 fps" in capsys.readouterr().out


# ---------------------------------------------------------------- RIFE
def test_auto_takes_rife_only_when_it_is_installed(fake_rife, monkeypatch):
    assert smooth.engine_for() == "rife" and smooth.engine_for("ffmpeg") == "ffmpeg"
    monkeypatch.setenv("FUNK_RIFE_DIR", "off")
    assert smooth.engine_for() == "ffmpeg"
    with pytest.raises(clip.VideoError, match="not installed"):
        smooth.engine_for("rife")
    with pytest.raises(clip.VideoError, match="must be one of"):
        smooth.engine_for("magic")


def test_rife_frames_keep_the_timeline_and_the_sound(work, fake_rife):
    src = moving(work / "r.mp4", 15, seconds=2.0, audio=True)
    p = smooth.smooth(src, speed=0.5, name="sm-rife")
    i = clip.info(p)
    assert i.duration == pytest.approx(4.0, abs=0.12) and i.fps == 15 and i.audio
    got, real = frames(p, 15), frames(src, 15)
    assert len(got) == 60
    assert max(np.abs(got[2 * k] - real[k]).mean() for k in range(30)) < 1.5  # every real frame, at its own time


def test_rife_never_mixes_two_shots(work, fake_rife):
    dark, light = np.full((H, W, 3), 20, np.uint8), np.full((H, W, 3), 230, np.uint8)
    got = list(rife.interpolate(rife.program(), iter([dark] * 5 + [light] * 6), 4.0))
    assert len(got) == 44 and {int(f[0, 0, 0]) for f in got} == {20, 230}
    assert [int(f[0, 0, 0]) for f in got].index(230) == 20


def test_long_pieces_run_in_chunks_that_join_up(work, fake_rife, monkeypatch):
    monkeypatch.setattr(rife, "CHUNK", 8)
    ramp = [np.full((H, W, 3), 10 + 4 * i, np.uint8) for i in range(30)]
    got = [int(f[0, 0, 0]) for f in rife.interpolate(rife.program(), iter(ramp), 2.0)]
    assert len((fake_rife / "runs.txt").read_text().split("\n")) == 5  # four runs and the last newline
    assert got[:59] == [10 + 2 * i for i in range(59)]  # no step at a join


def test_an_uneven_rate_gives_the_right_number_of_frames(fake_rife):
    ramp = [np.full((H, W, 3), i, np.uint8) for i in range(97)]
    assert len(list(rife.interpolate(rife.program(), iter(ramp), 60 / 23.98))) == round(97 * 60 / 23.98)


def test_a_failing_rife_says_so_and_leaves_no_file(work, fake_rife):
    (fake_rife / "broken").touch()
    src = moving(work / "x.mp4", 15)
    with pytest.raises(clip.VideoError, match="vkCreateInstance failed.*engine ffmpeg"):
        smooth.smooth(src, fps=30, name="sm-broken")
    assert not list(work.rglob("sm-broken*"))


def test_a_reel_piece_is_kept_per_engine(work, fake_rife, monkeypatch):
    src = moving(work / "k.mp4", 15)
    a = smooth.cached_piece(src, 0.0, 1.0, 60, (W, H), 15)
    assert len(frames(a, 60)) == 60
    monkeypatch.setenv("FUNK_RIFE_DIR", "off")
    assert smooth.cached_piece(src, 0.0, 1.0, 60, (W, H), 15) != a
