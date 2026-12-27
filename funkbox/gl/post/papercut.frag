// Papercut: rebuilds any picture as stacked sheets of card. Brightness picks the sheet, a higher sheet casts a
// soft shadow on the one below, its cut edge catches the light, and the stock has a fibre texture.
// Loop-safe: nothing depends on time (paper does not flicker). Distances are in px at a 540 px short side, so a
// small preview looks like the full render.
uniform float u_layers;  // @param 2 10 5
uniform float u_shadow;  // @param 0 1 0.45
uniform float u_offset;  // @param 1 24 9
uniform float u_fibre;   // @param 0 0.2 0.06

const vec2 AWAY = vec2(-0.6, 0.8);  // towards the light: up and to the left (GL y is up)

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
float h1(uvec2 q) { return float(pcg(q.x + pcg(q.y))) * (1.0 / 4294967295.0); }

float unit() { return min(iResolution.x, iResolution.y) / 540.0; }
vec3 px(vec2 q) { return texelFetch(iChannel0, ivec2(clamp(q, vec2(0.0), iResolution.xy - 1.0)), 0).rgb; }

// which sheet the point lies on, from a 5-tap smoothed brightness so cut lines are not ragged
float sheet(vec2 q, float n) {
  float r = 2.0 * unit();
  vec3 c = 0.4 * px(q) + 0.15 * (px(q + vec2(r, 0)) + px(q - vec2(r, 0)) + px(q + vec2(0, r)) + px(q - vec2(0, r)));
  return min(floor(dot(c, vec3(0.299, 0.587, 0.114)) * n), n - 1.0);
}

vec4 effect(vec2 p) {
  vec2 q = gl_FragCoord.xy;
  float n = floor(u_layers + 0.5), u = unit(), here = sheet(q, n);
  // shadow: how much of the way towards the light is covered by a higher sheet (more samples = softer edge)
  float cover = 0.0;
  for (int i = 1; i <= 6; i++) cover += step(here + 0.5, sheet(q + AWAY * u_offset * u * float(i) / 6.0, n));
  cover /= 6.0;
  // cut edge: a thin highlight where the sheet drops away on the lit side
  float edge = step(sheet(q + AWAY * 1.5 * u, n) + 0.5, here);
  // one flat colour per sheet: keep the hue, snap the brightness to the sheet's level
  vec3 c = px(q);
  float l = max(dot(c, vec3(0.299, 0.587, 0.114)), 1e-3);
  c = clamp(c * ((here + 0.6) / n) / l, 0.0, 1.0);
  uvec2 g = uvec2(q / max(u, 0.5));
  float fibre = (h1(g) - 0.5) + 0.6 * (h1(g / uvec2(7u, 2u) + 911u) - 0.5);
  c = c * (1.0 - u_shadow * cover) + 0.18 * edge + u_fibre * fibre;
  return vec4(c, 1.0);
}
