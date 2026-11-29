# Spike: Kokoro voice without a GPL package (E3, engine side)

Status: spike on `feature/voice-no-gpl-spike`, draft PR. Builds on `voice-no-gpl.md` (option A/B). Not a legal conclusion: legal decides
whether this is enough (decision D7 stays open). The default voice path is unchanged.

## Result

A non-GPL path works. `FUNK_PHONEMIZER=gruut` runs the Kokoro-82M ONNX model directly on onnxruntime (`funkbox/reel/voice_nogpl.py`) and takes
phonemes from gruut (MIT). It does not import kokoro-onnx, phonemizer, espeakng-loader or piper. Install with
`pip install -r requirements-reel-nogpl.txt`; the model files still come from `funkbox reel setup-models`. Default stays `espeak`.

kokoro-onnx 0.6.1 cannot be used as is: `tokenizer.py` imports espeakng_loader and phonemizer at module level and loads the espeak-ng library even
with `is_phonemes=True` (also found in `voice-no-gpl.md`). So the runner replaces kokoro-onnx; it needs only `tokens`, `style`, `speed` and
the vocabulary (`kokoro_vocab.json`, identical to hexgrad/Kokoro-82M `config.json`, Apache-2.0; checked against revision f3ff357).

## Candidates (metadata read from the wheels and sdists, not from memory)

| Candidate | Licence (own metadata / LICENSE file) | Works without espeak-ng | Quality note |
|---|---|---|---|
| gruut 2.4.0 + gruut-lang-en 2.0.1 | MIT (LICENSE read in sdist; gruut-lang-en wheel has only the MIT classifier, no LICENSE file) | Yes, used here. IPA mapped to Kokoro symbols (oʊ to O, eɪ to A, dʒ to ʤ ...) | Unknown words (names) get a trained pronouncer. Whisper-base transcripts matched the espeak path on 4 of 4 test lines. Not tuned to Kokoro's training phonemes; en-gb voices pass `en-gb` to gruut; only one en-gb line was checked, by ASR |
| misaki 0.7.4 (Kokoro author's G2P) | Apache-2.0 (LICENSE read). Its `en` extra lists `phonemizer` (GPL), so install without the extra; `misaki/en.py` itself imports only num2words, spacy, numpy | Yes with `fallback=None`, but: unknown words crash (`TypeError`, `phonemes` is None) or become the unknown mark and are dropped | Brand names were silently left out of the audio (Funkbox, Weimark, Kesher). Needs spaCy plus `en_core_web_sm` (a GitHub release download, not PyPI). Needs a fallback to be usable for ads |
| g2p-en 2.1.0 | Apache-2.0, but it requires `Distance` 0.1.3, classifier GPL | Phonemes are ARPAbet, needs a mapping | Rejected: pulls a GPL package |
| phonemizer 3.6.0, phonemizer-fork 3.3.2 | GPL-3.0-or-later (METADATA) | No, they call espeak-ng | Rejected: this is the problem |
| espeakng-loader 0.2.4 | no licence in METADATA; ships espeak-ng (GPL-3.0 upstream) | No | Rejected |
| cmudict (PyPI) 1.1.3 | GPL-3.0-or-later (METADATA) | Dictionary only, no unknown words | Rejected |
| piper-tts 1.8.0 | GPL-3.0-or-later | No, bundles espeak-ng | Not a Kokoro option; still a GPL fallback voice |

## Quality evidence (small, not a listening test)

Four lines rendered with the default path and with gruut, then transcribed with faster-whisper base (int8): the transcripts were identical for
both (the same ASR misspelling of "Weimark" appears on both). With misaki and a
placeholder fallback, three of the four lines lost a brand name. A person should still listen before this is used for ads.

## Licence check

`tests/reel/test_voice_nogpl.py::test_optin_path_installs_no_gpl_package` walks the installed requirement tree of gruut, onnxruntime and numpy and
fails on any GPL or AGPL licence, on a package with no licence data, or on kokoro-onnx, phonemizer, espeakng-loader, piper-tts, g2p-en or Distance.
The same walk on kokoro-onnx flags phonemizer as GPL and espeakng-loader as having no licence data. One weak-copyleft package remains:
`num2words` 0.5.14 (LGPL-2.1, pulled in by gruut). It is not GPL, but legal should see it; the test allows it by name only.

## Not done

- No CI change: the CI image installs neither the opt-in packages nor the 350 MB Kokoro model, so the render and licence tests skip there.
- `pyproject.toml` and `uv.lock` are untouched (no `reel-nogpl` extra), to keep the lock stable until the route is approved.
- `THIRD_PARTY_NOTICES.md` is not updated. The ffmpeg binary used for mixing is outside this check.
- No listening test, no en-gb quality check beyond one ASR line, no other voices than af_heart, am_michael, bm_george tried.
- The hosted worker is not touched (other repo). Whether the hosted lock uses this path is a decision for the owner and legal.
