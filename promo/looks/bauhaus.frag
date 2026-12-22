// Quarter-circle tiles that snap round a quarter turn on every beat: four beats, one whole turn, so it loops.
float hs(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
vec3 pk(float k){ return k<0.22?vec3(0.05,0.05,0.09):k<0.42?vec3(0.98,0.94,0.86):k<0.62?vec3(0.95,0.22,0.16):k<0.82?vec3(0.98,0.74,0.10):vec3(0.10,0.32,0.80); }
vec4 effect(vec2 p){ float g=2.5; vec2 q=p*g*0.8+vec2(0.0,0.5), c=floor(q), f=fract(q)-0.5; float r=hs(c+iSeed), dir=r<0.5?1.0:-1.0; float del=0.25*hs(c+9.0);
  float e=clamp((iBeat.x-del)/0.45,0.0,1.0); e=1.0-pow(1.0-e,3.0); e+=0.10*sin(e*3.14159); float a=dir*1.5707963*(iBeat.z+e+floor(4.0*hs(c+2.0))); f=rot(f,a);
  vec3 A=pk(hs(c+4.0)),B=pk(hs(c+5.7)); if(distance(A,B)<0.2) B=vec3(0.98,0.94,0.86)-A*0.5; vec3 col=A; float t=hs(c+6.3); float w=0.004*g;
  if(t<0.45){ float d=length(f+0.5); col=mix(col,B,smoothstep(w,-w,d-0.98)); col=mix(col,A,smoothstep(w,-w,d-0.62)); col=mix(col,B,smoothstep(w,-w,d-0.3)); }
  else if(t<0.7){ col=mix(col,B,smoothstep(w,-w,f.x+f.y)); col=mix(col,A,smoothstep(w,-w,length(f-0.2)-0.16)); }
  else { col=mix(col,B,smoothstep(w,-w,max(length(f)-0.42,f.x))); col=mix(col,B,smoothstep(w,-w,length(f)-0.17)); }
  return vec4(col,1.0); }
