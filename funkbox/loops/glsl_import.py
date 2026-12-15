"""``funkbox loop import-glsl``: turn one numbered study from a WebGL2 shader collection into a funkbox loop shader.

The studies this targets are single files with their own ``void main()``, the uniforms ``uResolution`` and
``uTime`` and an ``out vec4`` colour (for example gokayfem/glsl-studies, MIT). The rewrite only changes what funkbox
must provide itself: the version line and precision lines go, the uniforms funkbox declares are defined as macros of
its loop clock (``uTime = iLoop * period``, so one loop is one cycle of the study), the colour output is ``fragColor``,
and ``main`` becomes ``study_main`` with a ``mainImage`` that calls it. Everything else is the study's own code. The
result is compiled and loop-checked by the caller, as ``write-shader`` does.

Library modules (no ``main``) and Shadertoy files (``mainImage``) are refused with the reason, not rewritten.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# uniforms funkbox provides (or that the rewrite replaces with macros of its own clock)
_FUNKBOX_NAMES = {
    "iResolution",
    "iChannel0",
    "iChannel1",
    "iChannel2",
    "iChannel3",
    "iFrame",
    "iTime",
    "uResolution",
    "uTime",
}


class NotAStudy(ValueError):
    """The file is not a self-contained study this importer can rewrite; the message says why."""


@dataclass
class Imported:
    text: str
    notes: list[str] = field(default_factory=list)


def _split_uniforms(s: str) -> str:
    def repl(m: re.Match) -> str:
        ty, names = m.group(1), [x.strip() for x in m.group(2).split(",")]
        keep = [x for x in names if x and x not in _FUNKBOX_NAMES]
        return f"uniform {ty} {', '.join(keep)};\n" if keep else ""

    return re.sub(r"^\s*uniform\s+(float|int|vec2|vec3|vec4)\s+([\w\s,]+);[^\n]*\n", repl, s, flags=re.M)


def rewrite(src: str, *, source: str, period: float, licence: str = "") -> Imported:
    """The funkbox shader for one study. ``source`` names the file in the header comment; ``period`` is the
    study's own time cycle in seconds (its ``uTime`` runs 0 to ``period`` over one loop); ``licence`` is the
    copyright line of the upstream licence, quoted in the header."""
    if not (period > 0 and period < 600):
        raise NotAStudy(f"period must be between 0 and 600 seconds, got {period}")
    if re.search(r"\bvoid\s+mainImage\s*\(", src):
        raise NotAStudy("it has a mainImage: Shadertoy-style files are not imported yet (numbered studies are)")
    if not re.search(r"\bvoid\s+main\s*\(\s*(void)?\s*\)", src):
        raise NotAStudy("it has no void main(): a library module, not a study; import the study that includes it")
    if re.search(r"^\s*#\s*include", src, flags=re.M):
        raise NotAStudy("it uses #include; inline the included code first")

    notes: list[str] = []
    s = re.sub(r"^\s*#\s*version.*\n", "", src, flags=re.M)
    if s != src:
        notes.append("removed the #version line")
    s2 = re.sub(r"^\s*precision\s+\w+\s+\w+\s*;\s*\n", "", s, flags=re.M)
    if s2 != s:
        notes.append("removed precision lines")
    s = _split_uniforms(s2)
    s = re.sub(r"^\s*const\s+float\s+(PI|TAU)\s*=[^;]*;[^\n]*\n", "", s, flags=re.M)

    outm = re.search(r"^\s*out\s+(?:highp\s+|mediump\s+)?vec4\s+(\w+)\s*;[^\n]*\n", s, flags=re.M)
    outname = outm.group(1) if outm else "fragColor"
    if outm:
        s = s.replace(outm.group(0), "", 1)
    s = re.sub(r"\bvoid\s+main\s*\(\s*(void)?\s*\)", "void study_main()", s, count=1)

    head = [
        f"// Imported from gokayfem/glsl-studies ({licence or 'MIT'}): {source}",
        "// Licence and third-party notices: shaders/licenses/glsl-studies/",
        f"// Rewritten for funkbox: uTime = iLoop * {period:g} (one loop is one {period:g} s cycle of the study);",
        "// the version and precision lines are removed and main is study_main, called from mainImage.",
        "#define uResolution iResolution.xy",
        f"#define uTime (iLoop * {period:g})",
        f"#define iTime (iLoop * {period:g})",
    ]
    if outname != "fragColor":
        head.append(f"#define {outname} fragColor")
    tail = "\nvoid mainImage(out vec4 c, in vec2 fc) { study_main(); c = fragColor; }\n"
    notes.append(f"uTime = iLoop * {period:g}")
    unset = sorted(
        {
            n.strip()
            for m in re.findall(r"^\s*uniform\s+\w+\s+([\w,\s]+);", s, flags=re.M)
            for n in m.split(",")
            if n.strip()
        }
    )
    if unset:
        notes.append("uniforms left unset (zero): " + ", ".join(unset))
    return Imported("\n".join(head) + "\n" + s + tail, notes)
