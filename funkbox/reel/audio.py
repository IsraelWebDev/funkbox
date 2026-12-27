"""Audio for reels: local TTS (Kokoro, or Piper), music beat detection, ducked mix, loudness normalisation.

No librosa: onset strength = spectral flux, tempo = autocorrelation (70-180 BPM), beat grid by
scoring a comb against the onset envelope. The mix is one ffmpeg filtergraph per pass
(music at ``music_gain_db``, VO delayed to its start times, music ducked while VO plays, end card
muted, then two-pass ``loudnorm``).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from funkbox.config import funk_out, get as _config, models_dir, resolve_path
from funkbox.media import filter_script_args, require_ffmpeg, wav_duration

from .copydeck import CopyDeck
from .depth import models_manifest
from .schema import Reel

SR_VO = 22050
STUB_SEC_PER_CHAR = 0.06
DUCK_RAMP = 0.15
TARGET_TP = -1.5
LIMITER_CEIL = 0.708  # -3 dBFS sample peak: headroom for inter-sample peaks and loudnorm's trim
END_FADE = 0.3


def _log(*a) -> None:
    print(*a, file=sys.stderr)


# --------------------------------------------------------------------------- #
# TTS
# --------------------------------------------------------------------------- #
_VOICE = None
_KOKORO = None
DEFAULT_VOICE = "kokoro:af_heart"
#: the Kokoro voices we have listened to and approved for ads; any Kokoro voice id works
APPROVED_VOICES = ("kokoro:af_heart", "kokoro:am_michael", "kokoro:bm_george")
VOICE_RE = re.compile(r"^(piper|kokoro:[a-z]{2}_[a-z]+)$")


def _model_files(key: str) -> tuple[Path, Path]:
    fs = [models_dir() / f["dest"] for f in models_manifest()[key]["files"]]
    return fs[0], fs[1]


def voice_files() -> tuple[Path, Path]:
    return _model_files("voice")


def kokoro_files() -> tuple[Path, Path]:
    return _model_files("kokoro")


def _has(mod: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(mod) is not None


def phonemizer() -> str:
    """Kokoro's text-to-phoneme step: "espeak" (default, kokoro-onnx, GPL-3.0 espeak-ng) or "gruut" (opt in with
    FUNK_PHONEMIZER=gruut: onnxruntime + gruut, no GPL package; see docs/specs/voice-no-gpl-spike.md)."""
    import os

    want = (os.environ.get("FUNK_PHONEMIZER") or "espeak").strip().lower()
    if want not in ("espeak", "gruut"):
        raise RuntimeError(f"FUNK_PHONEMIZER={want!r}: use espeak (default) or gruut")
    return want


def _kokoro_ready() -> bool:
    mods = ("gruut", "onnxruntime") if phonemizer() == "gruut" else ("kokoro_onnx",)
    return all(_has(m) for m in mods) and all(p.exists() for p in kokoro_files())


def _piper_ready() -> bool:
    return _has("piper") and all(p.exists() for p in voice_files())


def resolve_voice(voice: str | None = None) -> str:
    """The voice a reel will speak with: its ``audio.voice`` ("kokoro:<id>" or "piper"), else FUNK_VOICE, else
    Kokoro's af_heart when installed, else Piper."""
    import os

    want = voice or os.environ.get("FUNK_VOICE") or ""
    if want:
        return want
    return DEFAULT_VOICE if _kokoro_ready() or not _piper_ready() else "piper"


def tts_mode(voice: str | None = None) -> str:
    """ "kokoro" | "piper" | "stub" | "none". REEL_TTS=stub|off forces a mode; the stub is for tests only."""
    forced = _config().reel_tts
    if forced in ("stub", "off", "none"):
        return "stub" if forced == "stub" else "none"
    v = resolve_voice(voice)
    if v.startswith("kokoro:"):
        return "kokoro" if _kokoro_ready() else "none"
    return "piper" if _piper_ready() else "none"


