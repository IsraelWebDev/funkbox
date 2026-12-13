"""Speech to text for video, on this machine: faster-whisper with word timings.

    transcribe("talk.mp4", language="he") -> Transcript(path=talk.words.json, srt=talk.srt, words=[...])

Writes two files next to each other: ``<name>.words.json`` (every word with its start and end in seconds, the data the
caption, retake and pause steps read) and ``<name>.srt`` (one line per phrase, for players and review). Given the
script that was read aloud, it also writes ``<name>.script-check.json``: each place where the speech and the script
disagree (a word heard differently, a script word not heard, a word heard that the script does not have), with its
time, so a misread line can be re-recorded or a misheard name passed as ``prompt``.

Nothing leaves the machine: the model runs on the CPU. The first use of a model downloads it from Hugging Face into
the usual cache. ``tiny`` is about 75 MB, ``small`` about 480 MB and ``large-v3`` about 3 GB.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from funkbox.video.clip import VideoError, _default_name, _out_path, _src, duration_of

MODELS = ("tiny", "base", "small", "medium", "large-v3")
DEFAULT_MODEL = "small"  # English: T-2 on the laptop, small within 3% of large-v3 at a third of medium's time
HEBREW_MODEL = "large-v3"  # Hebrew: small got 46% of words wrong on a short sample, large-v3 got 18% (2026-11-22)
COMPUTE = "int8"  # CPU only (the laptop has no NVIDIA GPU); a bigger compute type gains little on speech
_LOADED: dict = {}
#: ``prompt="fillers"``: Whisper tends to leave um and uh out of its transcript, so video_cutplan cannot propose them.
#: A first prompt that is itself full of fillers makes it write them down (openai/whisper discussion #1174). It can also
#: make the model add a filler it did not hear, so this is opt-in and every cut it leads to is still a proposal.
FILLER_PROMPTS = {
    "en": "Umm, let me think, uh, like, hmm... Okay, er, here's what I'm, um, thinking.",
    "he": "אממ, רגע, אה... אז, הממ, אה, זה מה שאני, אמ, חושב.",
}


@dataclass
class Transcript:
    path: Path  # <name>.words.json
    srt: Path  # <name>.srt
    model: str
    language: str
    duration: float
    words: list[dict] = field(default_factory=list)
    script_check: Path | None = None  # <name>.script-check.json, when a script was given
    differences: list[dict] = field(default_factory=list)

    def text(self) -> str:
        avg = sum(w["prob"] for w in self.words) / len(self.words) if self.words else 0.0
        out = (
            f"{len(self.words)} words, {self.duration:.1f}s, language {self.language}, model {self.model}, "
            f"average confidence {avg:.2f}"
        )
        if self.language == "he" and self.model != HEBREW_MODEL:
            out += f"\nHebrew is much more accurate on {HEBREW_MODEL}: rerun with model={HEBREW_MODEL} for captions."
        if self.script_check is not None:
            n = len(self.differences)
            out += "\nscript: matches every word" if not n else f"\nscript: {n} difference{'s' * (n != 1)}"
            out += "".join(f"\n  {describe(d)}" for d in self.differences)
        return out


def srt_time(t: float) -> str:
    """Seconds -> the SRT form ``HH:MM:SS,mmm``."""
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


_TOKEN = re.compile(r"[\w']+")


def tokens(text: str) -> list[str]:
    """Words for comparing speech with a script: lower case, punctuation dropped, apostrophes kept ("what's")."""
    return [t.strip("'") for t in _TOKEN.findall(text.lower().replace("\u2019", "'")) if t.strip("'")]


def check_script(words: list[dict], script: str) -> list[dict]:
    """Where the heard ``words`` (from a words.json) and the ``script`` text disagree, in order. Each difference is
    {"kind": "changed" | "not heard" | "extra", "script": <script words>, "heard": <heard words>, "start", "end"}:
    "changed" when the speech has other words in that place, "not heard" when script words have no speech (its time
    is the gap where they belong), "extra" when words were heard that the script does not have. Empty when every
    word matches."""
    heard = [(t, w) for w in words for t in tokens(w["text"])]
    said = [t for t, _ in heard]
    wrote = tokens(script)
    out = []
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, wrote, said, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if b1 > b0:
            start, end = heard[b0][1]["start"], heard[b1 - 1][1]["end"]
        else:  # nothing heard here: the gap between the neighbouring heard words
            start = heard[b0 - 1][1]["end"] if b0 else 0.0
            end = heard[b0][1]["start"] if b0 < len(heard) else start
        kind = {"replace": "changed", "delete": "not heard", "insert": "extra"}[op]
        out.append(
            {"kind": kind, "script": " ".join(wrote[a0:a1]), "heard": " ".join(said[b0:b1]), "start": start, "end": end}
        )
    return out


def describe(d: dict) -> str:
    """One difference as a line: '17.60s heard "pores", script "paws"'."""
    at = f"{d['start']:.2f}s"
    if d["kind"] == "changed":
        return f'{at} heard "{d["heard"]}", script "{d["script"]}"'
    if d["kind"] == "not heard":
        return f'{at} not heard: script "{d["script"]}"'
    return f'{at} heard "{d["heard"]}", not in the script'


def _read_script(script) -> tuple[Path, str]:
    p = Path(script).expanduser()
    if not p.is_file():
        raise VideoError(f"script: {script} is not a file (give a text file with the words that were read aloud)")
    text = p.read_text(encoding="utf-8")
    if not tokens(text):
        raise VideoError(f"script: {p.name} has no words")
    return p, text


def _load(model: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise VideoError("speech to text needs faster-whisper: pip install -r requirements-transcribe.txt") from None
    if model not in _LOADED:
        _LOADED[model] = WhisperModel(model, device="cpu", compute_type=COMPUTE)
    return _LOADED[model]


def default_model(language) -> str:
    """The model used when none is named: large-v3 for Hebrew, small for everything else (and for auto-detect)."""
    return HEBREW_MODEL if language == "he" else DEFAULT_MODEL


def _check(model: str, language) -> None:
    if model not in MODELS:
        raise VideoError(f"model must be one of {', '.join(MODELS)}")
    if language is not None and not (language.isalpha() and 2 <= len(language) <= 3):
        raise VideoError(f"language must be a code such as en or he, got {language!r}")


def resolve_prompt(prompt, language) -> str | None:
    """The first prompt given to the model: None for blank, the filler prompt for ``fillers`` (Hebrew when the language
    is he, English otherwise), or the text as given."""
    prompt = (prompt or "").strip()
    if not prompt:
        return None
    if prompt.lower() == "fillers":
        return FILLER_PROMPTS["he" if language == "he" else "en"]
    return prompt


def _recognise(src: Path, language, model: str, prompt: str | None = None) -> tuple[list, list, str]:
    """Run the model over a file: (phrases, words, language). Reads the whole generator before returning."""
    wm = _load(model)
    kw = {"initial_prompt": prompt} if prompt else {}
    segments, meta = wm.transcribe(str(src), language=language or None, word_timestamps=True, vad_filter=True, **kw)
    phrases, words = [], []
    for seg in segments:  # the generator does the work: read it all before writing anything
        text = seg.text.strip()
        if text:
            phrases.append((float(seg.start), float(seg.end), text))
        for w in seg.words or []:
            token = w.word.strip()
            if token:
                words.append(
                    {
                        "text": token,
                        "start": round(float(w.start), 3),
                        "end": round(float(w.end), 3),
                        "prob": round(float(w.probability), 3),
                    }
                )
    return phrases, words, meta.language


def words_in(path, language=None, model=None) -> list[dict]:
    """The words of an audio or video file with their timings, and nothing written. For callers that keep their own
    copy, such as the reel's voice-over lines. Raises VideoError when faster-whisper is not installed."""
    model = model or default_model(language)
    _check(model, language)
    src = _src(path)
    duration_of(src)  # refuses a file ffmpeg cannot read, before the model loads
    return _recognise(src, language, model)[1]


