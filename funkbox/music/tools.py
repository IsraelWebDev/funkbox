"""MCP tool of the ``music`` area: scores rendered with General MIDI SoundFont instruments."""

from __future__ import annotations

from funkbox.mcp_util import safe


@safe
def music_render(score: dict | str, name: str = "music") -> str:
    """Render a music score (JSON object or a .music.json path) to <out>/music/<name>.wav (48 kHz stereo) with real
    sampled General MIDI instruments (GeneralUser GS, downloaded once; "soundfont": "builtin" needs nothing).
    score = {bpm, meter, key, scale (major, minor, harmonic-minor, freygish, misheberach, dorian, ...), bars, swing,
    reverb, tracks: [{name, program (GM 0..127), octave, velocity, pan, gain_db, notes: "^1/8 ^2 ^3 | [D3 F#3 A3]/2 r/4"},
    {drums: true, pattern: {kick: "x...x...", snare: "....x...", hat: "x.x.x.x."}}]}. Notes are pitches (D4, Bb2),
    scale degrees (^1..^7, ' up and , down an octave), chords [..], r rests, ~ holds; /4 quarter, /8 eighth, . dots,
    ! accent, ? soft. A reel can use the .music.json directly as audio.music (its beat grid follows the bpm)."""
    from funkbox.music.score import out_path, render

    m = render(score, out_path(name))
    return m.text() + f"\nwav: {m.path}"


TOOLS = [music_render]


def register(server) -> None:
    for fn in TOOLS:
        server.tool(name=fn.__name__)(fn)