def tts_unavailable_reason(voice: str | None = None) -> str:
    v = resolve_voice(voice)
    if v.startswith("kokoro:"):
        if phonemizer() == "gruut" and not (_has("gruut") and _has("onnxruntime")):
            return "gruut and onnxruntime are not installed (pip install -r requirements-reel-nogpl.txt)"
        if phonemizer() == "espeak" and not _has("kokoro_onnx"):
            return "kokoro-onnx is not installed (pip install -r requirements-reel.txt)"
        return f"no Kokoro model in {models_dir()} (run: funkbox reel setup-models)"
    if not _has("piper"):
        return "piper-tts is not installed (pip install -r requirements-reel.txt)"
    return f"no Piper voice found in {models_dir()} (run: funkbox reel setup-models)"


def _voice():
    global _VOICE
    if _VOICE is None:
        from piper import PiperVoice

        onnx, cfg = voice_files()
        _VOICE = PiperVoice.load(onnx, cfg)
    return _VOICE


def _kokoro():
    global _KOKORO
    if _KOKORO is None or _KOKORO[0] != phonemizer():
        model, voices = kokoro_files()
        if phonemizer() == "gruut":
            from .voice_nogpl import NoGplKokoro as Kokoro
        else:
            from kokoro_onnx import Kokoro
        _KOKORO = (phonemizer(), Kokoro(str(model), str(voices)))
    return _KOKORO[1]


SENTENCE_PAUSE = 0.32  # seconds of silence after a sentence inside one line (". ", "! ", "? ")
_SENTENCE_END = re.compile(r"[.!?\u2026][\"'\u201d)\]]*(?=\s)")
_NOT_AN_END = re.compile(r"(\b[A-Za-z]\.)+$|\b(Mr|Mrs|Ms|Dr|St|vs|etc|No|Jr|Sr)\.$")


