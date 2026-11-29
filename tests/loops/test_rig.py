"""The loop quality rig: the fixed prompt set is valid and the runner writes what the team needs to score."""

import csv
import json
from pathlib import Path

import pytest

from funkbox.loops import presets, rig

ROOT = Path(__file__).resolve().parents[2]


def test_rig_file_is_valid():
    entries = rig.load_rig()
    assert 10 <= len(entries) <= 14
    for e in entries:
        if "look" in e:
            presets.look(e["look"], e["seed"], overrides=e.get("set"))  # raises on an unknown look or key
        if "recipe" in e:
            assert (ROOT / e["recipe"]).is_file()


@pytest.mark.parametrize(
    "bad",
    [
        {"entries": []},
        {"entries": [{"id": "a", "look": "op-art", "seed": 1}]},  # no note
        {"entries": [{"id": "a", "look": "op-art", "recipe": "x.json", "seed": 1, "note": "n"}]},  # two sources
        {"entries": [{"id": "a", "look": "op-art", "seed": "1", "note": "n"}]},  # seed not an int
        {"entries": [{"id": "A b", "look": "op-art", "seed": 1, "note": "n"}]},  # bad id
    ],
)
def test_bad_rig_is_refused(tmp_path, bad):
    f = tmp_path / "rig.json"
    f.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        rig.load_rig(f)


def test_runner_writes_files_and_scores_csv(gl, tmp_path, monkeypatch, capsys):
    entries = rig.load_rig()[:2]
    monkeypatch.setattr(rig, "load_rig", lambda: entries)
    assert rig.run_rig(tmp_path, size=64, seconds=1.0, fps=10) == 0
    for e in entries:
        for ext in ("mp4", "png", "json"):
            assert (tmp_path / f"{e['id']}.{ext}").stat().st_size > 0
        side = json.loads((tmp_path / f"{e['id']}.json").read_text())
        assert side["loop_check"]["status"] == "ok"  # the loop check was on, not skipped
    rows = list(csv.reader((tmp_path / "scores.csv").open(encoding="utf-8")))
    assert rows[0] == rig.SCORE_COLUMNS
    assert [r[0] for r in rows[1:]] == [e["id"] for e in entries]
    assert all(r[2:] == ["", "", "", ""] for r in rows[1:])
    out = capsys.readouterr().out
    assert all(e["id"] in out for e in entries)
