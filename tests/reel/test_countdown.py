"""A shot's ``countdown``: generated numbers, one per beat, each listed in the text audit."""

import json
from pathlib import Path

import pytest

from funkbox.reel import render, timeline
from funkbox.reel import schema as S
from funkbox.reel.validate import validate


def reel_dict(countdown, duration="beats:5"):
    return {
        "version": 3,
        "settings": {"width": 1080, "height": 1920, "fps": 30},
        "brand": {"primary": "#c8102e", "secondary": "#1a1a1a", "text": "#ffffff"},
        "copy": "copy.json",
        "audio": {"voiceover": False, "bpm": 120},
        "shots": [{"id": "s1", "source": {"color": "#202020"}, "duration": duration, "countdown": countdown}],
    }


@pytest.fixture
def deck(work, monkeypatch):
    monkeypatch.setenv("FUNK_INPUTS", str(work))
    (work / "copy.json").write_text(
        json.dumps({"brand_name": "T", "lines": {"hook": {"text": "HI."}}}), encoding="utf-8"
    )
    return work


def test_countdown_defaults_and_values():
    cd = S.parse_reel(reel_dict({"from": 3, "to": 1})).shots[0].countdown
    assert cd.values == [3, 2, 1]
    assert (cd.every, cd.at, cd.style) == (None, (0.5, 0.5), "countdown")
    assert S.parse_reel(reel_dict({"from": 8, "to": 10})).shots[0].countdown.values == [8, 9, 10]


def test_step_is_one_beat_with_a_grid_and_one_second_without():
    assert timeline.countdown_step(S.Countdown(), 0.5) == 0.5
    assert timeline.countdown_step(S.Countdown(), None) == 1.0
    assert timeline.countdown_step(S.Countdown(every="beats:2"), 0.5) == 1.0
    bars = S.parse_reel(reel_dict({"from": 3, "to": 1, "every": "bars:0.5"})).shots[0].countdown
    assert bars.every == "beats:2" and timeline.countdown_step(bars, 0.5) == 1.0
    with pytest.raises(timeline.TimelineError, match="beat grid"):
        timeline.countdown_step(S.Countdown(every="beats:1"), None)


@pytest.mark.parametrize(
    "bad, path",
    [
        ({"to": 1}, "countdown.from"),
        ({"from": 3}, "countdown.to"),
        ({"from": 2.5, "to": 1}, "countdown.from"),
        ({"from": 500, "to": 1}, "countdown"),
        ({"from": 3, "to": 1, "every": "beats:0"}, "countdown.every"),
        ({"from": 3, "to": 1, "every": "bars:0"}, "countdown.every"),
        ({"from": 3, "to": 1, "copy_id": "hook"}, "countdown.copy_id"),
    ],
)
def test_a_bad_countdown_is_a_reel_error_at_its_path(bad, path):
    with pytest.raises(S.ReelError, match=path):
        S.parse_reel(reel_dict(bad))


def test_numbers_that_do_not_fit_the_shot_are_an_error(deck):
    rep = validate(reel_dict({"from": 10, "to": 1}, duration="beats:5"), base_dir=deck, deep=False)
    assert any("do not fit the shot" in e for e in rep.errors), rep.errors
    rep = validate(reel_dict({"from": 5, "to": 1}), base_dir=deck, deep=False)
    assert not any("countdown" in e for e in rep.errors), rep.errors


def test_a_missing_brand_font_is_a_listed_error_not_a_crash(deck):
    d = reel_dict({"from": 10, "to": 1}, duration="beats:5")
    d["brand"]["font_caption"] = "fonts/no-such-font.ttf"
    rep = validate(d, base_dir=deck)
    assert any("brand.font_caption" in e for e in rep.errors), rep.errors
    assert any("do not fit the shot" in e for e in rep.errors), "the timing is still checked without the font"


def test_every_number_is_drawn_on_its_beat_and_audited(deck, gl):
    out = render.render_reel(
        reel_dict({"from": 5, "to": 1}), "count", base_dir=deck, out_dir=deck, draft=True, audit=True, with_audio=False
    )
    audit = json.loads(Path(out.paths["text_audit"]).read_text(encoding="utf-8"))
    assert audit["ok"] is True, audit["missing"] + audit["inexact"]
    nums = [e for e in audit["entries"] if e["slot"] == "countdown"]
    assert [e["text"] for e in nums] == ["5", "4", "3", "2", "1"]
    assert all(e["text_exact"] and e["copy_id"] is None for e in nums)
    fps = audit["fps"]  # 120 BPM: a number every half second
    assert [e["first_frame"] for e in nums] == [round(i * fps / 2) for i in range(5)]


def test_over_counts_to_a_large_number_in_a_few_eased_steps():
    cd = S.parse_reel(reel_dict({"from": 0, "to": 1839, "over": "beats:2"})).shots[0].countdown
    values = cd.values
    assert values[0] == 0 and values[-1] == 1839 and len(values) == 13
    gaps = [b - a for a, b in zip(values, values[1:])]
    assert gaps == sorted(gaps, reverse=True) and min(gaps) > 0, "big jumps first, always upwards"
    assert timeline.countdown_step(cd, 0.5) == pytest.approx(1.0 / 12)
    down = S.parse_reel(reel_dict({"from": 500, "to": 1, "over": 1})).shots[0].countdown.values
    assert down[0] == 500 and down[-1] == 1 and down == sorted(down, reverse=True)
    assert S.parse_reel(reel_dict({"from": 0, "to": 3, "over": "bars:0.5"})).shots[0].countdown.values == [0, 1, 2, 3]


@pytest.mark.parametrize(
    "bad",
    [
        {"from": 0, "to": 50, "over": 0.2},
        {"from": 0, "to": 50, "over": "beats:0"},
        {"from": 0, "to": 50, "over": 1, "every": "beats:1"},
    ],
)
def test_a_bad_over_is_a_reel_error_at_its_path(bad):
    with pytest.raises(S.ReelError) as e:
        S.parse_reel(reel_dict(bad))
    assert "countdown.over" in str(e.value)


def test_over_too_short_in_beats_or_too_long_for_the_shot_is_an_error(deck):
    rep = validate(reel_dict({"from": 0, "to": 50, "over": "beats:1"}), base_dir=deck, deep=False)
    assert any("at least 0.6s" in e for e in rep.errors), rep.errors
    rep = validate(reel_dict({"from": 0, "to": 50, "over": "beats:8"}), base_dir=deck, deep=False)
    assert any("do not fit the shot" in e for e in rep.errors), rep.errors


def test_over_draws_every_step_and_ends_on_the_exact_number(deck, gl):
    out = render.render_reel(
        reel_dict({"from": 0, "to": 1839, "over": "beats:2"}),
        "countup",
        base_dir=deck,
        out_dir=deck,
        draft=True,
        audit=True,
        with_audio=False,
    )
    audit = json.loads(Path(out.paths["text_audit"]).read_text(encoding="utf-8"))
    assert audit["ok"] is True, audit["missing"] + audit["inexact"]
    nums = [e for e in audit["entries"] if e["slot"] == "countdown"]
    assert len(nums) == 13 and nums[-1]["text"] == "1839"
    assert nums[-1]["first_frame"] == round(audit["fps"] * 1.0), "the exact number arrives after two beats"