def sentences(text: str) -> list[str]:
    """``text`` split after each sentence end ("Wemby. Clark. Rose." -> three), so each gets a real pause.
    Initials (G.L.O.W.) and common abbreviations (Mr., Dr., vs.) are not sentence ends."""
    text = text.strip()
    out, start = [], 0
    for m in _SENTENCE_END.finditer(text):
        if m.group()[0] == "." and _NOT_AN_END.search(text[start : m.start() + 1]):
            continue
        out.append(text[start : m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [p for p in out if p]


def _trim(y: np.ndarray, sr: int, floor: float = 0.01) -> np.ndarray:
    """Cut the model's own leading/trailing near-silence so the pauses we add are the pauses heard."""
    loud = np.nonzero(np.abs(y) > floor)[0]
    if not loud.size:
        return y
    pad = int(0.03 * sr)
    return y[max(0, loud[0] - pad) : loud[-1] + pad]


def _kokoro_wav(text: str, voice_id: str, speed: float, path: Path, pause: float = SENTENCE_PAUSE) -> None:
    lang = "en-gb" if voice_id.startswith("b") else "en-us"
    k = _kokoro()
    if voice_id not in k.get_voices():
        raise RuntimeError(
            f"Kokoro has no voice {voice_id!r}; try {', '.join(v.split(':')[1] for v in APPROVED_VOICES)}"
        )
    parts, sr = [], 24000
    for i, sent in enumerate(sentences(text) or [text]):
        a, sr = k.create(sent, voice=voice_id, speed=speed, lang=lang)
        if i:
            parts.append(np.zeros(int(pause / max(speed, 0.1) * sr)))
        parts.append(_trim(np.asarray(a, np.float64), int(sr)))
    y = np.concatenate(parts)
    peak = float(np.abs(y).max()) if y.size else 0.0
    if peak > 0.98:
        y = y * (0.98 / peak)
    _write_wav(path, y, int(sr))


def _write_wav(path: Path, y: np.ndarray, sr: int) -> None:
    """Mono 16-bit wav of ``y`` (floats in -1..1, clipped)."""
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def _stub_wav(text: str, path: Path) -> None:
    """Sine bursts, one per word, total length proportional to the character count."""
    n = len(text)
    total = max(0.2, n * STUB_SEC_PER_CHAR)
    y = np.zeros(int(round(total * SR_VO)), dtype=np.float64)
    pos = 0
    for word in re.split(r"( )", text):
        L = len(word) * STUB_SEC_PER_CHAR
        if word.strip():
            a, b = int(pos * SR_VO), int(min(total, pos + max(0.03, L - 0.03)) * SR_VO)
            t = np.arange(b - a) / SR_VO
            f = 170 + 17 * (int(hashlib.md5(word.encode()).hexdigest(), 16) % 9)
            env = np.sin(np.pi * np.arange(b - a) / max(1, b - a)) ** 0.5
            y[a:b] += 0.35 * env * np.sin(2 * np.pi * f * t)
        pos += L
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_wav(path, y, SR_VO)


def synthesize(deck: CopyDeck, copy_id: str, voice: str | None = None, speed: float = 1.0) -> Path:
    """TTS for one copy line (``say`` text, pronunciations applied) -> cached wav."""
    mode = tts_mode(voice)
    if mode == "none":
        raise RuntimeError(f"voiceover needs a TTS voice: {tts_unavailable_reason(voice)}")
    text = deck.say(copy_id)
    onnx, _ = voice_files()
    ident = {
        "piper": f"piper:{onnx.name}",
        "stub": "stub",
        "kokoro": f"{resolve_voice(voice)}@{speed:g}:p{SENTENCE_PAUSE:g}:{kokoro_files()[0].name}"
        + (":gruut" if phonemizer() == "gruut" else ""),  # espeak keeps its old key, so cached wavs stay valid
    }[mode]
    key = hashlib.sha1((ident + "\n" + text).encode("utf-8")).hexdigest()
    out = funk_out() / "cache" / "tts" / f"{key}.wav"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.wav")
    if mode == "stub":
        _stub_wav(text, tmp)
    elif mode == "kokoro":
        _kokoro_wav(text, resolve_voice(voice).split(":", 1)[1], speed, tmp)
    else:
        with wave.open(str(tmp), "wb") as wf:
            _voice().synthesize_wav(text, wf)
    tmp.replace(out)
    return out


def audition(
    deck: CopyDeck, copy_id: str, voices: list[str], out_dir: str | Path, speed: float = 1.0
) -> list[tuple[str, Path, float]]:
    """Speak one copy line in each of ``voices`` to compare narrators before a render.

    The text is what a render would speak (the line's ``say`` form, ``pronounce`` applied). Each voice's wav is
    synthesized through the same per-voice cache as a render and copied to ``out_dir/<voice>.wav`` (":" -> "_").
    Returns (voice, wav path, seconds) per voice, in order. Never changes the copy."""
    if copy_id not in deck.lines:
        raise ValueError(f"the copy deck has no line {copy_id!r}; lines: {', '.join(deck.lines)}")
    bad = [v for v in voices if not VOICE_RE.match(v)]
    if bad:
        raise ValueError(f"not a voice: {', '.join(bad)} (use kokoro:<id>, for example {APPROVED_VOICES[0]}, or piper)")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    got = []
    for v in voices:
        dst = out / f"{v.replace(':', '_')}.wav"
        dst.write_bytes(synthesize(deck, copy_id, v, speed).read_bytes())
        got.append((v, dst, wav_duration(dst)))
    return got


def vo_ids(reel: Reel) -> list[str]:
    seen: list[str] = []
    for sh in reel.shots:
        if sh.vo and sh.vo not in seen:
            seen.append(sh.vo)
    return seen


def vo_durations(reel: Reel, deck: CopyDeck) -> dict[str, float]:
    """Seconds of speech per copy id (from the wav header)."""
    return {cid: wav_duration(synthesize(deck, cid, reel.audio.voice, reel.audio.voice_speed)) for cid in vo_ids(reel)}


# --------------------------------------------------------------------------- #
# Beat detection
# --------------------------------------------------------------------------- #
@dataclass
class BeatInfo:
    bpm: float
    beats: list[float]
    duration: float
    phase_source: str = ""  # PHASE_LOW or PHASE_FULL when beat_grid made it; empty when unknown


def decode_mono(path: str | Path, sr: int = 22050) -> np.ndarray:
    cmd = [
        require_ffmpeg(),
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sr),
        "-f",
        "s16le",
        "-",
    ]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"cannot decode {path}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return np.frombuffer(r.stdout, dtype="<i2").astype(np.float32) / 32768.0


LOW_BAND_HZ = 150.0  # kick range: the beat phase is read from the bins up to here
# A low-band envelope has a "clear pulse" when its best comb phase scores at least this many times the mean score
# over all phases at the detected tempo (a steady kick measures ~20; a steady bass drone with hi-hat leakage ~2;
# noise and silence stay near 1).
LOW_BAND_PULSE_RATIO = 4.0
# ...and the low band must hold real energy: at least this share of the spectral energy (a kick track measures
# 0.2 to 1.0; high-frequency noise bursts about 0.000003).
LOW_BAND_MIN_SHARE = 0.01
# The low-band flux peaks a little before the kick (the 1024-sample window sees the attack early): measured -7 to
# -16 ms, mean about -10 ms, on kicks at many offsets, at 22050 Hz with a 1024-sample window. The lead is a property
# of the window, so it scales with the window length in seconds (n_fft / sr): 10 ms at 22050 Hz, 5 ms at 44100 Hz.
LOW_BAND_LEAD_S = 0.010  # at the reference window below
LOW_BAND_LEAD_REF_WINDOW_S = 1024 / 22050
FIRST_BEAT_LEAD_S = 0.012  # low-band path only: a first beat this close before 0 s is the beat at 0.0, not dropped
PHASE_LOW = "low-band"
PHASE_FULL = "full-band-fallback"  # the named fallback: no clear low-band pulse -> phase from the full-band envelope


def onset_envelope(
    y: np.ndarray, sr: int, n_fft: int = 1024, hop: int = 256, max_hz: float | None = None
) -> tuple[np.ndarray, float]:
    """Spectral flux (half-wave rectified log-magnitude difference), centred frames. ``max_hz`` limits the flux to
    the bins at or below that frequency (None = full band): the low band (bins up to ``LOW_BAND_HZ``) is
    ``int(max_hz * n_fft / sr) + 1`` bins; at 44100 Hz with ``n_fft`` 1024 that is 4 bins, bin 0 (0 Hz) plus the
    bins at 43, 86 and 129 Hz - the band covers about 129 Hz."""
    if len(y) < n_fft * 2:
        return np.zeros(1, np.float32), sr / hop
    pad = n_fft // 2
    yp = np.pad(y, (pad, pad), mode="reflect")
    n = 1 + (len(yp) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    win = np.hanning(n_fft).astype(np.float32)
    mag = np.abs(np.fft.rfft(yp[idx] * win, axis=1))
    if max_hz is not None:
        mag = mag[:, : max(1, int(max_hz * n_fft / sr) + 1)]
    lm = np.log1p(20.0 * mag)
    flux = np.maximum(0.0, np.diff(lm, axis=0)).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    flux -= np.convolve(flux, np.ones(31) / 31, mode="same")  # local mean removal
    flux = np.maximum(flux, 0.0)
    m = flux.max()
    return (flux / m if m > 0 else flux).astype(np.float32), sr / hop


class NoTempoError(ValueError):
    """The audio decoded, but it is too short or silent to have a tempo."""


def estimate_tempo(env: np.ndarray, fps: float, lo: float = 70.0, hi: float = 180.0) -> float:
    """BPM from the autocorrelation of the onset envelope, refined by scoring a beat comb."""
    if len(env) < fps * 2 or env.max() <= 0:
        raise NoTempoError("audio too short or silent for tempo estimation")
    x = env - env.mean()
    n = 1 << (2 * len(x) - 1).bit_length()
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, n)) ** 2)[: len(x)]
    ac /= ac[0] + 1e-12
    lags = np.arange(int(fps * 60 / hi), int(fps * 60 / lo) + 1)
    bpms = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 1.0) ** 2)  # mild preference for ~120 BPM
    best = lags[int(np.argmax(ac[lags] * prior))]
    bpm0 = 60.0 * fps / best
    # refine: comb score over a fine BPM grid
    cands = np.linspace(bpm0 * 0.97, bpm0 * 1.03, 121)
    best_s, best_b = -1.0, bpm0
    t = np.arange(len(env))
    for b in cands:
        s, _ = _comb_score(env, t, fps, b)
        if s > best_s:
            best_s, best_b = s, float(b)
    return best_b


