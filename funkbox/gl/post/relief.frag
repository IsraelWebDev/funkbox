// Relief: gives any flat picture volume. The picture's brightness is read as a height field, its slope gives a
// surface normal per pixel, and a directional light is shaded against the flat (facing-the-viewer) case, so flat
// areas keep their colour and only tilted edges brighten (facing the light) or darken (facing away). Works on any
// look and on any still, with no depth model. Loop-safe: it is a per-pixel function of the frame it is given.
// The first declared value is the one `--post relief=VAL` sets (strength).
uniform float u_strength; // @param 0 1 0.5
uniform float u_px;       // @param 1 6 2
uniform float u_angle;    // @param 0 360 135
uniform float u_elev;     // @param 5 85 45

ivec2 clampq(ivec2 v) { return clamp(v, ivec2(0), textureSize(iChannel0, 0) - ivec2(1)); }
float lum(ivec2 v) { return dot(texelFetch(iChannel0, clampq(v), 0).rgb, vec3(0.299, 0.587, 0.114)); }

vec4 effect(vec2 p) {
  ivec2 q = ivec2(gl_FragCoord.xy);
  int d = int(max(1.0, u_px));
  float hx = lum(q + ivec2(d, 0)) - lum(q - ivec2(d, 0));
  float hy = lum(q + ivec2(0, d)) - lum(q - ivec2(0, d));
  const float SLOPE = 3.0;
  vec3 n = normalize(vec3(-hx * SLOPE, -hy * SLOPE, 1.0));
  float a = radians(u_angle), e = radians(u_elev);
  vec3 L = vec3(cos(a) * cos(e), sin(a) * cos(e), sin(e));
  float rel = max(dot(n, L), 0.0) / max(L.z, 0.05);  // 1.0 on a flat surface
  float factor = clamp(mix(1.0, rel, u_strength), 0.0, 2.0);
  vec3 c = texelFetch(iChannel0, clampq(q), 0).rgb;
  return vec4(c * factor, 1.0);
}
