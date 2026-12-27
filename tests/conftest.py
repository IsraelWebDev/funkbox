import os
import sys
from pathlib import Path

if sys.platform == "linux" and "DISPLAY" not in os.environ:
    os.environ.setdefault("FUNK_GL_BACKEND", "egl")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def gl():
    from funkbox.gl.context import GLUnavailable, create_context

    try:
        return create_context()
    except GLUnavailable as e:
        pytest.skip(str(e))


@pytest.fixture()
def eng(gl):
    """A 64 x 64 engine on the shared context."""
    from funkbox.gl import Engine

    e = Engine(64, 64, gl)
    yield e
    e.release()


@pytest.fixture()
def inputs(tmp_path, monkeypatch):
    """An empty inputs folder."""
    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))
    return tmp_path


@pytest.fixture()
def work(tmp_path, monkeypatch):
    """A scratch folder that is the inputs folder, with outputs in ``out/`` under it."""
    monkeypatch.setenv("FUNK_OUT", str(tmp_path / "out"))
    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))
    return tmp_path