def _comb_profile(env: np.ndarray, t: np.ndarray, fps: float, bpm: float) -> tuple[np.ndarray, np.ndarray]:
    """Comb score for every candidate phase (frames, 0.5 frame steps) -> (phases, scores)."""
    period = 60.0 * fps / bpm
    phases = np.arange(0.0, period, 0.5)
    scores = np.empty(len(phases))
    for i, ph in enumerate(phases):
        pos = np.arange(ph, len(env) - 1, period)
        scores[i] = float(np.interp(pos, t, env).sum() / max(1, len(pos)))
    return phases, scores


def _comb_score(env: np.ndarray, t: np.ndarray, fps: float, bpm: float) -> tuple[float, float]:
    phases, scores = _comb_profile(env, t, fps, bpm)
    if not len(phases):
        return -1.0, 0.0
    i = int(np.argmax(scores))  # first maximum, as the strict ">" loop it replaces
    return float(scores[i]), float(phases[i])


def _band_share(y: np.ndarray, sr: int, max_hz: float, n_fft: int = 1024) -> float:
    """Share of the spectral energy at or below ``max_hz`` (0..1). The onset flux is log-scaled, so a track with
    nothing in the low band still shows a perfectly periodic low-band envelope (hi-hat leakage); the energy tells
    whether there is a kick at all."""
    n = len(y) // n_fft * n_fft
    if n == 0:
        return 0.0
    p = np.abs(np.fft.rfft(y[:n].reshape(-1, n_fft) * np.hanning(n_fft), axis=1)) ** 2
    total = float(p.sum())
    return float(p[:, : max(1, int(max_hz * n_fft / sr) + 1)].sum()) / total if total > 0 else 0.0


