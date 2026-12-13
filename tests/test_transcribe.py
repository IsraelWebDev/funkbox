"""Speech to text: word timings from faster-whisper, written to words.json and an SRT.

The fixture tests/data/speech_en.mp4 is a black frame with a 7.5 s English sentence spoken by Kokoro-82M (Apache-2.0),
generated for this test and committed as the output of that model.
"""

import importlib.util
import json
from pathlib import Path

import pytest

from funkbox.video import transcribe as tr
from funkbox.video.clip import VideoError

FIXTURE = Path(__file__).parent / "data" / "speech_en.mp4"
KEY_WORDS = ["shua", "chanuka", "party", "candles", "together", "family"]
needs_whisper = pytest.mark.skipif(
    importlib.util.find_spec("faster_whisper") is None,
    reason="faster-whisper is not installed (pip install -r requirements-transcribe.txt)",
)


@pytest.fixture()
def work(tmp_path, monkeypatch):
    monkeypatch.setenv("FUNK_OUT", str(tmp_path / "out"))
    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))
    return tmp_path


def test_the_model_follows_the_language_when_none_is_named():
    assert tr.default_model("he") == "large-v3"  # small got half the Hebrew words wrong on the T-2 sample
    assert tr.default_model("en") == "small"  # English: small is within 3% of large-v3 at a third of the time
    assert tr.default_model(None) == "small"  # auto-detect cannot know the language before the model loads
    assert {tr.default_model("he"), tr.default_model("en")} <= set(tr.MODELS)


def test_a_hebrew_transcript_on_a_smaller_model_says_to_rerun_on_the_large_one():
    small = tr.Transcript(Path("a.words.json"), Path("a.srt"), "small", "he", 3.0, [])
    assert "rerun with model=large-v3" in small.text()
    large = tr.Transcript(Path("a.words.json"), Path("a.srt"), "large-v3", "he", 3.0, [])
    assert "rerun" not in large.text()
    english = tr.Transcript(Path("a.words.json"), Path("a.srt"), "small", "en", 3.0, [])
    assert "rerun" not in english.text()


def test_srt_timestamps_are_hours_minutes_seconds_and_milliseconds():
    assert tr.srt_time(0) == "00:00:00,000"
    assert tr.srt_time(2.5) == "00:00:02,500"
    assert tr.srt_time(3723.4567) == "01:02:03,457"


def test_unknown_model_is_refused(work):
    with pytest.raises(VideoError, match="model must be one of"):
        tr.transcribe(FIXTURE, model="huge", out_dir=work)


def test_a_language_must_be_a_code(work):
    with pytest.raises(VideoError, match="language"):
        tr.transcribe(FIXTURE, language="english please", out_dir=work)