def transcribe(path, language=None, model=None, out_dir=None, name="", prompt=None, script=None) -> Transcript:
    """Transcribe the speech in a video or an audio file. ``language`` is a code such as ``en`` or ``he``; left out, it
    is detected. ``model`` is one of MODELS; left out, it follows the language (see default_model). ``prompt`` is a
    first prompt for the model: ``fillers`` keeps um and uh in the transcript (see FILLER_PROMPTS), any other text is
    passed as given (names, spellings). The words.json records it. ``script`` is a text file with what was read aloud:
    the differences between it and the speech go to ``<name>.script-check.json`` (see check_script). Never overwrites:
    a name that exists gets -2, -3 ..."""
    model = model or default_model(language)
    _check(model, language)
    script_file, script_text = _read_script(script) if script else (None, "")
    src = _src(path)
    dur = duration_of(src)  # refuses a file ffmpeg cannot read, before the model loads
    first = resolve_prompt(prompt, language)
    phrases, words, lang = _recognise(src, language, model, first)
    out = _out_path(src, out_dir, name or _default_name(src, "transcript"), suffix=".words.json")
    srt = out.with_name(out.name[: -len(".words.json")] + ".srt")
    data = {
        "source": src.name,
        "model": model,
        "language": lang,
        "duration": round(dur, 3),
        "prompt": first,
        "words": words,
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    srt.write_text(
        "".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(phrases, 1)),
        encoding="utf-8",
    )
    if script_file is None:
        return Transcript(out, srt, model, lang, dur, words)
    diffs = check_script(words, script_text)
    check = out.with_name(out.name[: -len(".words.json")] + ".script-check.json")
    check.write_text(
        json.dumps(
            {
                "source": src.name,
                "script": script_file.name,
                "words_in_script": len(tokens(script_text)),
                "words_heard": sum(len(tokens(w["text"])) for w in words),
                "ok": not diffs,
                "differences": diffs,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return Transcript(out, srt, model, lang, dur, words, check, diffs)
