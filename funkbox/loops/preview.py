"""The moving preview of a loop (``funkbox loop render --preview``, ``loop_render(preview=True)``): 2 seconds at 12 fps
with the short side at 448 px, to judge motion and timing cheaply before the real render. It is never the final render:
its files get a ``-preview`` suffix and its JSON sidecar records ``"preview": true``."""

from __future__ import annotations

PREVIEW_SECONDS = 2.0
PREVIEW_FPS = 12
PREVIEW_SHORT_SIDE = 448
PREVIEW_SUFFIX = "-preview"


def preview_size(width: int, height: int) -> tuple[int, int]:
    """Size with the short side at 448 px and the aspect of width:height kept (both sides even, for the encoder)."""
    short, long_ = min(width, height), max(width, height)
    other = max(2, round(PREVIEW_SHORT_SIDE * long_ / short / 2) * 2)
    return (PREVIEW_SHORT_SIDE, other) if width <= height else (other, PREVIEW_SHORT_SIDE)


def preview_name(name: str) -> str:
    return name if name.endswith(PREVIEW_SUFFIX) else name + PREVIEW_SUFFIX


def apply_preview(rec) -> None:
    """Shrink ``rec.settings`` to the preview's size, length and frame rate (in place). A recipe with audio is
    refused: the preview is silent and 2 s long, so a track or an audio loop cannot be cut to it."""
    st = rec.settings
    if st.audio or st.audio_loop:
        raise ValueError("preview is silent and 2 s long: drop the audio (and audio_loop) to preview this loop")
    st.width, st.height = preview_size(st.width, st.height)
    st.seconds, st.fps = PREVIEW_SECONDS, PREVIEW_FPS