def test_missing_package_gives_the_install_hint(work, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def without_faster_whisper(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_faster_whisper)
    with pytest.raises(VideoError, match="requirements-transcribe.txt"):
        tr.transcribe(FIXTURE, model="tiny", out_dir=work)


@needs_whisper
def test_speech_becomes_words_with_timings_and_an_srt(work):
    res = tr.transcribe(FIXTURE, model="tiny", language="en", out_dir=work, name="speech")
    assert res.path.name == "speech.words.json" and res.srt.name == "speech.srt"
    data = json.loads(res.path.read_text(encoding="utf-8"))
    assert data["model"] == "tiny" and data["language"] == "en"
    words = data["words"]
    assert words and all(set(w) == {"text", "start", "end", "prob"} for w in words)
    starts = [w["start"] for w in words]
    assert starts == sorted(starts)
    assert all(0 <= w["start"] <= w["end"] <= data["duration"] + 0.05 for w in words)
    heard = {w["text"].strip(".,!?").lower() for w in words}
    missing = [w for w in KEY_WORDS if w not in heard]
    assert len(missing) <= 1, missing  # a small model may mishear one word
    srt = res.srt.read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,") and " --> " in srt


@needs_whisper
def test_a_second_run_never_overwrites_the_first(work):
    first = tr.transcribe(FIXTURE, model="tiny", out_dir=work, name="again")
    second = tr.transcribe(FIXTURE, model="tiny", out_dir=work, name="again")
    assert first.path != second.path and second.path.name == "again-2.words.json"
    assert first.path.exists() and second.srt.name == "again-2.srt"


@needs_whisper
def test_an_audio_only_file_is_transcribed_too(work):
    import subprocess

    from funkbox.media import require_ffmpeg

    wav = work / "speech.wav"
    subprocess.run([require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(FIXTURE), "-vn", "-y", str(wav)], check=True)  # fmt: skip
    res = tr.transcribe(wav, model="tiny", language="en", out_dir=work, name="audio-only")
    assert res.path.name == "audio-only.words.json" and res.duration > 5
    heard = {w["text"].strip(".,!?").lower() for w in res.words}
    assert len(set(KEY_WORDS) & heard) >= 4
    words = tr.words_in(wav, language="en", model="tiny")
    assert words and all({"text", "start", "end", "prob"} <= set(w) for w in words)


def test_the_fillers_prompt_follows_the_language():
    assert tr.resolve_prompt("", "en") is None and tr.resolve_prompt(None, None) is None
    assert tr.resolve_prompt("fillers", "en") == tr.FILLER_PROMPTS["en"]
    assert tr.resolve_prompt("Fillers", None) == tr.FILLER_PROMPTS["en"]  # auto-detect: English
    assert tr.resolve_prompt("fillers", "he") == tr.FILLER_PROMPTS["he"]
    assert tr.resolve_prompt("  Chanuka, Shua  ", "en") == "Chanuka, Shua"  # any other text is passed as given
    assert all(w in tr.FILLER_PROMPTS["en"].lower() for w in ("um", "uh", "hmm"))
    assert "אה" in tr.FILLER_PROMPTS["he"]


class _FakeModel:
    """Stands in for faster-whisper: records the keyword arguments and hears one filler."""

    def __init__(self):
        self.kwargs = None

    def transcribe(self, src, **kwargs):
        from types import SimpleNamespace as NS

        self.kwargs = kwargs
        word = NS(word=" um", start=0.1, end=0.4, probability=0.9)
        return iter([NS(text=" um", start=0.1, end=0.4, words=[word])]), NS(language="en")


@pytest.mark.parametrize(("prompt", "sent"), [(None, None), ("fillers", tr.FILLER_PROMPTS["en"]), ("Shua", "Shua")])
def test_the_prompt_reaches_the_model_and_the_words_file(work, monkeypatch, prompt, sent):
    fake = _FakeModel()
    monkeypatch.setattr(tr, "_load", lambda model: fake)
    res = tr.transcribe(FIXTURE, model="tiny", language="en", out_dir=work, name="p", prompt=prompt)
    assert fake.kwargs.get("initial_prompt") == sent
    assert ("initial_prompt" in fake.kwargs) == (sent is not None)  # no prompt: the model's own default
    assert json.loads(res.path.read_text(encoding="utf-8"))["prompt"] == sent
    assert [w["text"] for w in res.words] == ["um"]


def test_the_mcp_tool_and_the_cli_take_the_prompt(work, monkeypatch):
    from funkbox.video import tools

    seen = []
    monkeypatch.setattr(tr, "_load", lambda model: _FakeModel())
    real = tr.transcribe
    monkeypatch.setattr(tr, "transcribe", lambda *a, **k: seen.append(k.get("prompt")) or real(*a, **k))
    tools.video_transcribe(str(FIXTURE), language="en", model="tiny", name="mcp", prompt="fillers")
    tools.video_transcribe(str(FIXTURE), language="en", model="tiny", name="mcp2")
    from funkbox.cli import main

    assert (
        main(["video", "transcribe", str(FIXTURE), "--model", "tiny", "--language", "en", "--prompt", "fillers"]) == 0
    )
    assert seen == ["fillers", None, "fillers"]


def _w(text, start, end):
    return {"text": text, "start": start, "end": end, "prob": 0.9}


HEARD = [_w("Meet", 2.98, 3.2), _w("Glomop", 3.2, 3.7), _w("Deep", 3.7, 4.0), _w("Clean.", 4.0, 5.06),
         _w("Safe", 15.23, 15.6), _w("for", 15.6, 15.8), _w("wool,", 15.8, 16.3), _w("kids", 16.5, 16.9),
         _w("and", 16.9, 17.1), _w("pores.", 17.6, 18.21)]  # fmt: skip


def test_a_script_that_was_read_word_for_word_has_no_differences():
    assert tr.check_script(HEARD, "Meet GLOWMOP Deep Clean.") != []
    assert tr.check_script(HEARD[:1] + HEARD[2:4], "meet deep clean") == []  # case and punctuation do not count
    assert tr.tokens("What’s hiding?") == ["what's", "hiding"]  # a curly apostrophe is the same word


def test_a_word_heard_differently_is_listed_with_its_time():
    diffs = tr.check_script(HEARD, "Meet GLOWMOP Deep Clean. Safe for wool, kids and paws.")
    assert diffs == [
        {"kind": "changed", "script": "glowmop", "heard": "glomop", "start": 3.2, "end": 3.7},
        {"kind": "changed", "script": "paws", "heard": "pores", "start": 17.6, "end": 18.21},
    ]
    assert tr.describe(diffs[1]) == '17.60s heard "pores", script "paws"'


def test_script_words_not_heard_and_extra_words_heard_are_listed():
    missing = tr.check_script(HEARD[4:], "Safe for wool, kids, pets and pores.")
    assert missing == [{"kind": "not heard", "script": "pets", "heard": "", "start": 16.9, "end": 16.9}]
    assert tr.describe(missing[0]) == '16.90s not heard: script "pets"'
    extra = tr.check_script(HEARD[4:], "Safe for wool and pores.")
    assert extra == [{"kind": "extra", "script": "", "heard": "kids", "start": 16.5, "end": 16.9}]
    assert "not in the script" in tr.describe(extra[0])
    tail = tr.check_script(HEARD[:4], "Meet Glomop Deep Clean. Today.")
    assert tail == [{"kind": "not heard", "script": "today", "heard": "", "start": 5.06, "end": 5.06}]


def test_a_script_check_file_is_written_next_to_the_words(work, monkeypatch):
    class Model:
        def transcribe(self, src, **kwargs):
            from types import SimpleNamespace as NS

            ws = [NS(word=" " + w["text"], start=w["start"], end=w["end"], probability=0.9) for w in HEARD[4:]]
            return iter([NS(text=" Safe for wool, kids and pores.", start=15.23, end=18.21, words=ws)]), NS(
                language="en"
            )

    monkeypatch.setattr(tr, "_load", lambda model: Model())
    script = work / "script.txt"
    script.write_text("Safe for wool, kids and paws.\n", encoding="utf-8")
    res = tr.transcribe(FIXTURE, model="tiny", language="en", out_dir=work, name="ad", script=script)
    assert res.script_check.name == "ad.script-check.json" and res.script_check.parent == res.path.parent
    data = json.loads(res.script_check.read_text(encoding="utf-8"))
    assert data["script"] == "script.txt" and data["ok"] is False
    assert data["words_in_script"] == 6 and data["words_heard"] == 6
    assert [d["heard"] for d in data["differences"]] == ["pores"]
    assert 'heard "pores", script "paws"' in res.text() and "script: 1 difference" in res.text()
    script.write_text("Safe for wool, kids and pores.", encoding="utf-8")
    again = tr.transcribe(FIXTURE, model="tiny", language="en", out_dir=work, name="ad", script=script)
    assert again.script_check.name == "ad-2.script-check.json" and again.differences == []
    assert "script: matches every word" in again.text()
    plain = tr.transcribe(FIXTURE, model="tiny", language="en", out_dir=work, name="plain")
    assert plain.script_check is None and "script" not in plain.text()


def test_a_missing_or_empty_script_is_refused_before_the_model_loads(work, monkeypatch):
    monkeypatch.setattr(tr, "_load", lambda model: pytest.fail("the model must not load"))
    with pytest.raises(VideoError, match="is not a file"):
        tr.transcribe(FIXTURE, model="tiny", out_dir=work, script=work / "nope.txt")
    (work / "empty.txt").write_text(" ... \n", encoding="utf-8")
    with pytest.raises(VideoError, match="has no words"):
        tr.transcribe(FIXTURE, model="tiny", out_dir=work, script=work / "empty.txt")


def test_the_mcp_tool_and_the_cli_take_the_script(work, monkeypatch, capsys):
    from funkbox.video import tools

    monkeypatch.setattr(tr, "_load", lambda model: _FakeModel())
    script = work / "s.txt"
    script.write_text("um", encoding="utf-8")
    out = tools.video_transcribe(str(FIXTURE), language="en", model="tiny", name="mcp", script=str(script))
    assert "script: matches every word" in out[0] and "script check: " in out[0]
    from funkbox.cli import main

    assert (
        main(["video", "transcribe", str(FIXTURE), "--model", "tiny", "--language", "en", "--script", str(script)]) == 0
    )
    assert "script check: " in capsys.readouterr().out
