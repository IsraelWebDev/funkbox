# Third-party notices

funkbox itself is MIT licensed. It bundles, downloads or invites you to install the following. "Bundled" means the
file is in this repository; "downloaded" means fetched on request; "optional" means not needed for the core.

| component | licence | how it is used |
|---|---|---|
| ashima/webgl-noise (simplex noise GLSL) | MIT | bundled, vendored in `funkbox/gl/noise.glsl` |
| Oswald (font) | SIL OFL 1.1 | bundled in `fonts/`, licence file `fonts/OFL-oswald.txt` |
| DM Serif Display (font) | SIL OFL 1.1 | bundled in `fonts/`, licence file `fonts/OFL-dmserifdisplay.txt` |
| Rubik Bold (font; Latin, Hebrew, Cyrillic; the default fallback) | SIL OFL 1.1 | bundled in `fonts/` (the 700 weight of the variable font), licence file `fonts/OFL-rubik.txt` |
| Fonts fetched by name (`"Rubik:800"`) | each font's own: SIL OFL 1.1, Apache 2.0 or Ubuntu Font Licence (only those Google Fonts folders are used) | downloaded on first use into `FUNK_HOME/fonts-cache/`, with the licence file next to each font |
| Depth-Anything-V2-Small (ONNX) | Apache-2.0 | downloaded by `funkbox reel setup-models` into `models/` |
| Piper voice `en_US-ljspeech-medium` | public-domain training data (LJ Speech); model released under MIT | downloaded by `funkbox reel setup-models` into `models/` |
| Kokoro-82M v1.0 (ONNX) and its voice pack | Apache-2.0 | the default voice, downloaded by `funkbox reel setup-models` into `models/` (hash-checked) |
| LaMa (ONNX) | Apache-2.0 | the inpaint model, downloaded by `funkbox reel setup-models` into `models/` (hash-checked) |
| rife-ncnn-vulkan (RIFE) | MIT | optional in-between frames for video; the user installs the program, funkbox runs it as a separate process. Training data: see the note below |
| EDSR-base x2 (ONNX) | Apache-2.0 (the export has no card; its weights are identical to `eugenesiow/edsr-base`) | the upscale model, downloaded by `funkbox reel setup-models` into `models/` (hash-checked); FastSD downloads the same file for itself. Training data: see the note below |
| MobileSAM (ONNX) | MIT | the click-to-mask model, downloaded by `funkbox reel setup-models` into `models/` (hash-checked) |
| U-2-Net-P (u2netp, ONNX) | Apache-2.0 (the model card of the rembg copy says so; the upstream weight licence was not re-verified from the primary source) | the opt-in neural cut-out, downloaded by `funkbox reel setup-models` into `models/` (hash-checked). Not rembg's default bria-rmbg model, which needs a paid commercial agreement |
| faster-whisper | MIT (optional, `requirements-transcribe.txt`) | runs Whisper speech models locally; the model files download from Hugging Face on first use |
| Whisper models (OpenAI) | MIT | the speech models used by faster-whisper; not bundled |
| PyAV (`av`) | BSD-3-Clause (optional, `requirements-transcribe.txt`) | decodes the audio for faster-whisper |
| kokoro-onnx | MIT (it uses phonemizer and espeak-ng, GPL-3.0) | optional Python package (`requirements-reel.txt`), installed on request, not bundled |
| piper-tts | GPL-3.0 | optional Python package (`requirements-reel.txt`), installed on request, not bundled |
| FastSD CPU | MIT | optional, cloned by `install.py --with fastsd` into `vendor/` |
| SD-Turbo (`rupeshs/sd-turbo-openvino`) | Stability AI Community License | the default FastSD model, downloaded by FastSD on first use; see the note below |
| gimp-mcp | GPL-3.0 | optional, cloned by `install.py --with gimp` into `vendor/` |
| GIMP | GPL-3.0 | installed by you; funkbox never installs it |
| GeneralUser GS (General MIDI SoundFont) | GeneralUser GS License v2.0: free use in music, private or commercial, and in software | downloaded on first `music_render` from its GitHub repository into `FUNK_HOME/soundfonts/`, with its licence file; not bundled |
| HarfBuzz via uharfbuzz | MIT (HarfBuzz) / Apache-2.0 (uharfbuzz) | Python package from PyPI: text shaping for outlines (SVG/PDF export, typography) |
| fontTools | MIT | Python package from PyPI: font names, glyph checks, outlines |
| skia-pathops | BSD-3-Clause | Python package from PyPI: merges lettering outlines |
| ReportLab | BSD | Python package from PyPI: PDF export |

Python dependencies (numpy, Pillow, imageio-ffmpeg, mcp, moderngl, fonttools, uharfbuzz, reportlab, onnxruntime) are installed from PyPI under their
own licences; imageio-ffmpeg downloads an ffmpeg binary (LGPL/GPL builds, see imageio-ffmpeg).
Because the GPL components are neither bundled nor linked into funkbox, funkbox stays MIT; if you redistribute a
build that includes them, their licences apply to that distribution.

**Training data.** funkbox goes by the licence of a model's own weights and code. The pictures a model was trained on
can carry other terms, which the model's licence does not settle: LaMa was trained on Places2, which has its own
terms, EDSR on DIV2K, which its site limits to academic research, and RIFE on Vimeo-90K, made from clips published on
Vimeo. Check them if that matters for your use.

**SD-Turbo / Stability AI Community License.** Images made with FastSD's default model (SD-Turbo) fall under the
Stability AI Community License: commercial use is free for individuals and organisations under US$1M in annual
revenue, and Stability AI asks commercial users to register with them (https://stability.ai/community-license-agreement).
Above that revenue you need a separate licence from Stability AI. funkbox does not bundle the model.

**Stock photos (`image_find`).** funkbox searches Pexels and Unsplash only when you set the free API key for each
(`PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY`, `PIXABAY_API_KEY`). It downloads the picture you pick, saves it to `inputs/` and writes a credit
record beside it. Each service's own terms apply to the photo: Pexels Licence (https://www.pexels.com/license/) and
Unsplash Licence (https://unsplash.com/license), and the Pixabay Content Licence (https://pixabay.com/service/license-summary/). A photo of an identifiable person can still need a release from that
person for advertising; funkbox records `release_status` but cannot verify a release. Check the current terms of each
service before you publish or sell a picture. Keys are read from your environment only and are never written to a file.
