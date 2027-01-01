"""Video themes: every theme draws every approved line, and says no to what it cannot draw."""

import json
import shutil

import pytest
from PIL import Image

import synth
from funkbox.reel import autoreel, pictures, render, themes
from funkbox.reel.schema import ReelError, parse_reel
from funkbox.reel.themes import base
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


def test_a_sheet_shows_the_first_page_in_every_theme(work, gl, monkeypatch):
    from funkbox.stills import sheet as sheets

    seen = []
    real = sheets.contact_sheet
    monkeypatch.setattr(
        sheets, "contact_sheet", lambda ims, labels, **k: seen.append((ims, labels)) or real(ims, labels, **k)
    )
    reel = make(work, "soft")
    del reel["theme"]  # choosing comes before having one
    del reel["end_card"]
    (work / "t.reel.json").write_text(json.dumps(reel), encoding="utf-8")
    path, left_off = pictures.theme_sheet(render.prepare(str(work / "t.reel.json")), work / "out" / "themes.png")
    ((pages, labels),) = seen
    assert labels == list(themes.THEMES) and not left_off
    assert len({p.tobytes() for p in pages}) == len(labels), "two themes drew the same page"
    assert Image.open(path).size == real(pages, labels, tile=480).size


@pytest.mark.parametrize(
    "kind, shot", [("menu", {"theme_items": ["hook", "heb", "plain", "bf"]}), ("cover", {"theme_tag": "bf"})]
)
def test_a_sheet_leaves_off_what_another_theme_has_no_place_for(work, gl, kind, shot):
    plan = render.prepare(rows_reel(work, kind, **shot))
    path, left_off = pictures.theme_sheet(plan, work / "out" / "themes.png", "event, warm,cover", "square")
    assert path.is_file() and not left_off
    assert plan.reel.theme == kind and (plan.reel.shots[0].items or plan.reel.shots[0].tag), "the reel was changed"


def test_a_theme_that_cannot_draw_the_page_is_named(work, gl, monkeypatch):
    def refuse(page):
        raise ValueError("too long")

    plan = render.prepare(rows_reel(work, "soft"))
    monkeypatch.setitem(themes.THEMES, "warm", themes.Theme("warm", refuse, refuse, songs=(), description=""))
    _, left_off = pictures.theme_sheet(plan, work / "out" / "themes.png", "warm,drive")
    assert left_off == ["warm: too long"]
    with pytest.raises(ValueError, match="no theme can draw"):
        pictures.theme_sheet(plan, work / "out" / "none.png", "warm")


def test_what_a_sheet_of_themes_refuses(work, gl):
    plan = render.prepare(rows_reel(work, "soft"))
    with pytest.raises(ValueError, match="got 'neon'"):
        pictures.theme_sheet(plan, work / "out" / "themes.png", "warm,neon")
    with pytest.raises(ValueError, match="one size"):
        pictures.theme_sheet(plan, work / "out" / "themes.png", "all", "square,story")
    for shot in plan.reel.shots:
        shot.caption = None
    with pytest.raises(ValueError, match="this reel has none"):
        pictures.theme_sheet(plan, work / "out" / "themes.png")


def test_the_tool_and_the_command_write_the_sheet(work, gl, monkeypatch):
    from funkbox import cli
    from funkbox.reel import tools

    monkeypatch.setattr(tools, "on_gl", lambda fn: fn())  # the test's own context is on this thread
    path = rows_reel(work, "soft")
    text, png = tools.reel_pictures(path, name="sheet_test", themes="warm,menu", sizes="square")
    assert text.startswith("themes sheet: ") and Image.open(text.split(": ", 1)[1]).width > 900
    assert cli.main(["reel", "pictures", path, "--themes", "warm,menu", "-o", str(work / "cli")]) == 0
    assert (work / "cli" / "themes.png").is_file()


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


def styled(work, kind: str, style, **extra) -> str:
    reel = make(work, kind, theme_style=style, **extra)
    (work / "t.reel.json").write_text(json.dumps(reel), encoding="utf-8")
    return str(work / "t.reel.json")


