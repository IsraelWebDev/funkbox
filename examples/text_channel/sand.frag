// Typed words written in sand with a finger: iChannel1 is a text channel, textAt() its distance field.
uniform vec3 u_sand; // @param color #edc78c
uniform float u_depth; // @param 0.3 1.5 1.0

float height(vec2 p) {
    p.y += 0.58; // the text is drawn near the top of the frame, as a text mask is: move it to the middle
    float d = textAt(iChannel1, p + 0.008 * vec2(snoise2(p * 5.0), snoise2(p * 5.0 + 9.0))).y;
    return -smoothstep(0.02, -0.04, d) + 0.5 * exp(-pow((d - 0.045) / 0.022, 2.0)); // a groove with a raised rim
}

vec4 effect(vec2 p) {
    float e = 0.006, h = height(p);
    vec2 slope = vec2(height(p + vec2(e, 0.0)) - h, height(p + vec2(0.0, e)) - h) / e;
    vec2 light = vec2(cos(2.35 + 0.5 * sin(iPhase)), sin(2.35 + 0.5 * sin(iPhase))); // the sun sways once per loop
    vec3 c = u_sand * (0.96 + 0.05 * snoise2(p * 90.0) + 0.05 * snoise2(p * vec2(1.3, 2.6)));
    c *= clamp(1.0 - 0.03 * u_depth * dot(slope, light), 0.45, 1.35) * (1.0 + 0.16 * min(h, 0.0));
    return vec4(c, 1.0);
}
