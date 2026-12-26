"""A callout's leader line that follows a moving part: a timed line_to path, repeated with line_every."""

import numpy as np
import pytest

from funkbox.reel import callouts
from funkbox.reel import schema as S
from funkbox.reel.validate import validate
from test_ss5_callouts import callout_reel, parse_dict, renderer

PATH = [[0, 0.5, 0.5], [0.5, 0.5, 0.9]]


def parse(**kw):
    return S.parse_reel(parse_dict([{"copy_id": "hook", "at": [0.5, 0.3], **kw}])).shots[0].callouts[0]


def test_a_path_is_read_and_a_fixed_point_still_is():
    co = parse(line_to=PATH, line_every="beats:2")
    assert co.line_path == ((0.0, 0.5, 0.5), (0.5, 0.5, 0.9)) and co.line_every == "beats:2"
    assert co.line_to == (0.5, 0.5)
    fixed = parse(line_to=[0.7, 0.8])
    assert fixed.line_to == (0.7, 0.8) and fixed.line_path == () and fixed.line_every is None
    assert parse(line_to=PATH, line_every="bars:1").line_every == "beats:4"


@pytest.mark.parametrize(
    "bad, path",
    [
        ({"line_to": [[0, 0.5, 0.5]]}, "line_to"),
        ({"line_to": [[0, 0.5, 0.5], [1, 0.5]]}, "line_to[1]"),
        ({"line_to": [[0, 0.5, 0.5], [1, 0.5, 1.5]]}, "line_to[1]"),
        ({"line_to": [[1, 0.5, 0.5], [1, 0.5, 0.6]]}, "line_to[1]"),
        ({"line_to": PATH, "line_every": 0}, "line_every"),
        ({"line_to": PATH, "line_every": "beats:0"}, "line_every"),
        ({"line_to": [0.5, 0.5], "line_every": 1}, "line_every"),
        ({"line_every": 1}, "line_every"),
    ],
)
def test_a_bad_path_is_a_reel_error_at_its_place(bad, path):
    with pytest.raises(S.ReelError) as e:
        parse(**bad)
    assert f"callouts[0].{path}" in str(e.value)


def test_the_line_moves_between_points_and_holds_the_ends():
    co = parse(line_to=[[0.5, 0.2, 0.4], [1.5, 0.4, 0.8]])
    for t, want in [(0.0, (0.2, 0.4)), (0.5, (0.2, 0.4)), (1.0, (0.3, 0.6)), (1.5, (0.4, 0.8)), (9.0, (0.4, 0.8))]:
        assert callouts.line_end(co, t) == pytest.approx(want)


def test_a_repeating_line_returns_to_its_first_point_without_a_jump():
    co = parse(line_to=PATH, line_every=1.0)
    ys = [callouts.line_end(co, i / 20, 1.0)[1] for i in range(60)]
    assert ys[0] == pytest.approx(0.5) and ys[10] == pytest.approx(0.9) and ys[15] == pytest.approx(0.7)
    assert ys[:20] == pytest.approx(ys[20:40]) and np.abs(np.diff(ys)).max() < 0.05


def test_a_path_as_long_as_its_repeat_starts_on_its_first_point():
    co = parse(line_to=[[0, 0.1, 0.5], [1, 0.9, 0.5]], line_every=1)
    assert callouts.line_end(co, 0.0, 1.0) == pytest.approx((0.1, 0.5))
    assert callouts.line_end(co, 1.0, 1.0) == pytest.approx((0.1, 0.5))


def follow_reel(demo, every, bpm=None):
    d, _ = callout_reel(demo, start=0.0, end=2.5, at=(0.5, 0.3))
    d["shots"][0]["callouts"][0].update(line_to=[[0, 0.2, 0.7], [0.5, 0.8, 0.7]], line_every=every)
    d.setdefault("audio", {}).pop("music", None)
    if bpm:
        d["audio"]["bpm"] = bpm
    return d


def test_beats_need_a_beat_grid_and_the_path_must_fit_its_repeat(demo):
    assert any("needs a beat grid" in e for e in validate(follow_reel(demo, "beats:2"), base_dir=demo).errors)
    assert not validate(follow_reel(demo, "beats:2", bpm=120), base_dir=demo).errors
    assert any("past its repeat" in e for e in validate(follow_reel(demo, "beats:0.5", bpm=120), base_dir=demo).errors)
    assert any("past its repeat" in e for e in validate(follow_reel(demo, 0.3), base_dir=demo).errors)


def test_the_rendered_line_follows_the_path_and_repeats(demo, gl):
    r, sid = renderer(demo, follow_reel(demo, "beats:2", bpm=120))  # one second per repeat

    def lit(t, x, y=336):
        return r.still(sid, t)[y - 2 : y + 3, x - 2 : x + 3].mean() > 150

    left, right = 54, 216  # 0.2 and 0.8 of 270 px
    assert lit(0.0, left) and not lit(0.0, right)
    assert lit(0.5, right) and not lit(0.5, left)
    assert lit(1.0, left) and lit(1.5, right)