def _low_band_lead_s(sr: int, n_fft: int = 1024) -> float:
    """The low-band phase lead in seconds for a window of ``n_fft`` samples at ``sr`` Hz."""
    return LOW_BAND_LEAD_S * (n_fft / sr) / LOW_BAND_LEAD_REF_WINDOW_S


def _beat_analysis(y: np.ndarray, sr: int, low_hz: float = LOW_BAND_HZ) -> tuple[float, float, float, str]:
    """(bpm, phase in envelope frames, envelope fps, phase source). The tempo comes from the full-band envelope; the
    phase from the low band (kick, bins up to ``low_hz``), because off-beat hi-hats have the largest full-band flux.
    No clear low-band pulse (``LOW_BAND_PULSE_RATIO``: nothing at or below ``low_hz``, or no steady beat there) ->
    the full-band phase (``PHASE_FULL``)."""
    env, fps = onset_envelope(y, sr)
    bpm = estimate_tempo(env, fps)
    t = np.arange(len(env))
    low, _ = onset_envelope(y, sr, max_hz=low_hz)
    if low.max() > 0 and _band_share(y, sr, low_hz) >= LOW_BAND_MIN_SHARE:
        phases, scores = _comb_profile(low, t, fps, bpm)
        mean = float(scores.mean()) if len(scores) else 0.0
        if mean > 0 and float(scores.max()) >= LOW_BAND_PULSE_RATIO * mean:
            period = 60.0 * fps / bpm
            phase = (float(phases[int(np.argmax(scores))]) + _low_band_lead_s(sr) * fps) % period
            return bpm, phase, fps, PHASE_LOW
    _, phase = _comb_score(env, t, fps, bpm)
    return bpm, phase, fps, PHASE_FULL


