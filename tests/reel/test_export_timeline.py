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
