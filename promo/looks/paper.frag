// Cut-paper dunes: stacked layers with soft shadows scrolling at whole-number rates, a sun that bounces on the beat.
float ridge(float x,float i){ float k=6.2831853; return 0.11*sin(k*(x*0.5)+i*2.1)+0.06*sin(k*x+i*4.7)+0.025*sin(k*x*2.0+i*1.3); }
vec4 effect(vec2 p){ float k=exp(-4.0*iBeat.x); vec3 col=mix(vec3(0.99,0.86,0.66),vec3(0.42,0.72,0.78),smoothstep(-0.4,1.8,p.y));
  vec2 s=p-vec2(0.28,0.72+0.05*k); float r=length(s); for(int i=3;i>=0;i--){ float R=0.32+0.17*float(i)+0.03*k*float(i); col=mix(col,mix(vec3(1.0,0.93,0.72),vec3(0.98,0.55,0.32),1.0-float(i)*0.28),smoothstep(0.006,-0.006,r-R)*(i==0?1.0:0.42)); }
  for(int b=0;b<5;b++){ float fb=float(b); vec2 c=vec2(mod(-1.5+fb*0.34+iLoop*3.0,3.0)-1.5,1.05+0.16*sin(fb*2.0+iPhase)); vec2 d=(p-c)*7.0; float w=abs(d.x)*(0.55+0.35*sin(iPhase*4.0+fb)); float bird=smoothstep(0.09,0.03,abs(d.y-w*0.6+0.12*d.x*d.x))*step(abs(d.x),0.75); col=mix(col,vec3(0.16,0.12,0.25),bird); }
  for(int i=0;i<7;i++){ float f=float(i); float x=p.x+2.0*iLoop*float(1+i/3)+f*0.37; float y=0.42-f*0.33+ridge(x,f)*(1.0+f*0.18); float d=p.y-y; vec3 a=mix(vec3(0.95,0.52,0.38),vec3(0.17,0.10,0.30),f/6.0); a=mix(a,vec3(0.86,0.22,0.36),0.45*sin(f*0.9));
    col*=1.0-0.42*exp(-9.0*max(d,0.0))*step(0.0,d); float g=0.03*snoise2(p*90.0+f*7.0); col=mix(col,a+g+0.07*smoothstep(0.02,0.0,-d)*step(d,0.0),smoothstep(0.003,-0.003,d)); }
  return vec4(col+0.018*snoise2(p*130.0),1.0); }
