"""funkbox reel voices: one approved copy line spoken in several local voices, to pick a narrator before rendering."""

import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from funkbox.reel import audio
from funkbox.reel.copydeck import parse_copy

ROOT = Path(__file__).resolve().parents[2]

DECK = {
    "lines": {
        "hook": {"text": "YOUR WORDS.\nYOUR VOICE.", "say": "Your words. Your voice."},
        "p1": {"text": "Made with FUNKBOX"},
    },
    "pronounce": {"FUNKBOX": "fun box"},
}


def _reel(work: Path, vo: bool = True) -> Path:
    (work / "copy.json").write_text(json.dumps(DECK), encoding="utf-8")
    shot = {"id": "s1", "source": {"color": "#101820"}, "duration": 3, "caption": {"copy_id": "p1"}}
    if vo:
        shot["vo"] = "p1"
    reel = {"version": 3, "copy": "copy.json", "audio": {"voiceover": vo, "voice_speed": 1.1}, "shots": [shot]}
    p = work / "talk.reel.json"
    p.write_text(json.dumps(reel), encoding="utf-8")
    return p


def test_audition_writes_one_wav_per_voice(work):
    deck = parse_copy(DECK)
    got = audio.audition(deck, "hook", ["kokoro:af_heart", "kokoro:bm_george", "piper"], work / "v")
    assert [v for v, _, _ in got] == ["kokoro:af_heart", "kokoro:bm_george", "piper"]
    assert [p.name for _, p, _ in got] == ["kokoro_af_heart.wav", "kokoro_bm_george.wav", "piper.wav"]
    for _, p, sec in got:
        with wave.open(str(p), "rb") as wf:
            assert abs(wf.getnframes() / wf.getframerate() - sec) < 1e-9
        assert sec > 0.2


def test_audition_speaks_what_a_render_would_speak(work, monkeypatch):
    spoken = []
    real = audio.synthesize

    def spy(deck, copy_id, voice=None, speed=1.0):
        spoken.append((deck.say(copy_id), voice, speed))
        return real(deck, copy_id, voice, speed)

    monkeypatch.setattr(audio, "synthesize", spy)
    audio.audition(parse_copy(DECK), "p1", ["kokoro:am_michael"], work, speed=0.9)
    assert spoken == [("Made with fun box", "kokoro:am_michael", 0.9)]  # pronounce applied, newline-free


def test_audition_refuses_an_unknown_line_or_voice(work):
    deck = parse_copy(DECK)
    with pytest.raises(ValueError, match="no line 'nope'"):
        audio.audition(deck, "nope", ["kokoro:af_heart"], work)
    with pytest.raises(ValueError, match="not a voice: alexa"):
        audio.audition(deck, "hook", ["kokoro:af_heart", "alexa"], work)
    assert not list(work.glob("*.wav"))  # nothing written before the check


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "funkbox", "reel", "voices", *args], cwd=ROOT, capture_output=True, text=True
    )


def test_cli_voices_defaults_to_the_first_spoken_line_and_the_approved_voices(work):
    reel = _reel(work)
    r = _cli(str(reel), "--out", str(work / "out"))
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0] == "line 'p1': Made with fun box"
    assert [ln.split(":")[0] + ":" + ln.split(":")[1] for ln in lines[1:]] == list(audio.APPROVED_VOICES)
    assert sorted(p.name for p in (work / "out").glob("*.wav")) == sorted(
        v.replace(":", "_") + ".wav" for v in audio.APPROVED_VOICES
    )


def test_cli_voices_takes_a_line_and_a_voice_list(work):
    reel = _reel(work, vo=False)
    r = _cli(str(reel), "--out", str(work / "o"))
    assert r.returncode != 0 and "no spoken line" in r.stderr
    r = _cli(str(reel), "--line", "hook", "--voices", "kokoro:bm_george", "--out", str(work / "o"))
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[0] == "line 'hook': Your words. Your voice."
    assert [p.name for p in (work / "o").glob("*.wav")] == ["kokoro_bm_george.wav"]
