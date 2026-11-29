"""The opt-in voice without a GPL package (FUNK_PHONEMIZER=gruut): phoneme mapping, a real render, a licence check.

The render and licence tests need the opt-in packages (pip install -r requirements-reel-nogpl.txt) and, for the
render, the Kokoro model (funkbox reel setup-models); they skip where those are absent (the CI image has neither).
"""

from __future__ import annotations

import importlib.metadata as md
import re
import wave

import numpy as np
import pytest

from funkbox.reel import audio


def test_default_phonemizer_is_unchanged(monkeypatch):
    monkeypatch.delenv("FUNK_PHONEMIZER", raising=False)
    assert audio.phonemizer() == "espeak"
    monkeypatch.setenv("FUNK_PHONEMIZER", "gruut")
    assert audio.phonemizer() == "gruut"
    monkeypatch.setenv("FUNK_PHONEMIZER", "nonsense")
    with pytest.raises(RuntimeError, match="espeak"):
        audio.phonemizer()


def test_phonemes_are_kokoro_symbols_and_unknown_names_are_spoken():
    pytest.importorskip("gruut")
    from funkbox.reel.voice_nogpl import VOCAB, phonemize

    ph = phonemize("Hello from Funkbox. Join Kesher Club!")
    assert ph and all(c in VOCAB for c in ph), ph
    assert "O" in ph and "ʤ" in ph  # oʊ and dʒ are single Kokoro symbols
    assert "❓" not in ph and len(ph.split()) >= 6  # the brand names got phonemes, none was dropped


def test_chunks_respect_the_model_limit():
    from funkbox.reel.voice_nogpl import _chunks

    text = " ".join(["həlˈO"] * 400)
    pieces = _chunks(text, 510)
    assert len(pieces) > 1 and all(len(p) <= 510 for p in pieces)
    assert " ".join(pieces).split() == text.split()


def test_renders_one_sentence_that_is_not_silent(monkeypatch, tmp_path):
    pytest.importorskip("gruut")
    pytest.importorskip("onnxruntime")
    if not all(p.exists() for p in audio.kokoro_files()):
        pytest.skip("Kokoro model files are not downloaded (funkbox reel setup-models)")
    monkeypatch.setenv("FUNK_PHONEMIZER", "gruut")
    audio._KOKORO = None
    out = tmp_path / "nogpl.wav"
    audio._kokoro_wav("Hello from the voice test.", "af_heart", 1.0, out)
    with wave.open(str(out), "rb") as wf:
        sr, raw = wf.getframerate(), wf.readframes(wf.getnframes())
    y = np.frombuffer(raw, "<i2").astype(np.float64) / 32768
    print(f"nogpl wav: {len(y) / sr:.2f}s peak {np.abs(y).max():.3f} rms {np.sqrt((y**2).mean()):.3f}")
    assert 0.8 < len(y) / sr < 5
    assert np.abs(y).max() > 0.1 and np.sqrt((y**2).mean()) > 0.01  # speech, not silence
    audio._KOKORO = None


# --- licence check: every package the opt-in path installs ------------------------------------------------------

#: these must never be reachable from the opt-in path
FORBIDDEN = {
    "phonemizer",
    "phonemizer-fork",
    "espeakng-loader",
    "espeakng",
    "kokoro-onnx",
    "piper-tts",
    "g2p-en",
    "distance",
}
#: weak copyleft, not GPL: allowed only when named here, so a new one fails the test and gets a decision
LGPL_OK = {"num2words"}


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _closure(roots: list[str]) -> dict[str, md.Distribution]:
    """The installed distributions reachable from ``roots`` through Requires-Dist (no extras, markers evaluated)."""
    from packaging.requirements import Requirement

    seen: dict[str, md.Distribution] = {}
    todo = list(roots)
    while todo:
        name = _norm(todo.pop())
        if name in seen:
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue  # a marker-excluded or optional requirement that is not installed
        seen[name] = dist
        for line in dist.requires or []:
            r = Requirement(line)
            if r.marker is None or r.marker.evaluate({"extra": ""}):
                todo.append(r.name)
    return seen


def _licence_text(dist: md.Distribution) -> str:
    m = dist.metadata
    # the License field of some packages is the whole licence text (it quotes "Lesser" in a GPL), so use its first line
    first = ((m.get("License") or "").strip().splitlines() or [""])[0].strip()
    return " | ".join([m.get("License-Expression") or "", first] + m.get_all("Classifier", []))


def _short(dist: md.Distribution) -> str:
    """One readable licence label: the SPDX expression, a short License field, else the trove classifier."""
    m = dist.metadata
    one = (m.get("License-Expression") or m.get("License") or "").strip()
    if one and len(one) < 60 and "\n" not in one:
        return one
    cls = [c.split(" :: ")[-1] for c in m.get_all("Classifier", []) if c.startswith("License ::")]
    return "; ".join(cls) or "UNKNOWN"


def _kind(text: str) -> str:
    t = text.lower()
    if re.search(r"lgpl|lesser general public|library general public|library or lesser", t):
        return "lgpl"
    if re.search(r"\bagpl\b|affero|\bgpl\b|gpl-|gplv|general public license", t):
        return "gpl"
    return "other"


def test_licence_classifier():
    assert _kind("License :: OSI Approved :: GNU General Public License v3 or later (GPLv3+)") == "gpl"
    assert _kind("GPL-3.0-or-later") == "gpl"
    assert _kind("GNU Library or Lesser General Public License (LGPL)") == "lgpl"
    assert _kind("MIT License") == "other" and _kind("Apache-2.0 AND CNRI-Python") == "other"


def test_optin_path_installs_no_gpl_package():
    pytest.importorskip("gruut")
    pytest.importorskip("onnxruntime")
    pkgs = _closure(["gruut", "onnxruntime", "numpy"])
    rows = {n: (d.version, _kind(_licence_text(d))) for n, d in sorted(pkgs.items())}
    print("opt-in voice path packages:")
    for n, (v, k) in rows.items():
        print(f"  {n}=={v}  [{k}]  {_short(pkgs[n])}")
    assert not FORBIDDEN & set(rows), sorted(FORBIDDEN & set(rows))
    assert [n for n, d in pkgs.items() if _short(d) == "UNKNOWN"] == []  # a package with no licence data is a finding
    assert [n for n, (_, k) in rows.items() if k == "gpl"] == []
    assert {n for n, (_, k) in rows.items() if k == "lgpl"} <= LGPL_OK
