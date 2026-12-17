"""funkbox reel activity: the box where a clip changes, as frame-rect fractions."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from funkbox import media
from funkbox.reel.activity import (
    active_mask,
    active_rect,
    active_windows,
    idle_shots,
    idle_spans,
    idle_stretches,
    rect_of,
)

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(media.ffmpeg_exe() is None, reason="needs ffmpeg")


def _clip(path: Path, box=(400, 120, 200, 120), w=960, h=540, n=24) -> Path:
    """A still 'desktop' with one 'window' (box = x, y, w, h in pixels) whose content changes every frame."""
    x, y, bw, bh = box
    rng = np.random.default_rng(1)

    def frames():
        for i in range(n):
            f = np.full((h, w, 3), 30, np.uint8)
            f[y : y + bh, x : x + bw] = 15
            k = (i % 4 + 1) * bh // 5  # 'output' scrolling in, line by line
            f[y : y + k, x : x + bw] = rng.integers(100, 255, (k, bw, 1), dtype=np.uint8)
            yield f

    media.encode(frames(), w, h, 12, path.with_suffix(""), mp4=True, gif=False, poster=False)
    return path


def test_rect_of_and_mask():
    frames = np.zeros((3, 10, 20), np.uint8)
    frames[1, 2:5, 4:8] = 200
    mask = active_mask(frames)
    assert mask.sum() == 12
    assert rect_of(mask, margin=0) == (0.2, 0.2, 0.2, 0.3)
    assert rect_of(np.zeros((10, 20), bool)) is None
    assert not active_mask(frames[:1]).any()


def test_active_rect_finds_the_changing_window(tmp_path):
    clip = _clip(tmp_path / "screen.mp4")
    act = active_rect(clip, margin=0)
    x, y, w, h = act.rect
    # the window is at x 400..600, y 120..240 of 960x540; its top rows change in every frame
    assert x == pytest.approx(400 / 960, abs=0.02)
    assert y == pytest.approx(120 / 540, abs=0.03)
    assert x + w == pytest.approx(600 / 960, abs=0.02)
    assert y + h <= 240 / 540 + 0.03
    assert act.focus == (round(x + w / 2, 3), round(y + h / 2, 3))
    assert act.frames >= 6 and 0 < act.changed < 0.1


def test_a_still_clip_has_no_rect(tmp_path):
    def frames():
        for _ in range(12):
            yield np.full((180, 320, 3), 40, np.uint8)

    media.encode(frames(), 320, 180, 12, tmp_path / "still", mp4=True, gif=False, poster=False)
    act = active_rect(tmp_path / "still.mp4")
    assert act.rect is None and act.focus is None and act.changed == 0


def test_cli_prints_a_frame_rect_and_json(tmp_path):
    clip = _clip(tmp_path / "screen.mp4")
    env = {**os.environ}
    run = lambda *a: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "funkbox", "reel", "activity", str(clip), *a],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
    )
    r = run()
    assert r.returncode == 0, r.stderr
    assert '"motion": {"type": "frame", "to": [' in r.stdout
    r = run("--trim", "0", "1", "--json")
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert len(d["rect"]) == 4 and len(d["focus"]) == 2 and d["frames"] >= 2


def _moving_clip(path: Path, w=960, h=540, n=24) -> Path:
    """A 'window' on the left changes in the first half of the clip, one on the right in the second half."""
    rng = np.random.default_rng(2)

    def frames():
        for i in range(n):
            f = np.full((h, w, 3), 30, np.uint8)
            x = 80 if i < n // 2 else 680
            f[200:320, x : x + 200] = rng.integers(100, 255, (120, 200, 1), dtype=np.uint8)
            yield f

    media.encode(frames(), w, h, 12, path.with_suffix(""), mp4=True, gif=False, poster=False)
    return path


def test_active_windows_follow_the_action(tmp_path):
    clip = _moving_clip(tmp_path / "screen.mp4")
    wins = active_windows(clip, 2, fps=12)
    assert len(wins) == 2
    assert wins[0].start == 0 and wins[0].end == wins[1].start < wins[1].end
    left, right = wins[0].activity.focus, wins[1].activity.focus
    assert left[0] < 0.4 and right[0] > 0.6
    with pytest.raises(ValueError):
        active_windows(clip, 0)
    with pytest.raises(ValueError, match="too few"):
        active_windows(clip, 50, fps=4)


def test_active_windows_offsets_times_by_the_trim(tmp_path):
    clip = _moving_clip(tmp_path / "screen.mp4")
    wins = active_windows(clip, 2, trim=(0.5, 1.5), fps=4)
    assert wins[0].start == 0.5 and wins[-1].end <= 1.5


def test_cli_windows_text_and_json(tmp_path):
    clip = _moving_clip(tmp_path / "screen.mp4")
    run = lambda *a: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "funkbox", "reel", "activity", str(clip), *a],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    r = run("--windows", "2", "--fps", "12")
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("focus [") == 2 and "push in from one window" in r.stdout
    r = run("--windows", "2", "--fps", "12", "--json")
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert [len(w["rect"]) for w in d["windows"]] == [4, 4]
    assert d["windows"][0]["focus"][0] < d["windows"][1]["focus"][0]
    r = run("--windows", "99")
    assert r.returncode != 0 and "too few" in (r.stderr + r.stdout)


def test_idle_spans_from_samples():
    frames = np.zeros((10, 4, 6), np.uint8)
    frames[1, 0, 0] = 200  # moves 0->1 and 1->2, then still from sample 2 to 6
    frames[7:, 1, 1] = 200  # moves 6->7, then still to the end (sample 9)
    assert idle_spans(frames, fps=2, min_idle=1.0) == [(1.0, 3.0), (3.5, 4.5)]
    assert idle_spans(frames, fps=2, min_idle=1.5) == [(1.0, 3.0)]
    assert idle_spans(frames, fps=2, t0=10, min_idle=1.5) == [(11.0, 13.0)]
    assert idle_spans(frames[:1], fps=2) == []
    small = frames.copy()
    small[1, 0, 0] = 5  # below the threshold: the whole clip is still
    small[7:, 1, 1] = 5
    assert idle_spans(small, fps=2, min_idle=1.0) == [(0.0, 4.5)]


def _waiting_clip(path: Path, w=640, h=360, fps=12) -> Path:
    """Typing for 1 s, a 2 s wait (a page loading), typing for 1 s again."""
    rng = np.random.default_rng(3)
    still = np.full((h, w, 3), 30, np.uint8)

    def frames():
        for i in range(4 * fps):
            if fps <= i < 3 * fps:
                yield still
            else:
                f = still.copy()
                f[100:200, 100:300] = rng.integers(100, 255, (100, 200, 1), dtype=np.uint8)
                yield f

    media.encode(frames(), w, h, fps, path.with_suffix(""), mp4=True, gif=False, poster=False)
    return path


def test_idle_stretches_find_the_wait(tmp_path):
    clip = _waiting_clip(tmp_path / "screen.mp4")
    spans = idle_stretches(clip, fps=4)
    assert len(spans) == 1
    start, end = spans[0]
    assert start == pytest.approx(1.0, abs=0.3) and end == pytest.approx(3.0, abs=0.3)
    assert idle_stretches(clip, fps=4, min_idle=3) == []
    assert idle_stretches(clip, trim=(2.0, 4.0), fps=4, min_idle=0.5)[0][0] == pytest.approx(2.0, abs=0.3)
    with pytest.raises(ValueError):
        idle_stretches(clip, min_idle=0)


def test_cli_idle_text_and_json(tmp_path):
    clip = _waiting_clip(tmp_path / "screen.mp4")
    run = lambda *a: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "funkbox", "reel", "activity", str(clip), *a],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    r = run("--idle")
    assert r.returncode == 0, r.stderr
    assert "still for" in r.stdout and "1 still stretch(es)" in r.stdout
    r = run("--idle", "--json")
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert len(d["idle"]) == 1 and d["idle_seconds"] == pytest.approx(2.0, abs=0.5)
    r = run("--idle", "--min-idle", "5")
    assert r.returncode == 0 and "no still stretch" in r.stdout
    r = run("--idle", "--min-idle", "0")
    assert r.returncode != 0


def test_idle_shots_cover_the_clip_in_order():
    shots = idle_shots("rec.mp4", [(1.0, 5.0), (7.0, 9.0)], 0.0, 10.0, idle_speed=4)
    assert [s["source"]["trim"] for s in shots] == [[0.0, 1.0], [1.0, 5.0], [5.0, 7.0], [7.0, 9.0], [9.0, 10.0]]
    assert [s["source"].get("speed") for s in shots] == [None, 4.0, None, 4.0, None]
    # whole frames at 30 fps, rounded down with half a frame to spare: never past the trim
    assert [s["duration"] for s in shots] == [0.967, 0.967, 1.967, 0.467, 0.967]
    assert all(
        s["duration"] * s["source"].get("speed", 1.0) < s["source"]["trim"][1] - s["source"]["trim"][0] for s in shots
    )
    assert [s["id"] for s in shots] == ["act1", "wait2", "act3", "wait4", "act5"]
    assert all(s["source"]["video"] == "rec.mp4" for s in shots)


def test_idle_shots_clip_to_the_range_and_drop_slivers():
    # a stretch that starts before the range and one that ends after it are cut to the range
    shots = idle_shots("rec.mp4", [(0.0, 2.0), (8.0, 12.0)], 1.0, 10.0, idle_speed=2)
    assert [s["source"]["trim"] for s in shots] == [[1.0, 2.0], [2.0, 8.0], [8.0, 10.0]]
    # a 0.5 s wait at 4x would last 0.125 s on screen: below a shot's minimum, so it is left out
    shots = idle_shots("rec.mp4", [(2.0, 2.5)], 0.0, 4.0, idle_speed=4)
    assert [s["source"]["trim"] for s in shots] == [[0.0, 2.0], [2.5, 4.0]]
    assert idle_shots("rec.mp4", [], 0.0, 3.0) == [
        {"id": "act1", "source": {"video": "rec.mp4", "trim": [0.0, 3.0]}, "duration": 2.967}
    ]
    with pytest.raises(ValueError):
        idle_shots("rec.mp4", [], 0.0, 3.0, idle_speed=0)
    with pytest.raises(ValueError):
        idle_shots("rec.mp4", [], 3.0, 3.0)


def test_cli_idle_shots(tmp_path):
    clip = _waiting_clip(tmp_path / "screen.mp4")
    run = lambda *a: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "funkbox", "reel", "activity", str(clip), *a],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    r = run("--idle", "--shots", "--idle-speed", "4")
    assert r.returncode == 0, r.stderr
    shots = json.loads(r.stdout)
    assert [s["source"].get("speed") for s in shots] == [None, 4.0, None]
    assert shots[0]["source"]["trim"][0] == 0.0
    assert shots[-1]["source"]["trim"][1] == pytest.approx(4.0, abs=0.2)
    assert shots[1]["duration"] == pytest.approx(0.5, abs=0.1)
    r = run("--shots")
    assert r.returncode != 0 and "--idle" in r.stderr
