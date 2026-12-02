"""`funkbox reel export-timeline`: a reel's resolved cut as FCPXML 1.10 plus an .srt of its approved captions."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from conftest import make_plain_reel

from funkbox.reel.fcpxml import export_timeline, write_timeline
from funkbox.reel.validate import validate

ROOT = Path(__file__).resolve().parents[2]


def _sec(t: str) -> Fraction:
    return Fraction(0) if t == "0s" else Fraction(t[:-1])


def _spine(xml: str) -> list[ET.Element]:
    root = ET.fromstring(xml.split("\n", 2)[2])  # past the XML declaration and DOCTYPE
    return list(root.find("library/event/project/sequence/spine"))


def test_spine_follows_the_resolved_timeline(demo):
    reel = make_plain_reel(demo)
    spans = validate(reel, demo).spans
    ex = export_timeline(reel, demo)
    items = _spine(ex.fcpxml)
    # one spine item per span (no shot here loops), back to back, at the render's own frame times
    assert [i.get("name") for i in items] == [s.id if s.kind == "shot" else "end card" for s in spans]
    for item, sp in zip(items, spans):
        assert _sec(item.get("offset")) == Fraction(sp.start_frame, 30)
        assert _sec(item.get("duration")) == Fraction(sp.frames, 30)
    assert ex.duration_s == spans[-1].end


def test_stills_clips_and_drawn_sources_map_to_video_asset_clip_and_gap(demo):
    items = {i.get("name"): i for i in _spine(export_timeline(make_plain_reel(demo), demo).fcpxml)}
    assert items["s1"].tag == "video"  # a still
    clip = items["s6"]  # inputs/clips/swirl.mp4 trimmed to [0.5, 2.0]
    assert clip.tag == "asset-clip" and _sec(clip.get("start")) == Fraction(15, 30)
    assert items["s4"].tag == "gap" and items["s8"].tag == "gap"  # a colour and a shader source are drawn at render


def test_assets_point_at_the_real_files(demo):
    ex = export_timeline(make_plain_reel(demo), demo)
    root = ET.fromstring(ex.fcpxml.split("\n", 2)[2])
    srcs = [m.get("src") for m in root.iter("media-rep")]
    assert any(s.endswith("inputs/clips/swirl.mp4") for s in srcs)
    assert all(s.startswith("file:///") for s in srcs)
    assert root.get("version") == "1.10"


def test_a_looping_clip_repeats_to_fill_its_shot(demo):
    reel = make_plain_reel(demo)
    reel["shots"] = [{"id": "v", "source": {"video": "inputs/clips/swirl.mp4", "loop": True}, "duration": 7.0}]
    items = [i for i in _spine(export_timeline(reel, demo).fcpxml) if i.get("name") == "v"]
    assert len(items) == 3  # a 3 s clip, three times, the last one cut to 1 s
    assert sum(_sec(i.get("duration")) for i in items) == 7


def test_a_clip_that_runs_out_leaves_a_named_gap(demo):
    reel = make_plain_reel(demo)
    reel["shots"] = [{"id": "v", "source": {"video": "inputs/clips/swirl.mp4", "trim": [0.0, 1.0]}, "duration": 2.0}]
    ex = export_timeline(reel, demo)
    names = [i.get("name") for i in _spine(ex.fcpxml)]
    assert names[:2] == ["v", "v hold"]
    assert any("runs out" in n for n in ex.notes)


def test_captions_become_srt_cues_with_the_approved_text(demo):
    reel = make_plain_reel(demo)
    ex = export_timeline(reel, demo)
    deck = validate(reel, demo).deck
    captioned = [s for s in reel["shots"] if s.get("caption")]
    assert ex.srt.count(" --> ") == len(captioned)
    first = captioned[0]["caption"]["copy_id"]
    assert ex.srt.startswith("1\n00:00:00,000 --> 00:00:01,000\n" + deck.text(first))


def test_notes_name_what_is_not_carried_over(demo):
    ex = export_timeline(make_plain_reel(demo), demo)
    joined = "\n".join(ex.notes)
    assert "s1: parallax motion not carried over" in joined
    assert "s2: transition 'push' not carried over" in joined
    assert "end_card" in joined


def test_music_sits_under_the_whole_cut(demo):
    reel = make_plain_reel(demo)
    reel["audio"] = {"music": "inputs/music/click120.wav", "voiceover": False}
    ex = export_timeline(reel, demo)
    first = _spine(ex.fcpxml)[0]
    music = first.find("asset-clip")
    assert music is not None and music.get("lane") == "-1" and music.get("name") == "music"


def test_write_timeline_puts_the_srt_next_to_the_fcpxml(demo, work):
    xml, srt, ex = write_timeline(make_plain_reel(demo), work / "cut", demo)
    assert xml.name == "cut.fcpxml" and srt.name == "cut.srt"
    assert xml.read_text(encoding="utf-8") == ex.fcpxml and srt.read_text(encoding="utf-8") == ex.srt


def test_cli_export_timeline(demo, work):
    reel = work / "plain.reel.json"
    d = make_plain_reel(demo)
    for k in ("copy",):
        d[k] = str(demo / d[k])
    for sh in d["shots"]:
        src = sh["source"]
        for k in ("image", "video", "funk2"):
            if k in src:
                src[k] = str(demo / src[k])
        if sh.get("product"):
            sh["product"]["image"] = str(demo / sh["product"]["image"])
    if d["end_card"].get("product"):
        d["end_card"]["product"] = str(demo / d["end_card"]["product"])
    if d.get("brand", {}).get("logo"):
        d["brand"]["logo"] = str(demo / d["brand"]["logo"])
    reel.write_text(json.dumps(d), encoding="utf-8")
    out = work / "cli.fcpxml"
    r = subprocess.run(
        [sys.executable, "-m", "funkbox", "reel", "export-timeline", str(reel), "-o", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert out.is_file() and out.with_suffix(".srt").is_file()
    assert "not carried over:" in r.stdout


# --------------------------------------------------------------------------- framing travels as adjust-transform
from funkbox.reel import framing  # noqa: E402
from funkbox.reel.fcpxml import KEY_STEP, _pose  # noqa: E402


def _keys(item: ET.Element, param: str) -> list[tuple[Fraction, list[float]]]:
    p = item.find(f"adjust-transform/param[@name='{param}']")
    return [(_sec(k.get("time")), [float(v) for v in k.get("value").split()]) for k in p.iter("keyframe")]


def test_pose_maps_a_window_to_fcpxml_scale_and_position():
    # the whole 9:16 source in a 9:16 frame: the editor's own fit, nothing to transform
    assert _pose(framing.Window(0, 0, 1080, 1920), 1080, 1920, 1080, 1920) == (1.0, 0.0, 0.0)
    # the top-left quarter: twice the size, the image moves right and down (FCPXML y is up; the height is 100 units)
    z, x, y = _pose(framing.Window(0, 0, 540, 960), 1080, 1920, 1080, 1920)
    assert z == 2.0 and x == 540 / 1920 * 100 and y == -50.0
    # a 16:9 source fitted into 9:16, cover-cropped to its centre: scaled up by the aspect ratio squared, centred
    z, x, y = _pose(framing.Window(960 - 303.75, 0, 960 + 303.75, 1080), 1920, 1080, 1080, 1920)
    assert abs(z - (16 / 9) ** 2) < 1e-9 and x == 0 and y == 0


def test_a_frame_push_in_on_a_still_is_keyframed(demo):
    reel = make_plain_reel(demo)
    motion = {"type": "frame", "from": [0, 0, 1, 1], "to": [0.25, 0.25, 0.5, 0.5], "at": [0, 1], "ease": "linear"}
    reel["shots"] = [{"id": "p", "source": {"image": "inputs/shots/shot1.png"}, "duration": 2.0, "motion": motion}]
    ex = export_timeline(reel, demo)
    item = _spine(ex.fcpxml)[0]
    pos, scl = _keys(item, "position"), _keys(item, "scale")
    n = 60  # 2 s at 30 fps
    assert [t for t, _ in scl] == [Fraction(k, 30) for k in [*range(0, n, KEY_STEP), n - 1]]
    assert scl[0][1] == [1.0, 1.0] and scl[-1][1] == [2.0, 2.0]  # the whole picture, then its centre half
    assert pos[0][1] == [0.0, 0.0] and pos[-1][1] == [0.0, 0.0]  # a push-in straight to the centre
    assert all(a[1][0] <= b[1][0] for a, b in zip(scl, scl[1:]))
    assert not any("frame motion" in note for note in ex.notes)


def test_keyframes_match_the_render_window_mid_push(demo):
    reel = make_plain_reel(demo)
    motion = {"type": "frame", "to": [0.0, 0.0, 0.5, 0.5], "at": [0.1, 0.9], "ease": "out"}
    reel["shots"] = [{"id": "p", "source": {"image": "inputs/shots/shot1.png"}, "duration": 2.0, "motion": motion}]
    item = _spine(export_timeline(reel, demo).fcpxml)[0]
    sh = validate(reel, demo).reel.shots[0]
    sw, shp = framing.image_size(demo / "inputs/shots/shot1.png")
    for (t, (z, _)), (_, (x, y)) in zip(_keys(item, "scale"), _keys(item, "position")):
        k = int(t * 30)
        want = _pose(framing.window_for(sh.motion, sh.source, k / 59, 2.0, sw, shp, 1080, 1920), sw, shp, 1080, 1920)
        assert abs(z - want[0]) < 1e-3 and abs(x - want[1]) < 1e-3 and abs(y - want[2]) < 1e-3


def test_a_cover_crop_is_a_static_transform_and_a_fitting_still_has_none(demo, work):
    from PIL import Image

    wide = work / "wide.png"
    Image.new("RGB", (480, 270), (200, 40, 40)).save(wide)
    reel = make_plain_reel(demo)
    reel["shots"] = [
        {"id": "wide", "source": {"image": str(wide)}, "duration": 1.0},
        {"id": "tall", "source": {"image": "inputs/shots/shot1.png"}, "duration": 1.0},
    ]
    items = {i.get("name"): i for i in _spine(export_timeline(reel, demo).fcpxml)}
    tr = items["wide"].find("adjust-transform")
    assert tr is not None and tr.find("param") is None  # no keyframes: the crop does not move
    assert abs(float(tr.get("scale").split()[0]) - (16 / 9) ** 2) < 1e-3
    assert items["tall"].find("adjust-transform") is None  # 9:16 in 9:16: the editor's fit already matches


def test_music_follows_the_first_clips_transform(demo):
    reel = make_plain_reel(demo)
    reel["audio"] = {"music": "inputs/music/click120.wav", "voiceover": False}
    reel["shots"][0] = {
        "id": "p",
        "source": {"image": "inputs/shots/shot1.png"},
        "duration": 1.0,
        "motion": {"type": "frame", "to": [0.2, 0.2, 0.5, 0.5]},
    }
    first = _spine(export_timeline(reel, demo).fcpxml)[0]
    assert [c.tag for c in first] == ["adjust-transform", "asset-clip"]  # adjustments first, then connected clips
    assert first[1].get("name") == "music"


def test_a_looping_clips_keyframes_are_in_each_pieces_own_time(demo):
    reel = make_plain_reel(demo)
    motion = {"type": "frame", "to": [0.0, 0.0, 0.5, 0.5]}
    src = {"video": "inputs/clips/swirl.mp4", "trim": [0.5, 2.0], "loop": True}
    reel["shots"] = [{"id": "v", "source": src, "duration": 4.0, "motion": motion}]
    pieces = [i for i in _spine(export_timeline(reel, demo).fcpxml) if i.get("name") == "v"]
    assert len(pieces) == 3
    for p in pieces:
        start, dur = _sec(p.get("start")), _sec(p.get("duration"))
        times = [t for t, _ in _keys(p, "scale")]
        assert times[0] == start and times[-1] == start + dur - Fraction(1, 30)
    # the push-in continues across the pieces: each piece starts where the previous one ended
    ends = [_keys(p, "scale")[-1][1][0] for p in pieces]
    starts = [_keys(p, "scale")[0][1][0] for p in pieces]
    assert all(s >= e - 0.05 for e, s in zip(ends, starts[1:])) and ends[-1] > starts[0]