def beat_grid(y: np.ndarray, sr: int) -> BeatInfo:
    bpm, phase, fps, source = _beat_analysis(y, sr)
    dur = len(y) / sr
    period = 60.0 / bpm
    beats = []
    t = phase / fps
    # low-band path: a kick at 0 s is found a few ms before or after it; the phase wraps to the end of the beat, which
    # would drop the beat at 0.0. Keep it. (beat_grid_for rebuilds the grid from beats[1], so the clamp moves nothing.)
    if source == PHASE_LOW and t + FIRST_BEAT_LEAD_S >= period:
        t -= period
    while t < dur - 1e-6:
        beats.append(round(max(t, 0.0), 4))
        t += period
    return BeatInfo(round(bpm, 2), beats, dur, source)


def detect_beats(path: str | Path) -> BeatInfo:
    return beat_grid(decode_mono(path), 22050)


_BEAT_CACHE: dict[tuple, BeatInfo] = {}


def fixed_grid(bpm: float, offset: float = 0.0, seconds: float = 600.0) -> list[float]:
    """A steady beat grid: ``offset + k * 60 / bpm`` (no detection; e.g. 110 BPM -> one beat = 0.545 s)."""
    period = 60.0 / bpm
    return [round(offset + k * period, 4) for k in range(int((seconds - offset) / period) + 1)]


def music_file(reel: Reel) -> Path | None:
    """The reel's music as an audio file. A ``*.music.json`` score is rendered with funkbox.music (once per score
    content, cached under FUNK_OUT/music)."""
    if not reel.audio.music:
        return None
    p = resolve_path(reel.audio.music, reel.base_dir)
    if not p.name.endswith(".music.json"):
        return p
    from funkbox.music.score import render as render_music

    out = (
        funk_out() / "music" / f"{p.name[: -len('.music.json')]}-{hashlib.sha256(p.read_bytes()).hexdigest()[:16]}.wav"
    )
    if not out.is_file():
        render_music(p, out)
    return out


def _score_bpm(reel: Reel) -> float | None:
    if reel.audio.music and str(reel.audio.music).endswith(".music.json"):
        p = resolve_path(reel.audio.music, reel.base_dir)
        return float(json.loads(p.read_text(encoding="utf-8-sig")).get("bpm", 100))
    return None


def beat_grid_for(reel: Reel) -> list[float] | None:
    """Beat times (seconds): ``audio.bpm`` when set (a fixed grid, music or not); otherwise the beats detected in
    the reel's music, extended over the whole reel (the music loops). None for music with no tempo when the cuts do not
    snap to beats; anything that does need the grid then says so itself."""
    if reel.audio.bpm:
        return fixed_grid(reel.audio.bpm, reel.audio.beat_offset)
    if not reel.audio.music:
        return None
    bpm = _score_bpm(reel)
    if bpm:  # a score knows its own tempo
        return fixed_grid(bpm, reel.audio.beat_offset)
    p = resolve_path(reel.audio.music, reel.base_dir)
    key = (str(p), p.stat().st_mtime_ns)
    info = _BEAT_CACHE.get(key)
    if info is None:
        try:
            info = _BEAT_CACHE[key] = detect_beats(p)
        except NoTempoError:
            if reel.audio.snap_cuts_to_beats:
                raise
            return None
    period = 60.0 / info.bpm
    # loop the grid: music repeats from its start; keep a steady period across the loop point
    last = max(info.duration, 1.0) * 6
    n = int(last / period) + 1
    first = info.beats[0] if info.beats else 0.0
    # the low-band path may have clamped a beat a few ms before 0 to 0.0; the full-band grid is returned unchanged
    if info.phase_source == PHASE_LOW and len(info.beats) > 1 and first == 0.0:
        first = info.beats[1] - period
    return [round(max(first + k * period, 0.0), 4) for k in range(n)]


