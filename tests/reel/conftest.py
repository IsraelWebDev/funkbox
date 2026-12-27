import os
import sys
from pathlib import Path

if sys.platform == "linux" and "DISPLAY" not in os.environ:
    os.environ.setdefault("FUNK_GL_BACKEND", "egl")

os.environ.setdefault("REEL_DEPTH", "stub")  # tests never run the ONNX models unless asked
os.environ.setdefault("REEL_TTS", "stub")

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "examples" / "reel_demo"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def demo(tmp_path_factory, gl):
    """Synthetic demo assets at 270x480 inside FUNK_HOME/out/ (the only writable place)."""
    import make_assets
    from funkbox.config import funk_out

    d = funk_out() / "test_demo_assets"
    make_assets.make(d, 270, 480)
    return d


@pytest.fixture
def work(request):
    """A scratch folder inside FUNK_OUT (the path fence only allows FUNK_HOME/OUT/INPUTS)."""
    import re
    import shutil

    from funkbox.config import funk_out

    d = funk_out() / "test_work" / re.sub(r"[^A-Za-z0-9_-]", "_", request.node.name)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    return d


@pytest.fixture
def penv(work, monkeypatch):
    """Projects and inbox folders inside the scratch folder."""
    monkeypatch.setenv("FUNK_PROJECTS", str(work / "projects"))
    monkeypatch.setenv("FUNK_INBOX", str(work / "inbox"))
    return work


def make_plain_reel(demo, shot_seconds=1.0, **over):
    """The demo reel with voiceover/music off and fixed durations (no audio needed)."""
    import json

    d = json.loads((demo / "demo.reel.json").read_text())
    d["audio"] = {"voiceover": False}
    for sh in d["shots"]:
        sh["duration"] = shot_seconds
        sh.pop("vo", None)
    d.update(over)
    return d


def make_variant_reel(demo):
    """A short, small reel for tests that render it several times: one shot of each source and caption reveal the demo
    reel has (typewriter over a still, words with a product, pop on a colour, none over a clip) and the end card."""
    d = make_plain_reel(demo)
    d["settings"] = {**d["settings"], "width": 270, "height": 480, "fps": 10}
    seconds = {"s1": 2.5, "s2": 2.5, "s4": 1.0, "s6": 1.0}  # typed captions need room to finish, or the audit fails
    d["shots"] = [{**sh, "duration": seconds[sh["id"]]} for sh in d["shots"] if sh["id"] in seconds]
    d["end_card"]["duration"] = 2.5
    return d
