"""The "draw" transition: ink lines on paper first, then the colours, ending on the frame itself."""

import numpy as np
from conftest import make_plain_reel

from funkbox.reel import render
from funkbox.reel.drawon import INK, LINES_UNTIL, PAPER, draw_on
from funkbox.reel.render import TRANSITION_SECONDS
from funkbox.reel.schema import TRANSITIONS
from funkbox.reel.timeline import AUTO_TRANSITIONS


def picture(h=480, w=270):
    f = np.full((h, w, 3), (40, 90, 200), np.uint8)
    f[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4] = (240, 200, 40)
    return f


def count(frame, colour):
    return int((frame == colour).all(axis=2).sum())


def test_draw_is_a_transition_but_auto_never_picks_it():
    assert "draw" in TRANSITIONS and TRANSITION_SECONDS["draw"] > 0
    assert "draw" not in AUTO_TRANSITIONS


def test_it_starts_on_paper_draws_lines_then_colours_and_ends_on_the_frame():
    f = picture()
    start = draw_on(f, 0.05)
    assert count(start, PAPER) > 0.99 * f.shape[0] * f.shape[1]
    lines = draw_on(f, LINES_UNTIL)
    assert set(map(tuple, lines.reshape(-1, 3))) == {tuple(PAPER), tuple(INK)}  # no colour yet
    assert count(start, INK) < count(draw_on(f, 0.3), INK) < count(lines, INK)
    washing = draw_on(f, 0.8)
    coloured = (washing == f).all(axis=2)
    assert 0 < coloured.sum() < coloured.size
    assert coloured[0, 0] and not coloured[-1, -1]  # swept from the top left
    assert np.array_equal(draw_on(f, 1.0), f)


def test_it_is_the_same_every_time():
    f = picture()
    assert np.array_equal(draw_on(f, 0.45), draw_on(f.copy(), 0.45))


def test_a_reel_shot_enters_by_drawing_itself(demo, gl):
    d = make_plain_reel(demo)
    d["shots"][1]["transition_in"] = "draw"
    plan = render.prepare(d, demo)
    r = render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480, depth_mode="off")
    try:
        span = plan.spans[1]
        first = r.frame(span.start_frame)
        assert count(first, PAPER) > 0.9 * 270 * 480  # the outgoing shot is gone: paper, not a blend
        done = span.start_frame + round(TRANSITION_SECONDS["draw"] * r.fps)
        assert np.array_equal(r.frame(done), r.shot_frame(span, done - span.start_frame))
    finally:
        r.release()