# --------------------------------------------------------------------------- #
# Mix
# --------------------------------------------------------------------------- #
def _duck_expr(intervals: list[tuple[float, float]], duck_db: float) -> str | None:
    if not intervals or duck_db >= 0:
        return None
    g = 10 ** (duck_db / 20.0)
    r = DUCK_RAMP
    terms = [f"clip(min((t-{a - r:.4f})/{r},({b + r:.4f}-t)/{r}),0,1)" for a, b in intervals]
    m = terms[0]
    for t in terms[1:]:
        m = f"max({m},{t})"
    return f"1-{1 - g:.5f}*{m}"


def mix_graph(
    plan, music: Path | None, clips: list[tuple[Path, float]], total: float, loudnorm: str | None
) -> tuple[list[str], str]:
    """Return (ffmpeg input args, filtergraph). ``clips`` = [(wav, start_seconds)]."""
    reel = plan.reel
    a = reel.audio
    args: list[str] = []
    parts: list[str] = []
    labels: list[str] = []
    n = 0
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    intervals = [(s, s + wav_duration(p)) for p, s in clips]
    if music is not None:
        args += ["-stream_loop", "-1", "-i", str(music)]
        duck = _duck_expr(intervals, a.duck_db) if a.voiceover else None
        chain = f"[{n}:a]{fmt},volume={a.music_gain_db}dB,atrim=0:{total:.4f},asetpts=PTS-STARTPTS"
        if duck:
            chain += f",volume='{duck}':eval=frame"
        parts.append(chain + "[mus]")
        labels.append("[mus]")
        n += 1
    for k, (p, start) in enumerate(clips):
        args += ["-i", str(p)]
        ms = int(round(start * 1000))
        parts.append(f"[{n}:a]{fmt},adelay={ms}|{ms},asetpts=PTS-STARTPTS[v{k}]")
        labels.append(f"[v{k}]")
        n += 1
    if len(labels) == 1:
        parts.append(f"{labels[0]}anull[mix]")
    else:
        parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest[mix]")
    tail = f"[mix]apad=whole_dur={total:.4f},atrim=0:{total:.4f}"
    ec = plan.spans[-1] if plan.spans and plan.spans[-1].kind == "end" else None
    if ec is not None and reel.end_card and reel.end_card.audio == "silence":
        s = ec.start
        tail += f",afade=t=out:st={max(0.0, s - END_FADE):.4f}:d={END_FADE},volume=0:enable='gte(t,{s:.4f})'"
    if loudnorm:
        tail += "," + loudnorm
    tail += ",aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo[out]"
    parts.append(tail)
    return args, ";\n".join(parts)


def _run_graph(args: list[str], graph: str, out: list[str], work: Path) -> str:
    script = work / "mix.filtergraph"
    script.write_text(graph, encoding="utf-8")
    cmd = [
        require_ffmpeg(),
        "-y",
        "-hide_banner",
        "-nostats",
        *args,
        *filter_script_args(script),
        "-map",
        "[out]",
        *out,
    ]
    r = subprocess.run(cmd, capture_output=True)
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode != 0:
        raise RuntimeError(f"audio mix failed: {err.strip()[-600:]}")
    return err


