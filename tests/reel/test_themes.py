"""Video themes: every theme draws every approved line, and says no to what it cannot draw."""

import json

import pytest
from PIL import Image

import synth
from funkbox.reel import autoreel, pictures, render, themes
from funkbox.reel.schema import ReelError, parse_reel
from funkbox.reel.themes.base import split_price
from funkbox.reel.validate import validate

LINES = {
    "hook": "Sourdough loaf ₪28",
    "heb": "לחם מחמצת טרי כל בוקר",
    "plain": "Come and taste it",
    "bf": "Before",
    "af": "After",
    "head": "See you Friday",
    "sub": "Orders open until noon",
    "url": "bakery.example",
}


def make(work, kind: str, **changes) -> dict:
    Image.new("RGB", (600, 450), (90, 120, 150)).save(work / "a.png")
    Image.new("RGB", (450, 600), (255, 255, 255)).save(work / "b.png")
    (work / "copy.json").write_text(json.dumps({"lines": {k: {"text": v} for k, v in LINES.items()}}), encoding="utf-8")
    first = {"id": "s1", "source": {"image": "a.png"}, "caption": {"copy_id": "hook"}, "duration": 1}
    if kind == "proof":
        first.update(theme_before={"image": "b.png", "tag": "bf"}, theme_tag="af")
    reel = {
        "version": 3,
        "theme": kind,
        "copy": "copy.json",
        "shots": [
            first,
            {"id": "s2", "source": {"image": "b.png"}, "caption": {"copy_id": "heb"}, "duration": 1},
            {"id": "s3", "source": {"color": "#000000"}, "caption": {"copy_id": "plain"}, "duration": 1},
        ],
        "end_card": {"duration": 1, "copy": {"headline": "head", "sub": "sub", "url": "url"}},
    }
    reel.update(changes)
    return reel


@pytest.mark.parametrize("theme", sorted(themes.THEMES))
def test_every_theme_draws_every_line_exactly(work, gl, theme):
    (work / "t.reel.json").write_text(json.dumps(make(work, theme)), encoding="utf-8")
    plan = render.prepare(str(work / "t.reel.json"))
    r = render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480)
    r.audit = {}
    for span in r.spans:
        assert r.frame(span.start_frame + span.frames // 2).shape == (480, 270, 3)
    drawn = r.audit_report()
    r.release()
    assert all(e["text_exact"] for e in drawn)
    want = {"hook", "heb", "plain", "head", "sub", "url"} | ({"bf", "af"} if theme == "proof" else set())
    assert {e["copy_id"] for e in drawn} == want
    assert len(plan.reel.shots) == 3 and plan.reel.shots[1].transition_in == themes.THEMES[theme].transitions[0]


def test_theme_songs_are_bundled():
    for name, theme in themes.THEMES.items():
        for turn in range(len(theme.songs)):
            assert themes.song(name, turn).is_file(), (name, turn)


@pytest.mark.parametrize(
    "text, price",
    [
        ("Sourdough loaf ₪28", "₪28"),
        ("Box of six $18 each", "$18 each"),
        ("Cakes from ₪90", None),  # "from" belongs with its price
        ("Haircut - ₪90", None),  # a dash left undrawn would not be the approved line
        ("Open until 9", None),
    ],
)
def test_split_price(text, price):
    cut = split_price(text)
    assert (None if cut is None else text[cut:]) == price


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"theme": "nope"}, "no such theme"),
        ({"settings": {"width": 1920, "height": 480}}, "9:16 to 16:9"),
        ({"hook": True}, "hook"),
        ({"end_card": {"copy": {"sub": "sub"}}}, "headline"),
    ],
)
def test_what_a_theme_refuses(work, changes, message):
    with pytest.raises(ReelError, match=message):
        parse_reel(make(work, "warm", **changes), str(work))


def test_before_is_for_the_proof_theme_only(work):
    reel = make(work, "proof")
    reel["theme"] = "soft"
    with pytest.raises(ReelError, match="proof"):
        parse_reel(reel, str(work))


def test_a_line_too_long_for_the_page_is_an_error(work):
    reel = make(work, "drive")
    (work / "copy.json").write_text(
        json.dumps({"lines": {k: {"text": ("word " * 120 if k == "hook" else v)} for k, v in LINES.items()}}),
        encoding="utf-8",
    )
    report = validate(reel, str(work))
    assert not report.ok and any("shots[0]" in e for e in report.errors), report.text()


