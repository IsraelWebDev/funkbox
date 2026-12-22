"""Sources ledger: what each shot of a reel was made from, saved next to the text audit."""

import hashlib
import json

from conftest import make_plain_reel
from funkbox.reel import sources, timeline
from funkbox.reel.schema import parse_reel


def ledger_reel(tmp_path, recipe=None):  # tmp_path: a folder inside the path fence (the work fixture)
    """A colour shot, a supplied image and a video, with an optional loop recipe beside the video."""
    (tmp_path / "still.png").write_bytes(b"not really a png")
    (tmp_path / "loop.mp4").write_bytes(b"not really a video")
    if recipe is not None:
        (tmp_path / "loop.json").write_text(json.dumps(recipe), encoding="utf-8")
    d = {
        "copy": "c.json",
        "settings": {"fps": 30},
        "shots": [
            {"id": "open", "source": {"color": "#112233"}, "duration": 1.0},
            {"id": "pic", "source": {"image": "still.png"}, "duration": 1.0},
            {"id": "move", "source": {"video": "loop.mp4", "loop": True, "trim": [0.5, 1.5]}, "duration": 1.0},
        ],
        "end_card": {"template": "brand-split", "duration": 2.0, "copy": {"headline": "a"}},
        "audio": {"voiceover": False},
    }
    reel = parse_reel(d, base_dir=tmp_path)
    return reel, timeline.build_timeline(reel, {}, None)


RECIPE = {
    "settings": {"seed": 73},
    "layers": [{"type": "shader", "shader": "shaders/plasma.frag"}],
    "loop_check": {"status": "ok", "reason": "seamless"},
}


def test_every_shot_and_the_end_card_get_a_row_with_its_time_span(work):
    tmp_path = work
    reel, spans = ledger_reel(tmp_path, RECIPE)
    doc = sources.sources_ledger(reel, spans, 30)
    assert [r["shot"] for r in doc["shots"]] == ["open", "pic", "move", "end_card"]
    for r, sp in zip(doc["shots"], spans):
        assert (r["start_s"], r["end_s"]) == (round(sp.start_frame / 30, 3), round(sp.end_frame / 30, 3))
    assert doc["shots"][0]["origin"] == "solid colour #112233" and "file" not in doc["shots"][0]
    assert doc["shots"][-1] == {
        "shot": "end_card",
        "start_s": doc["shots"][-1]["start_s"],
        "end_s": doc["shots"][-1]["end_s"],
        "kind": "end_card",
        "origin": "end card template brand-split",
    }


def test_files_carry_their_hash_and_a_loop_recipe_names_the_shader_seed_and_seam(work):
    tmp_path = work
    reel, spans = ledger_reel(tmp_path, RECIPE)
    pic, move = sources.sources_ledger(reel, spans, 30)["shots"][1:3]
    assert pic["file"] == "still.png" and pic["origin"] == "supplied"  # no sidecar: funkbox does not guess
    assert pic["sha256"] == hashlib.sha256(b"not really a png").hexdigest()
    assert move["origin"] == "shader loop: shaders/plasma.frag, seed 73, seam: seamless"
    assert move["loop"] is True and move["trim"] == [0.5, 1.5]


def test_a_sidecar_that_is_not_a_loop_recipe_leaves_the_file_supplied(work):
    tmp_path = work
    for recipe in ({"title": "notes"}, {"layers": [{"type": "image", "path": "x.png"}]}):
        reel, spans = ledger_reel(tmp_path, recipe)
        assert sources.sources_ledger(reel, spans, 30)["shots"][2]["origin"] == "supplied"
    (tmp_path / "loop.json").write_text("{broken", encoding="utf-8")
    assert sources.loop_origin(tmp_path / "loop.mp4") is None


def test_a_missing_file_is_listed_without_a_hash(work):
    tmp_path = work
    reel, spans = ledger_reel(tmp_path)
    (tmp_path / "still.png").unlink()
    assert sources.sources_ledger(reel, spans, 30)["shots"][1]["sha256"] is None


def test_the_ledger_file_and_the_table(work):
    tmp_path = work
    reel, spans = ledger_reel(tmp_path, RECIPE)
    rep = sources.write_sources(reel, spans, 30, "final", tmp_path)
    doc = json.loads((tmp_path / "final.sources.json").read_text(encoding="utf-8"))
    assert rep == {"path": str(tmp_path / "final.sources.json")} and doc["reel"] == "final" and doc["fps"] == 30
    lines = sources.table(doc)
    assert len(lines) == 4 and "loop.mp4" in lines[2] and "(shader loop: shaders/plasma.frag" in lines[2]
    assert lines[1].split()[-3:] == ["pic", "still.png", "(supplied)"]


def test_a_render_with_the_audit_writes_the_ledger(demo, gl, work, monkeypatch):
    from funkbox.reel import render

    monkeypatch.setenv("REEL_DEPTH", "stub")
    d = make_plain_reel(demo)
    d["settings"] = {"width": 270, "height": 480, "fps": 10, "safe_area": "reels"}
    out = render.render_reel(d, "led", base_dir=demo, out_dir=work, audit=True, with_audio=False)
    path = work / "led.sources.json"
    assert out.paths["sources"] == str(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    plan = render.prepare(d, demo)
    assert [r["shot"] for r in doc["shots"]] == [sp.id for sp in plan.spans]


def test_the_cli_prints_the_table_or_the_json(work, capsys):
    from types import SimpleNamespace

    from funkbox.reel import cli

    ledger_reel(work, RECIPE)
    reel_json = work / "x.reel.json"
    (work / "c.json").write_text(json.dumps({"lines": {"a": {"text": "A"}}}), encoding="utf-8")
    reel_json.write_text(
        json.dumps(
            {
                "copy": "c.json",
                "shots": [{"id": "move", "source": {"video": "loop.mp4", "loop": True}, "duration": 1.0}],
                "audio": {"voiceover": False},
            }
        ),
        encoding="utf-8",
    )
    assert cli.cmd_sources(SimpleNamespace(reel=str(reel_json), project=None, json=False)) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and "move" in out[0] and "seam: seamless" in out[0]
    assert cli.cmd_sources(SimpleNamespace(reel=str(reel_json), project=None, json=True)) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["shots"][0]["origin"] == "shader loop: shaders/plasma.frag, seed 73, seam: seamless"
