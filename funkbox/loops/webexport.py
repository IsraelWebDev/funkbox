"""``funkbox loop export-html``: a shader loop as one self-contained web page that plays it live with WebGL2.

The page carries the same GLSL (funkbox's prelude, noise and the layer's source), the resolved ``@param`` values,
the palette and the loop length, and drives ``iPhase`` from the clock, so it repeats every ``settings.seconds``
exactly like the rendered MP4, at whatever size the page is shown. Only what can be reproduced faithfully is
exported: one shader layer (normal blend, full opacity, no mask, bevel or image channels), no post passes, no
text, no audio and no beat grid. Anything else is refused with the reason (``drop_post`` leaves post passes out
on purpose).
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from funkbox.gl.recipe import PALETTES, Recipe2, resolve_recipe
from funkbox.gl.shader import _GLUE, _NATIVE_WRAP, _NOISE, _PRELUDE, _TOY_WRAP, ShaderSource, hex_to_rgb

#: WebGL2 speaks GLSL ES 3.00; funkbox's desktop GLSL 3.30 needs only a different header.
ES_HEADER = "#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2D;\n"


def unsupported(rec: Recipe2, *, drop_post: bool = False) -> list[str]:
    """What in ``rec`` the web page could not reproduce (empty: it can be exported)."""
    out: list[str] = []
    shaders = [lay for lay in rec.layers if lay.type == "shader"]
    if len(rec.layers) != 1 or len(shaders) != 1:
        out.append(f"the page plays one shader layer; this recipe has {len(rec.layers)} layer(s)")
    for lay in shaders[:1]:
        if lay.blend != "normal" or float(lay.opacity) != 1.0:
            out.append("the layer must use blend normal at opacity 1")
        if lay.mask is not None or lay.bevel is not None:
            out.append("masks and bevels are not exported")
        if lay.channels:
            out.append("image channels (iChannel1..3) are not exported")
    if rec.post and not drop_post:
        names = ", ".join(p.name for p in rec.post)
        out.append(f"post passes are not exported ({names}); drop_post / --drop-post leaves them out")
    if rec.text is not None and rec.text.text:
        out.append("loop text is not exported")
    if rec.settings.audio:
        out.append("audio-driven loops are not exported")
    if rec.settings.beats:
        out.append("a beat grid (settings.beats) is not exported")
    return out


def shader_es(source: str) -> str:
    """funkbox's assembled fragment shader for ``source``, as GLSL ES 3.00 for WebGL2."""
    sh = ShaderSource(source)
    src = source if source.endswith("\n") else source + "\n"
    wrap = _TOY_WRAP if sh.style == "shadertoy" else _NATIVE_WRAP
    return ES_HEADER + _PRELUDE.rstrip("\n") + "\n" + _NOISE.rstrip("\n") + "\n" + _GLUE + src + wrap


def _uniforms(rec: Recipe2) -> dict:
    """The constant uniform values: palette, cycles, seed, frames and the layer's resolved params."""
    lay = rec.layers[0]
    a, b, c, d = (list(map(float, q)) for q in PALETTES[lay.extra.get("palette", rec.palette)])
    params = {}
    for p in ShaderSource(lay.source or "").params:
        v = (lay.params or {}).get(p.name, p.default)
        if p.type == "color":
            params[p.name] = {"type": "vec3", "value": list(hex_to_rgb(str(v)))}
        elif p.type == "int":
            params[p.name] = {"type": "int", "value": int(v)}
        else:
            params[p.name] = {"type": "float", "value": float(v)}
    return {
        "u_pal_a": a,
        "u_pal_b": b,
        "u_pal_c": c,
        "u_pal_d": d,
        "u_pal_cycles": int(lay.extra.get("cycles", rec.cycles)),
        "iSeed": float(rec.settings.seed),
        "u_frames": int(rec.settings.frames),
        "drawings": rec.settings.drawings if rec.settings.drawings < rec.settings.frames else 0,
        "params": params,
    }


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="funkbox loop export-html">
<title>__TITLE__</title>
<style>
  html, body { margin: 0; height: 100%; background: #000; }
  canvas { display: block; width: 100%; height: 100%; }
  #err { position: fixed; inset: auto 0 0 0; margin: 0; padding: 8px; color: #fff; background: #a00;
         font: 13px monospace; white-space: pre-wrap; display: none; }
