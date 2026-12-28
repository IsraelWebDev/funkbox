// Sketch: redraws any picture by hand. Colours fall into a few flat washes, ink lines run where the washes meet,
// the dark areas are hatched, and every drawing is traced a little differently, so the lines "boil".
// The boil changes with the frame: pair it with settings.draw_fps (about 10) or it flickers on every frame.
// Loop-safe: the redraw depends on the frame number inside the loop. Distances are in px at a 540 px short side.
uniform float u_ink;    // @param 0 1 0.85
uniform float u_width;  // @param 0.5 6 1.6
uniform float u_boil;   // @param 0 8 1.6
uniform float u_tones;  // @param 2 8 4
uniform float u_hatch;  // @param 0 1 0.35

const vec3 PAPER = vec3(0.965, 0.945, 0.9), INK = vec3(0.13, 0.12, 0.16);
const vec3 LUMA = vec3(0.299, 0.587, 0.114);

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
float h1(ivec2 q, uint k) { return float(pcg(uint(q.x) + pcg(uint(q.y) + pcg(k)))) * (1.0 / 4294967295.0); }
float soft(vec2 q, uint k) {  // smooth value noise, -1..1
  ivec2 i = ivec2(floor(q));
  vec2 f = fract(q);
  f = f * f * (3.0 - 2.0 * f);
  float a = mix(h1(i, k), h1(i + ivec2(1, 0), k), f.x), b = mix(h1(i + ivec2(0, 1), k), h1(i + ivec2(1, 1), k), f.x);
  return 2.0 * mix(a, b, f.y) - 1.0;
}

float unit() { return min(iResolution.x, iResolution.y) / 540.0; }
vec3 px(vec2 q) { return texelFetch(iChannel0, ivec2(clamp(q, vec2(0.0), iResolution.xy - 1.0)), 0).rgb; }
vec3 smoothed(vec2 q) {  // fine texture would turn into scribble
  float r = 2.5 * unit();
  return 0.28 * px(q) + 0.18 * (px(q + vec2(r, 0)) + px(q - vec2(r, 0)) + px(q + vec2(0, r)) + px(q - vec2(0, r)));
}
vec3 wash(vec2 q, float n) { return floor(smoothed(q) * (n - 1.0) + 0.5) / (n - 1.0); }

vec4 effect(vec2 p) {
  float u = unit(), n = floor(u_tones + 0.5);
  uint drawing = uint(iFrame % max(u_frames, 1)) + uint(iSeed) * 977u;
  vec2 cell = gl_FragCoord.xy / (26.0 * u);
  vec2 q = gl_FragCoord.xy + u_boil * u * vec2(soft(cell, drawing), soft(cell + 57.0, drawing + 7919u));

  // ink: how many of the points around this one belong to another wash; the pen presses harder here and there
  float press = 0.75 + 0.35 * soft(cell * 0.6 + 11.0, drawing + 131u);
  vec3 here = wash(q, n);
  float other = 0.0;
  for (int i = 0; i < 8; i++) {
    float a = TAU * float(i) / 8.0;
    vec3 d = abs(wash(q + u_width * u * press * vec2(cos(a), sin(a)), n) - here);
    other += step(0.5 / (n - 1.0), max(d.r, max(d.g, d.b)));
  }
  float line = smoothstep(0.5, 3.5, other);

  // hatching: slanted strokes where the picture is dark, crossed where it is darker still
  float dark = 1.0 - dot(here, LUMA);
  vec2 s = q / (7.0 * u);
  float one = smoothstep(0.55, 0.85, abs(fract((s.x + s.y) * 0.7071) * 2.0 - 1.0));
  float two = smoothstep(0.55, 0.85, abs(fract((s.x - s.y) * 0.7071) * 2.0 - 1.0));
  float hatch = max(one * smoothstep(0.55, 0.65, dark), two * smoothstep(0.75, 0.85, dark));

  // washes are thin paint: the paper shows through, with a tooth that stays put between drawings
  float tooth = 0.03 * (h1(ivec2(gl_FragCoord.xy / max(u, 0.5)), 5u) - 0.5);
  vec3 c = PAPER * mix(vec3(1.0), here, 0.82) + 0.06 + tooth;
  c = mix(c, INK, u_hatch * hatch);
  return vec4(mix(c, INK, u_ink * line), 1.0);
}
