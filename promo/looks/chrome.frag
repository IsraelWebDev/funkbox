// Liquid chrome: smooth-blended balls, sphere traced, reflecting a softbox studio; the blob kicks on each beat.
float smin(float a,float b,float k){ float h=max(k-abs(a-b),0.0)/k; return min(a,b)-h*h*k*0.25; }
float map(vec3 q){ float k=exp(-5.0*iBeat.x); float d=length(q)-0.62-0.12*k;
  for(int i=0;i<6;i++){ float f=float(i)*1.0472; float s=(i%2==0)?1.0:-1.0; vec3 c=vec3(cos(s*iPhase+f)*1.0,1.35*sin(iPhase+f*2.0),0.55*sin(s*iPhase+f*1.7)); d=smin(d,length(q-c)-0.33-0.07*sin(iPhase*2.0+f)-0.05*k,0.62);} return d+0.012*sin(9.0*q.x+iPhase*2.0)*sin(8.0*q.y+iPhase); }
vec3 env(vec3 d){ vec3 c=mix(vec3(0.95,0.32,0.12),vec3(1.0,0.72,0.5),smoothstep(-0.7,0.9,d.y));
  float a=atan(d.x,d.z); float box=smoothstep(0.32,0.2,abs(a-0.9))*smoothstep(0.75,0.6,abs(d.y-0.15)); float box2=smoothstep(0.2,0.12,abs(a+1.3))*smoothstep(0.9,0.7,abs(d.y));
  c=mix(c,vec3(0.05,0.03,0.12),smoothstep(0.05,-0.35,d.y)*0.92); c+=vec3(1.6,1.6,1.7)*box+vec3(0.4,0.8,1.8)*box2; c*=0.75+0.35*step(0.0,sin(d.y*16.0)); return c; }
vec4 effect(vec2 p){ vec3 ro=vec3(0,0,-4.6), rd=normalize(vec3(p,2.15)); float t=2.4; bool hit=false; float md=9.0;
  for(int i=0;i<60;i++){ float d=map(ro+rd*t); md=min(md,d); if(d<0.002){hit=true;break;} t+=d*0.85; if(t>7.5)break; }
  float v=length(p-vec2(0,0.2)); vec3 col=mix(vec3(1.0,0.45,0.2),vec3(0.86,0.16,0.12),smoothstep(0.0,1.9,v));
  col*=1.0-0.45*exp(-3.5*length((p-vec2(0.0,-1.55))*vec2(0.9,4.0)));
  if(hit){ vec3 q=ro+rd*t; vec2 e=vec2(1,-1)*0.002; vec3 n=normalize(e.xyy*map(q+e.xyy)+e.yyx*map(q+e.yyx)+e.yxy*map(q+e.yxy)+e.xxx*map(q+e.xxx));
    float fr=pow(1.0-max(dot(n,-rd),0.0),3.0); vec3 r=reflect(rd,n); vec3 ir=0.5+0.5*cos(6.283*(vec3(0,0.33,0.67)+1.2*dot(n,-rd)+0.15*n.y));
    col=env(r)*mix(vec3(0.88),ir*1.25,0.28)+fr*vec3(1.0,0.75,0.6); }
  return vec4(col/(0.35+col)*1.28,1.0); }