</style>
</head>
<body>
<canvas id="loop"></canvas>
<pre id="err"></pre>
<script id="frag" type="x-shader/x-fragment">__FRAG__</script>
<script>
// Made by funkbox loop export-html: one seamless loop of __SECONDS__ s, played live.
const LOOP = __LOOP__;
(function () {
  const canvas = document.getElementById("loop");
  const fail = (msg) => { const e = document.getElementById("err"); e.textContent = msg; e.style.display = "block"; };
  const gl = canvas.getContext("webgl2", { antialias: false, preserveDrawingBuffer: true });
  if (!gl) { fail("This browser has no WebGL2."); return; }
  const compile = (type, src) => {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  };
  const prog = gl.createProgram();
  try {
    gl.attachShader(prog, compile(gl.VERTEX_SHADER,
      "#version 300 es\\nin vec2 p;\\nvoid main() { gl_Position = vec4(p, 0.0, 1.0); }\\n"));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, document.getElementById("frag").textContent.trim() + "\\n"));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  } catch (e) { fail("Shader error: " + e.message); window.funkboxLoop = { ok: false, error: String(e.message) }; return; }
  gl.useProgram(prog);
  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, "p");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U = (n) => gl.getUniformLocation(prog, n);
  const u = LOOP.uniforms;
  gl.uniform3fv(U("u_pal_a"), u.u_pal_a); gl.uniform3fv(U("u_pal_b"), u.u_pal_b);
  gl.uniform3fv(U("u_pal_c"), u.u_pal_c); gl.uniform3fv(U("u_pal_d"), u.u_pal_d);
  gl.uniform1i(U("u_pal_cycles"), u.u_pal_cycles); gl.uniform1f(U("iSeed"), u.iSeed);
  gl.uniform1i(U("u_frames"), u.u_frames);
  gl.uniform4f(U("iAudio"), 0, 0, 0, 0); gl.uniform4f(U("iBeat"), 0, 0, 0, 0);
  for (const [name, p] of Object.entries(u.params)) {
    if (p.type === "int") gl.uniform1i(U(name), p.value);
    else if (p.type === "vec3") gl.uniform3fv(U(name), p.value);
    else gl.uniform1f(U(name), p.value);
  }
  // black 1x1 textures so unused samplers are complete
  for (let i = 0; i < 4; i++) {
    gl.activeTexture(gl.TEXTURE0 + i);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([0, 0, 0, 255]));
    gl.uniform1i(U("iChannel" + i), i);
  }
  const resize = () => {
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.round(canvas.clientWidth * dpr)), h = Math.max(1, Math.round(canvas.clientHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  };
  // draw(t): the loop at position t in [0, 1); t = 0 and t = 1 are the same frame
  const draw = (t) => {
    resize();
    if (u.drawings) t = Math.floor(t * u.drawings + 1e-6) / u.drawings;  // held drawings (settings.draw_fps)
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform3f(U("iResolution"), canvas.width, canvas.height, 1);
    gl.uniform1f(U("iLoop"), t);
    gl.uniform1f(U("iPhase"), 2 * Math.PI * t);
    gl.uniform1f(U("iTime"), t * LOOP.seconds);
    gl.uniform1i(U("iFrame"), Math.floor(t * u.u_frames) % u.u_frames);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  const params = new URLSearchParams(location.search);
  window.funkboxLoop = { ok: true, draw, seconds: LOOP.seconds };
  if (params.has("t")) { draw(parseFloat(params.get("t")) % 1); return; }  // a still, for checks
  const start = performance.now();
  const frame = (now) => { draw((((now - start) / 1000) / LOOP.seconds) % 1); requestAnimationFrame(frame); };
  requestAnimationFrame(frame);
})();
</script>
</body>
</html>
"""


def export_html(rec: Recipe2, out: str | Path, *, title: str = "", drop_post: bool = False) -> Path:
    """Write ``rec`` as a self-contained .html page that plays the loop live; returns the path.

    Raises ValueError naming everything the page could not reproduce."""
    rec = resolve_recipe(rec)
    problems = unsupported(rec, drop_post=drop_post)
    if problems:
        raise ValueError("cannot export this loop as a web page: " + "; ".join(problems))
    frag = shader_es(rec.layers[0].source or "")
    data = {"seconds": float(rec.settings.seconds), "uniforms": _uniforms(rec)}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # The GLSL sits in a <script> block: it can never contain "</script" in practice, but escape it anyway.
    frag_safe = re.sub(r"</(script)", r"<\\/\1", frag, flags=re.I)
    page = (
        _PAGE.replace("__TITLE__", html.escape(title or out.stem))
        .replace("__SECONDS__", f"{float(rec.settings.seconds):g}")
        .replace("__LOOP__", json.dumps(data))
        .replace("__FRAG__", frag_safe)
    )
    out.write_text(page, encoding="utf-8")
    return out