def test_auto_reel_with_a_theme(penv):
    synth.make_project()
    res = autoreel.auto_reel("demo", theme="warm", music=None)
    assert res.report.ok, res.report.text()
    reel = res.report.reel
    assert reel.theme == "warm" and res.reel["theme_tone"] in (0, 1, 2)
    assert not any(s.product for s in reel.shots if themes.themed(reel, s))
    assert reel.end_card.product is None


SHAPES = [(1080, 1920), (1080, 1350), (1080, 1080), (1920, 1080)]


@pytest.mark.parametrize("theme", sorted(themes.THEMES))
def test_every_theme_makes_pictures_at_every_shape(work, gl, theme):
    (work / "t.reel.json").write_text(json.dumps(make(work, theme)), encoding="utf-8")
    plan = render.prepare(str(work / "t.reel.json"))
    made = pictures.export(plan, work / "out", "story,portrait,square,landscape")
    assert len(made) == 4 * (len(plan.reel.shots) + 1)
    for w, h in SHAPES:
        assert Image.open(work / "out" / f"s1-{w}x{h}.png").size == (w, h)


def test_a_themed_reel_of_another_shape_is_valid(work):
    reel = make(work, "soft", settings={"width": 1080, "height": 1080})
    report = validate(reel, str(work))
    assert report.ok, report.text()


@pytest.mark.parametrize(
    "sizes, message", [("banner", "WIDTHxHEIGHT"), ("4000x1000", "9:16 to 16:9"), ("10x10", "sides")]
)
def test_picture_sizes_that_are_refused(sizes, message):
    with pytest.raises(ValueError, match=message):
        pictures.parse_sizes(sizes)


def test_pictures_need_a_theme(work, gl):
    reel = make(work, "soft")
    del reel["theme"]
    (work / "t.reel.json").write_text(json.dumps(reel), encoding="utf-8")
    with pytest.raises(ValueError, match="themed"):
        pictures.export(render.prepare(str(work / "t.reel.json")), work / "out")


def rows_reel(work, kind: str, **shot) -> str:
    """A one-shot reel of ``kind`` with further rows or photos; its path."""
    reel = make(work, kind)
    reel["shots"] = [reel["shots"][0] | shot]
    (work / "t.reel.json").write_text(json.dumps(reel), encoding="utf-8")
    return str(work / "t.reel.json")


@pytest.mark.parametrize(
    "kind, shot, extra",
    [
        ("menu", {"theme_items": ["hook", "heb", "plain"]}, {"item0", "item1", "item2"}),
        ("event", {"theme_items": ["af", "heb"]}, {"item0", "item1"}),
        ("cover", {"theme_tag": "bf"}, {"tag"}),
        ("collage", {"theme_images": ["b.png", "a.png", "b.png"]}, set()),
    ],
)
def test_further_rows_and_photos_are_drawn_exactly(work, gl, kind, shot, extra):
    plan = render.prepare(rows_reel(work, kind, **shot))
    r = render.Renderer(plan.reel, plan.deck, plan.spans, width=270, height=480)
    r.audit = {}
    r.frame(r.spans[0].start_frame + r.spans[0].frames // 2)
    drawn = r.audit_report()
    r.release()
    assert all(e["text_exact"] for e in drawn)
    assert {e["slot"] for e in drawn} == {"caption"} | extra
    for size in pictures.SIZES:
        assert pictures.export(plan, work / "out", size)


@pytest.mark.parametrize(
    "kind, shot, message",
    [
        ("warm", {"theme_items": ["plain"]}, '"menu" or "event"'),
        ("event", {"theme_items": ["plain"] * 4}, "at most 3 rows"),
        ("menu", {"theme_items": "plain"}, "list of names"),
        ("menu", {"theme_images": ["b.png"]}, '"collage"'),
        ("collage", {"theme_images": ["b.png"] * 4}, "at most 3 more"),
        ("warm", {"theme_tag": "bf"}, '"proof" or "cover"'),
    ],
)
def test_further_keys_belong_to_their_theme(work, kind, shot, message):
    with pytest.raises(ReelError, match=message):
        render.prepare(rows_reel(work, kind, **shot))


def test_a_row_that_is_not_in_the_copy_is_an_error(work):
    with pytest.raises(ReelError, match="nothing_here"):
        render.prepare(rows_reel(work, "menu", theme_items=["nothing_here"]))
