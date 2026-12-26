// Worn video tape: wobbling lines, colour bleed and a band of tracking noise that rolls down once per loop.
// Loop-safe: the wobble uses whole multiples of iPhase, the band wraps, and the noise repeats with the loop.
uniform float u_jitter;   // @param 0 24 3
uniform float u_bleed;    // @param 0 24 4
uniform float u_band;     // @param 0 1 0.6
vec4 srcpx() { return texelFetch(iChannel0, ivec2(gl_FragCoord.xy), 0); }

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
float h1(uint x, uint y, uint z) {
  return float(pcg(x + pcg(y + pcg(z)))) * (1.0 / 4294967295.0);
}
vec3 px(int x, int y) { return texelFetch(iChannel0, ivec2(clamp(x, 0, int(iResolution.x) - 1), y), 0).rgb; }

vec4 effect(vec2 p) {
  ivec2 c = ivec2(gl_FragCoord.xy);
  float row = floor(iResolution.y - gl_FragCoord.y);
  float y = row / iResolution.y;                 // 0 at the top
  uint f = uint(iFrame % max(u_frames, 1)) + uint(iSeed) * 977u;
  float d = fract(y - iLoop + 0.5) - 0.5;        // distance to the band, wrapping
  float band = u_band * exp(-pow(d / 0.03, 2.0));
  float wobble = 0.6 * sin(TAU * 23.0 * y + 6.0 * iPhase) + 0.4 * sin(TAU * 7.0 * y - 3.0 * iPhase);
  float tear = 8.0 * band * (h1(uint(row) / 3u, 1u, f) - 0.5);
  int x = c.x + int(floor(u_jitter * (wobble + tear) + 0.5));
  int s = int(floor(u_bleed + 0.5));
  // colour smears sideways, brightness (green) stays sharp
  float r = (px(x - s, c.y).r + px(x - s / 2, c.y).r) * 0.5;
  float g = px(x, c.y).g;
  float b = (px(x + s, c.y).b + px(x + s / 2, c.y).b) * 0.5;
  float speck = step(0.72, h1(uint(c.x) / 6u, uint(row), f + 31u));
  return vec4(mix(vec3(r, g, b), vec3(0.92), band * speck), 1.0);
}
