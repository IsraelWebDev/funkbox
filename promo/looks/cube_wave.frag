// A field of toy blocks doing the wave: orthographic grid traversal, flat riso colours, long shadows.
float hsh(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float H(vec2 c){ float d=length(c); float k=exp(-3.5*iBeat.x); return 1.7+1.25*sin(d*0.85-iPhase*2.0)+0.35*sin(c.x*0.7+iPhase)+0.5*k*step(0.72,hsh(c)); }
bool march(vec3 ro,vec3 rd,int n,out float T,out vec3 N,out vec2 C){ vec2 c=floor(ro.xz),st=sign(rd.xz),inv=1.0/max(abs(rd.xz),1e-4); vec2 sd=(st*(c-ro.xz)+max(st,0.0))*inv; float t=0.0; vec2 ax=vec2(0);
  for(int i=0;i<n;i++){ float h=H(c); float tn=min(sd.x,sd.y); float y=ro.y+rd.y*t; if(y<h&&i>0){T=t;N=vec3(-ax.x*st.x,0,-ax.y*st.y);C=c;return true;}
    if(rd.y<0.0){float tt=(h-ro.y)/rd.y; if(tt>t&&tt<tn){T=tt;N=vec3(0,1,0);C=c;return true;}} t=tn; if(sd.x<sd.y){sd.x+=inv.x;c.x+=st.x;ax=vec2(1,0);}else{sd.y+=inv.y;c.y+=st.y;ax=vec2(0,1);} if(rd.y>0.0&&ro.y+rd.y*t>4.2)break; } return false; }
vec4 effect(vec2 p){ vec3 f=normalize(vec3(1,-0.95,1)),r=normalize(vec3(1,0,-1)),u=cross(f,r); vec3 ro=(p.x*r+p.y*u)*4.6; ro-=f*((ro.y-4.6)/f.y); vec3 col=vec3(0.99,0.93,0.82); float T; vec3 N; vec2 C;
  if(march(ro,f,34,T,N,C)){ vec3 q=ro+f*T; float k=hsh(C+iSeed); vec3 a=k<0.3?vec3(0.98,0.33,0.25):k<0.55?vec3(0.13,0.36,0.86):k<0.8?vec3(1.0,0.76,0.16):vec3(0.07,0.62,0.52);
    float s=N.y>0.5?1.08:N.x<-0.5?0.72:0.46; vec3 L=normalize(vec3(-0.55,0.75,0.25)); float T2; vec3 N2; vec2 C2; if(N.y>0.5&&march(q+vec3(0,0.004,0)+L*0.001,L,12,T2,N2,C2)) s*=0.62; if(N.y<0.5&&dot(N,L)<0.0) s*=0.9;
    col=a*s+0.03; if(N.y>0.5){ vec2 g=fract(q.xz)-0.5; float ring=smoothstep(0.02,0.0,abs(length(g)-0.27)-0.05); if(k>0.3) col=mix(col,vec3(0.99,0.93,0.82)*s,ring);} }
  return vec4(col,1.0); }
