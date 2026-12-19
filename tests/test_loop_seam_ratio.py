"""The seam as a plain number: the step at the loop point as a multiple of an ordinary frame step."""

from pathlib import Path

import numpy as np

from funkbox.gl.loopcheck import LoopReport, loop_check_entry, seam_ratio, seam_words
from funkbox.loops.extend import Extended
from funkbox.loops.fits import seam_rule


def _wave(n: int, cycles: float, w: int = 64, h: int = 16) -> np.ndarray:
    x = np.linspace(0, 2 * np.pi, w, endpoint=False)
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        out[i] = (127.5 + 127.5 * np.sin(x + 2 * np.pi * cycles * i / n)).astype(np.uint8)[None, :, None]
    return out


def test_ratio_is_the_seam_step_over_the_typical_step():
    assert seam_ratio(22.6397, 23.4965) == 0.96
    assert seam_ratio(60.0, 20.0) == 3.0


def test_no_ratio_when_nothing_moves():
    assert seam_ratio(0.0, 0.0) is None
    assert seam_words(0.0, 0.01) == "nothing moves, so the loop point cannot jump"


def test_words_name_the_multiple():
    assert seam_words(13.23, 13.33) == "the step at the loop point is 0.99x an ordinary frame-to-frame step"


def test_sidecar_entry_carries_the_ratio():
    rep = LoopReport(True, 0, 0.0, 22.6397, 23.4965, "seamless")
    entry = loop_check_entry(rep)
    assert entry["seam_ratio"] == 0.96 and entry["status"] == "ok"


def test_fits_seam_line_shows_the_ratio_for_a_clean_and_a_jumping_clip():
    clean = seam_rule(_wave(20, 1.0))
    assert clean.status == "ok" and clean.detail.endswith("x)")
    jump = seam_rule(_wave(20, 0.6))
    assert jump.status == "FAIL" and "x)" in jump.detail
    ratio = float(jump.detail.rsplit("(", 1)[1].rstrip("x)"))
    assert ratio > 2.5


def test_extend_counts_how_often_the_loop_point_is_seen():
    def ext(repeats: float) -> Extended:
        return Extended(Path("x.mp4"), 3600.0, repeats, "ok seam", None)

    assert ext(900.0).wraps == 899  # 900 plays of a 4 s loop: 899 joins between them
    assert ext(15.5).wraps == 15  # the last play is cut short, but its start is still a join
    assert ext(1.0).wraps == 0
