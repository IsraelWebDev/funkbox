// Night flight through a city: 2D grid traversal, lit windows, beat-pulsed neon. Camera moves whole periods per loop.
float h1(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
const float PER = 12.0;
vec2 wr(vec2 c){ return vec2(c.x, mod(c.y, PER)); }
float height(vec2 c){ c=wr(c); if(abs(c.x+0.5)<1.0) return 0.0; float r=h1(c+iSeed); return 0.8+5.5*r*r+0.9*smoothstep(1.0,5.0,abs(c.x)); }
vec3 sky(vec3 rd){ float g=exp(-5.0*abs(rd.y)); vec3 c=mix(vec3(0.02,0.01,0.07),vec3(0.95,0.18,0.45),g*0.75);
  float d=length(rd.xy-vec2(0.0,0.17)); float s=smoothstep(0.205,0.2,d); float bars=step(0.0,sin(rd.y*150.0-iPhase*2.0)+ (rd.y-0.12)*14.0);
  c=mix(c,mix(vec3(1.0,0.25,0.5),vec3(1.0,0.82,0.3),smoothstep(0.02,0.34,rd.y)),s*max(bars,0.0)); c+=vec3(1.0,0.3,0.4)*0.22*exp(-7.0*max(d-0.2,0.0)); return c; }
vec3 trace(vec3 ro, vec3 rd, out float T, out vec3 N){
  vec2 c=floor(ro.xz), st=sign(rd.xz), inv=1.0/max(abs(rd.xz),1e-4);
  vec2 sd=(st*(c-ro.xz)+max(st,0.0))*inv; float t=0.0; T=1e3; N=vec3(0);
  vec3 col=vec3(-1.0); vec2 ax=vec2(0);
  for(int i=0;i<54;i++){
    float H=height(c); float tn=min(sd.x,sd.y); float y0=ro.y+rd.y*t;
    if(H>0.0){ if(y0<H && t>0.0){ T=t; N=vec3(-ax.x*st.x,0,-ax.y*st.y); break; }
      if(rd.y<0.0){ float tt=(H-ro.y)/rd.y; if(tt>t&&tt<tn){ T=tt; N=vec3(0,1,0); break; } } }
    t=tn; if(sd.x<sd.y){ sd.x+=inv.x; c.x+=st.x; ax=vec2(1,0);} else { sd.y+=inv.y; c.y+=st.y; ax=vec2(0,1);} if(t>34.0) break; }
  if(T>900.0) return col;
  vec3 q=ro+rd*T; vec2 id=wr(c); float r=h1(id+3.1); float beat=exp(-4.0*iBeat.x);
  vec3 tint = r<0.4?vec3(0.1,0.85,1.0): r<0.75?vec3(1.0,0.2,0.65):vec3(1.0,0.75,0.25);
  vec3 b=vec3(0.03,0.025,0.07);
  if(N.y>0.5) return b+tint*0.12;
  float u=abs(N.x)>0.5?fract(q.z):fract(q.x); vec2 w=vec2(u*6.0,q.y*7.0); vec2 f=fract(w); float on=step(0.52,h1(floor(w)+id*7.0+N.xz*3.0));
  float win=step(0.18,f.x)*step(f.x,0.82)*step(0.25,f.y)*step(f.y,0.8);
  b+=tint*win*on*(0.55+0.5*h1(floor(w)+id));
  float H=height(c); float edge=smoothstep(0.05,0.0,H-q.y)+smoothstep(0.035,0.0,min(u,1.0-u));
  b+=tint*edge*(0.5+2.2*beat); return b; }
vec4 effect(vec2 p){
  float z=iLoop*PER; vec3 ro=vec3(0.45*sin(iPhase),1.05+0.25*sin(iPhase),z);
  vec2 pp=rot(p,0.12*cos(iPhase)); vec3 rd=normalize(vec3(pp.x,pp.y*1.0+0.12,1.15));
  float T; vec3 N; vec3 s=sky(rd); vec3 c=trace(ro,rd,T,N); vec3 col;
  float tg=rd.y<0.0?-ro.y/rd.y:1e3;
  if(tg<T){ vec3 q=ro+rd*tg; vec3 r2=reflect(rd,normalize(vec3(0.02*sin(q.x*30.0+q.z*8.9011792),1,0.03*sin(q.z*24.0855437)))); float T2; vec3 N2; vec3 rc=trace(q+vec3(0,0.01,0),r2,T2,N2);
    if(rc.x<0.0) rc=sky(r2); col=rc*0.55+vec3(0.01); float ln=smoothstep(0.03,0.01,abs(q.x))*step(0.5,fract(q.z)); col+=vec3(1.0,0.9,0.6)*ln*0.9;
    col+=vec3(0.1,0.85,1.0)*smoothstep(0.04,0.0,abs(abs(q.x)-0.95))*(0.7+2.0*exp(-4.0*iBeat.x)); T=tg; }
  else col=c.x<0.0?s:c;
  float fog=1.0-exp(-0.0035*T*T); if(T<900.0) col=mix(col,sky(normalize(vec3(rd.x,abs(rd.y)*0.3,rd.z)))*0.8,clamp(fog,0.0,1.0));
  col=col/(0.75+col); return vec4(pow(max(col*1.35,0.0),vec3(0.85)),1.0); }