def pages(work, path) -> list[bytes]:
    plan = render.prepare(path)
    out = work / "styled"
    shutil.rmtree(out, ignore_errors=True)
    return [p.read_bytes() for p in sorted(pictures.export(plan, out, "square"))]


@pytest.mark.parametrize("kind", sorted(themes.THEMES))
@pytest.mark.parametrize(
    "style",
    [
        {"background": "#102040"},
        {"background": "#fdf6e3"},
        {"accent": "#c2410c", "font": "friendly"},
        {"background": "#000000", "ink": "#ffffff", "accent": "#ffd400", "font": "modern"},
    ],
)
def test_every_theme_takes_a_style(work, kind, style):
    if kind == "event" and style.get("ink") == "#ffffff":
        pytest.skip("an event's words stand on a white ticket")
    styled_pages = pages(work, styled(work, kind, style))
    assert styled_pages != pages(work, styled(work, kind, {}))


@pytest.mark.parametrize(
    "style, message",
    [
        ({"background": "navy"}, "#rrggbb"),
        ({"font": "Comic Sans"}, "choose one of"),
        ({"colour": "#000000"}, "unknown"),
        ("#000000", "give an object"),
        ({"background": "#ffffff", "ink": "#eeeeee"}, "hard to read"),
    ],
)
def test_a_style_that_cannot_be_used_says_why(work, style, message):
    with pytest.raises(ReelError, match=message):
        render.prepare(styled(work, "menu", style))


def test_a_style_needs_a_theme(work):
    reel = make(work, "warm", theme_style={"font": "sans"})
    del reel["theme"]
    (work / "t.reel.json").write_text(json.dumps(reel), encoding="utf-8")
    with pytest.raises(ReelError, match='needs a "theme"'):
        render.prepare(str(work / "t.reel.json"))


def test_an_app_can_put_its_own_theme_in_place(work, monkeypatch, tmp_path):
    (tmp_path / "my_app_themes.py").write_text(
        "import dataclasses\n"
        "from funkbox.reel import themes\n"
        "themes.register(dataclasses.replace(themes.THEMES['warm'], name='house', description='ours'))\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("FUNK_THEMES_MODULE", "my_app_themes")
    monkeypatch.setattr(themes, "THEMES", dict(themes.THEMES))
    themes.load_app_themes()
    assert render.prepare(str(styled(work, "warm", {}))) and "house" in themes.THEMES


@pytest.mark.parametrize("surface", [(255, 255, 255), (0, 0, 0), (124, 120, 118), (174, 78, 47)])
def test_a_colour_is_only_moved_as_far_as_it_must_be(surface):
    for colour in ((154, 52, 18), (255, 212, 0), surface):
        made = base.readable(colour, surface, base.VISIBLE)
        assert base.contrast(made, surface) >= base.VISIBLE
        if base.contrast(colour, surface) >= base.VISIBLE:
            assert made == colour


def test_a_tall_page_trims_a_wide_photo_towards_its_detail():
    from PIL import Image, ImageDraw

    photo = Image.new("RGB", (1600, 900), (90, 90, 90))
    draw = ImageDraw.Draw(photo)
    for x in range(900, 1500, 40):
        draw.rectangle((x, 100, x + 18, 800), fill=(240, 240, 240))
    box = (0, 0, 900, 1100)
    tall = base.Page(None, size=(1080, 1920))
    made = base.closer(tall, photo, box)
    assert made.height == 900 and made.width == round(900 * (1600 / 900) * base.KEPT)
    assert made.convert("L").getextrema()[1] == 240
    assert sum(v > 200 for v in made.convert("L").crop((0, 450, made.width, 451)).getdata()) >= 15 * 18
    assert base.closer(base.Page(None, size=(1080, 1080)), photo, box) is photo
    assert base.closer(tall, photo.crop((0, 0, 700, 900)), box).size == (700, 900)