def build_mix(plan, out_dir: Path, name: str) -> Path | None:
    """Mix music + VO into ``<out_dir>/<name>.mix.wav`` (48 kHz stereo). None if the reel has no audio."""
    reel, deck, spans = plan.reel, plan.deck, plan.spans
    a = reel.audio
    music = music_file(reel)
    clips: list[tuple[Path, float]] = []
    if a.voiceover:
        for sp in spans:
            if sp.kind == "shot" and sp.vo_id and sp.vo_start is not None:
                clips.append((synthesize(deck, sp.vo_id, a.voice, a.voice_speed), sp.vo_start))
    if music is None and not clips:
        return None
    total = spans[-1].end
    work = out_dir / f".{name}.audio"
    work.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}.mix.wav"
    target = a.loudness_lufs
    # A: how loud is the raw mix?
    args, g = mix_graph(plan, music, clips, total, f"loudnorm=I={target}:TP={TARGET_TP}:LRA=50:print_format=json")
    meas = _loudnorm_json(_run_graph(args, g, ["-f", "null", "-"], work))
    # B: a loud VO over a quiet bed has a large peak-to-loudness ratio, so a plain gain to the target
    # would clip (and loudnorm would then fall back to dynamic mode and miss the target). Apply the
    # gain first and catch the peaks with a limiter; re-measure and trim the gain until the limited
    # mix sits on the target, then let loudnorm finish linearly.
    gain = target - float(meas["input_i"])
    for _ in range(4):
        pre = f"volume={gain:.3f}dB,alimiter=limit={LIMITER_CEIL}:attack=5:release=50:level=false"
        args, g = mix_graph(
            plan, music, clips, total, pre + f",loudnorm=I={target}:TP={TARGET_TP}:LRA=50:print_format=json"
        )
        meas = _loudnorm_json(_run_graph(args, g, ["-f", "null", "-"], work))
        err = target - float(meas["input_i"])
        if abs(err) < 0.1:
            break
        gain += err
    lra = min(50.0, max(11.0, math.ceil(float(meas["input_lra"]) + 1.0)))
    ln = (
        f"loudnorm=I={target}:TP={TARGET_TP}:LRA={lra:g}:measured_I={float(meas['input_i'])}:"
        f"measured_TP={float(meas['input_tp'])}:measured_LRA={float(meas['input_lra'])}:"
        f"measured_thresh={float(meas['input_thresh'])}:offset={float(meas['target_offset'])}:linear=true"
    )
    args, g = mix_graph(plan, music, clips, total, pre + "," + ln)
    _run_graph(args, g, ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(out)], work)
    return out


def _loudnorm_json(stderr: str) -> dict:
    m = re.findall(r"\{[^{}]*\}", stderr)
    if not m:
        raise RuntimeError("loudnorm produced no measurement (is the mix silent?)")
    d = json.loads(m[-1])
    if str(d.get("input_i", "")).strip("-") in ("inf", ""):
        raise RuntimeError("cannot measure loudness of a silent mix")
    return d


def _expected_spoken(deck: CopyDeck, line) -> str:
    """The spoken text the deck declares: the ``say`` field if the line has one, else its text with newlines as spaces;
    then each ``pronounce`` word, longest first, where it stands as a whole word.

    Worked out here, not by ``CopyDeck.say``, so that a bug in ``say`` makes the audit fail instead of agreeing with it.
    """
    out = line.say if line.say is not None else re.sub(r"\s*\n\s*", " ", line.text)
    for word in sorted(deck.pronounce, key=len, reverse=True):
        pat = r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])"
        out = re.sub(pat, lambda _m, w=word: deck.pronounce[w], out)
    return out


def voice_audit_entries(deck: CopyDeck, spans, fps: int) -> list[dict]:
    """One audit entry per spoken line: the text sent to the voice and the frames it plays over.

    The spoken text is ``deck.say`` (the ``say`` override or the caption text, newlines to spaces, pronunciations
    applied). It differs from the caption text only where the deck declares it: a ``say`` override, or a
    ``pronounce`` word that occurs in the line. Any other difference, or empty spoken text, sets ``text_exact`` to false,
    and the audit fails.
    """
    out: list[dict] = []
    for sp in spans:
        if sp.kind != "shot" or not sp.vo_id or sp.vo_start is None:
            continue
        cid = sp.vo_id
        line = deck.lines[cid]
        spoken = deck.say(cid)
        expected = _expected_spoken(deck, line)
        first = round(sp.vo_start * fps)
        last = round((sp.vo_start + (sp.vo_dur or 0.0)) * fps) - 1
        out.append(
            {
                "kind": "voiceover",
                "shot": sp.id,
                "slot": "voiceover",
                "instance": cid,
                "copy_id": cid,
                "text": spoken,
                "deck_text": line.text,
                "say_declared": line.say is not None,
                "pronounce_declared": bool(deck.pronounce),
                "text_exact": bool(spoken.strip()) and spoken == expected,
                "first_frame": first,
                "last_frame": last,
                "complete_frame": last,
                "frames": [first, last],
            }
        )
    return out
