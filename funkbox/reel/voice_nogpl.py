"""Kokoro voice without the GPL text-to-phoneme step (opt in: ``FUNK_PHONEMIZER=gruut``).

The default path (kokoro-onnx) reaches phonemizer and espeak-ng, which are GPL-3.0. This module runs the same
Kokoro-82M ONNX model directly on onnxruntime and gets its phonemes from gruut (MIT), mapped onto Kokoro's
phoneme set. Nothing here imports kokoro_onnx, phonemizer or espeakng_loader. It offers the two calls that
``audio._kokoro_wav`` uses (``create`` and ``get_voices``), so the rest of the voice code does not change.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

SAMPLE_RATE = 24000
MAX_TOKENS = 510  # the model's limit, same as kokoro-onnx

#: Kokoro-82M's phoneme vocabulary (hexgrad/Kokoro-82M config.json, Apache-2.0; same table kokoro-onnx ships)
VOCAB: dict[str, int] = json.loads((Path(__file__).with_name("kokoro_vocab.json")).read_text(encoding="utf-8"))

#: gruut IPA -> Kokoro phonemes: Kokoro writes each diphthong and affricate as one symbol
_IPA = (
    ("oʊ", "O"),
    ("eɪ", "A"),
    ("aɪ", "I"),
    ("aʊ", "W"),
    ("ɔɪ", "Y"),
    ("d͡ʒ", "ʤ"),
    ("dʒ", "ʤ"),
    ("t͡ʃ", "ʧ"),
    ("tʃ", "ʧ"),
    ("g", "ɡ"),  # ASCII g -> IPA script g
)


def phonemize(text: str, lang: str = "en-us") -> str:
    """Kokoro phonemes for ``text`` (gruut: lexicon, then its trained pronouncer for unknown words such as names)."""
    import gruut

    words = []
    for sent in gruut.sentences(text, lang=lang):
        for w in sent:
            if w.is_break:
                if w.text in VOCAB:  # keep the written . , ! ? so the model pauses and falls
                    words.append(w.text)
            elif w.phonemes:
                p = "".join(w.phonemes)
                for src, dst in _IPA:
                    p = p.replace(src, dst)
                words.append(p)
    out = ""
    for w in words:
        out += w if (not out or w in ".,!?;:") else " " + w
    return "".join(c for c in out if c in VOCAB).strip()


def _chunks(phonemes: str, limit: int = MAX_TOKENS) -> list[str]:
    """Pieces of at most ``limit`` phonemes, cut at the last space before the limit."""
    out = []
    while len(phonemes) > limit:
        cut = phonemes.rfind(" ", 0, limit) + 1 or limit
        out.append(phonemes[:cut].strip())
        phonemes = phonemes[cut:]
    return out + ([phonemes.strip()] if phonemes.strip() else [])


class NoGplKokoro:
    """The part of ``kokoro_onnx.Kokoro`` that funkbox uses, on onnxruntime and gruut only."""

    def __init__(self, model_path: str, voices_path: str):
        import onnxruntime as rt

        self.sess = rt.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.voices = np.load(voices_path)

    def get_voices(self) -> list[str]:
        return sorted(self.voices.keys())

    def create(self, text: str, voice: str, speed: float = 1.0, lang: str = "en-us") -> tuple[np.ndarray, int]:
        if not 0.5 <= speed <= 2.0:
            raise ValueError(f"Speed should be between 0.5 and 2.0, got {speed}")
        style = self.voices[voice]
        parts = []
        for piece in _chunks(phonemize(text, lang)):
            tokens = [VOCAB[c] for c in piece]
            feed = {
                "tokens": np.array([[0, *tokens, 0]], dtype=np.int64),
                "style": np.asarray(style[len(tokens) - 1], dtype=np.float32),  # one style row per phoneme count
                "speed": np.array([speed], dtype=np.float32),
            }
            parts.append(np.asarray(self.sess.run(None, feed)[0]).ravel())
        if not parts:
            raise ValueError("nothing to say: the text produced no phonemes")
        return np.concatenate(parts), SAMPLE_RATE
