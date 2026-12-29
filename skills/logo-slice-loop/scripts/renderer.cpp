// Logo slice loop renderer: a height field slab, sliced by analytic blades, ray-marched on the CPU.
// Single-threaded on purpose: make.py runs one process per core, which scales better than threading a frame.
// usage: renderer <dir with params.txt, logo.bin, blade.bin> <frame> [frame ...]   (a-b is a range) -> rgb24 on stdout
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <string>
#include <map>
#include <fstream>
#include <algorithm>
using namespace std; typedef float F;
struct V{F x,y,z;};
static inline V operator+(V a,V b){return{a.x+b.x,a.y+b.y,a.z+b.z};}
static inline V operator-(V a,V b){return{a.x-b.x,a.y-b.y,a.z-b.z};}
static inline V operator*(V a,F s){return{a.x*s,a.y*s,a.z*s};}
static inline V operator*(V a,V b){return{a.x*b.x,a.y*b.y,a.z*b.z};}
static inline F dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static inline V nrm(V a){return a*(1/sqrtf(dot(a,a)));}
static inline V cross(V a,V b){return{a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
static inline F cl(F x,F a=0,F b=1){return x<a?a:x>b?b:x;}
static inline F ss(F a,F b,F x){x=cl((x-a)/(b-a));return x*x*(3-2*x);}
static inline F mix(F a,F b,F t){return a+(b-a)*t;}
static inline V mix(V a,V b,F t){return a*(1-t)+b*t;}
struct C{F r,g,b,a;}; // colour premultiplied by logo coverage a
static inline C mix(C p,C q,F t){return{mix(p.r,q.r,t),mix(p.g,q.g,t),mix(p.b,q.b,t),mix(p.a,q.a,t)};}

// ---- parameters -------------------------------------------------------------------------------
map<string,F> P; F par(const char*k){auto i=P.find(k);if(i==P.end()){fprintf(stderr,"missing parameter %s\n",k);exit(2);}return i->second;}
V parV(string k){return{par((k+"_r").c_str()),par((k+"_g").c_str()),par((k+"_b").c_str())};}
const F W=1.25f,T=.2f,PI=3.14159265f; const int BK=16;
int N,NB,NL,SX,SY,SP; F TX;
F fps,dur,t0,gap,stag,vel,tMerge,tRipple,reach,relief,corner,bladeScale,bladeThick,gloss,tilt,sway,zoom; bool ripples,bladeTex;
V SLAB,BG,BLADE,FLOOR;
const V Ld=nrm({-.62f,.55f,1.05f});
const F BS[8]={0,1.f,.74f,.5f,.31f,.19f,.12f,.075f}; // blade size per halving

vector<F> sdf,H,Out,Hb,Mx; vector<V> lcol; vector<C> A; vector<C> avg[8][8]; vector<F> bt; const int BT=128;
F gSolid=0,gMax=.34f,gGl=1; bool flatLogo=false;

// ---- blades -----------------------------------------------------------------------------------
struct Blade{V c,a,w,n;F s,rad;};
F lineT(int L,int i){int n=1<<(L/2);F f=n>1?(F)i/(n-1):0;if((L/2)%2==(L%2))f=1-f;return t0+gap*L+(n==1?0:n==2?stag*2/3:stag)*f;}
F lineS(int L,int i,F t){return -1.95f+(t-lineT(L,i))*vel;}
void blades(F t,vector<Blade>&o){o.clear();for(int L=0;L<NL;L++){int a=L%2,j=L/2+1,n=1<<(j-1);for(int i=0;i<n;i++){F s=lineS(L,i,t);
  Blade B;B.s=0;if(s>=-reach&&s<=reach+.65f){F b=BS[j]*bladeScale,x0=-1+(2*i+1.f)/n,e=min(1.f,max(0.f,fabsf(s)-1.02f)),z=T-.03f*b+.55f*e*e/(e+.25f)*(.45f+.55f*b);
    V tip=a?V{s,x0,z}:V{x0,s,z},ax=a?nrm({-.62f,.62f,.5f}):nrm({.62f,.62f,.5f}),nn=nrm(V{0,0,1}-ax*ax.z);
    F hl=.27f*b;B={tip+ax*(hl*.86f),ax,cross(nn,ax),nn,b,hl*(bladeTex?1.45f:1.12f)};}
  o.push_back(B);}}} // fixed order, so index k is the same blade at every sub-frame time
static inline F bsd(const Blade&b,V p){V q=p-b.c;F u=dot(q,b.a),v=dot(q,b.w),z=fabsf(dot(q,b.n));
  if(bladeTex){F k=1/(.27f*b.s),x=(u*k*.5f/1.4f+.5f)*BT-.5f,y=(v*k*.5f/1.4f+.5f)*BT-.5f;F ex=max(0.f,max(max(-x,x-(BT-1.01f)),max(-y,y-(BT-1.01f))))*2.8f/BT/k;x=cl(x,0,BT-1.01f);y=cl(y,0,BT-1.01f);
    int i=x,j=y;x-=i;y-=j;const F*t=&bt[j*BT+i];F d=-mix(mix(t[0],t[1],x),mix(t[BT],t[BT+1],x),y)/k+ex,r=.010f*b.s;d+=r;z-=bladeThick*b.s-r;F a=max(d,0.f),c=max(z,0.f);return sqrtf(a*a+c*c)+min(max(d,z),0.f)-r;}
  F r=min(.014f,bladeThick*.6f)*b.s,x=fabsf(u)-.27f*b.s+r,y=fabsf(v)-.088f*b.s+r;z-=bladeThick*b.s-r;F ox=max(x,0.f),oy=max(y,0.f),oz=max(z,0.f);return sqrtf(ox*ox+oy*oy+oz*oz)+min(max(x,max(y,z)),0.f)-r;}

// ---- height field -----------------------------------------------------------------------------
F outline(F x,F y){F r=corner,ax=fabsf(x),ay=fabsf(y),qx=ax-(1-r),qy=ay-(1-r),d=1-max(ax,ay);if(qx>0&&qy>0){F a=max(qx,qy),b=min(qx,qy)/a;d=r-a*powf(1+powf(b,2.35f),1/2.35f);}return d;}
static inline F prof(F d,F R){if(d<=0)return -9;if(d>=R)return 0;return -R+sqrtf(R*R-(R-d)*(R-d));}
static inline F bil(const vector<F>&M,int n,F x,F y){F u=(x+W)/(2*W)*n-.5f,v=(y+W)/(2*W)*n-.5f;if(!(u>=0&&v>=0&&u<n-1&&v<n-1))return 0;int i=u,j=v;u-=i;v-=j;const F*p=&M[j*n+i];return mix(mix(p[0],p[1],u),mix(p[n],p[n+1],u),v);}
static inline C colAt(F x,F y){F u=cl((x+W)/TX-.5f,0,N-1.01f),v=cl((y+W)/TX-.5f,0,N-1.01f);int i=u,j=v;u-=i;v-=j;const C*p=&A[j*N+i];return mix(mix(p[0],p[1],u),mix(p[N],p[N+1],u),v);}
struct Ax{int done,act;F s[64],b;};
F lastKey=-1;
void build(F t){
  Ax ax[2];F lev=0;bool busy=false;
  for(int a=0;a<2;a++){ax[a].done=ax[a].act=0;for(int j=1;j<=7;j++){int L=2*(j-1)+a,n=1<<(j-1);if(L>=NL)break;F mn=1e9,mx=-1e9;for(int i=0;i<n;i++){F s=lineS(L,i,t);mn=min(mn,s);mx=max(mx,s);}
    lev+=ss(-1,1.6f,(mn+mx)/2);if(mn>2.6f)ax[a].done=j;else if(mx>-1.6f){busy=true;ax[a].act=j;ax[a].b=BS[j]*bladeScale;for(int i=0;i<n;i++)ax[a].s[i]=lineS(L,i,t);break;}else break;}}
  F cell=2*powf(2,-lev/2),gp=min(.009f,.036f*cell),R=min(.055f,.26f*cell),cr=min(.10f,.2f*cell),puff=min(.012f,.05f*cell),pw=.22f*cell;
  F mg=ss(tMerge,tMerge+.4f,t),u=t-tMerge-.15f,rise=u<0?0:1-expf(-u*7)*cosf(u*11);
  bool rip=ripples&&t>tRipple;F tr=t-tRipple,rho=rip?2.6f*tr:0,ramp=rip?ss(0,.12f,tr)*(1-ss(1.05f,2.3f,rho)):0;
  // identical slab as last frame (blank, or logo at rest): keep the maps
  F key=rip&&ramp<=0?1:lev<=0&&!busy?1:(!rip&&mg>=1&&u>1.6f)?2:-1; if(key>0&&key==lastKey)return; lastKey=key;
  bool blank=key==1;if(key==2)rise=1; if(rip)mg=1;
  gSolid=ss(.30f,.14f,cell)*(1-mg);gGl=1-.85f*ss(0,.2f,mg)*(1-ss(.96f,1.f,mg));if(blank){gSolid=0;gGl=1;}
  F fill=ss(.14f,.05f,cell)*T*.55f,str[16];for(int i=0;i<16;i++)str[i]=i<=2?0:i==3?.4f:i==4?.75f:1;
  int jx=ax[0].done,jy=ax[1].done,kx=ax[0].act?ax[0].act:jx,ky=ax[1].act?ax[1].act:jy;F E=relief*rise;
  for(int j=0;j<N;j++)for(int i=0;i<N;i++){int id=j*N+i;F x=(i+.5f)*TX-W,y=(j+.5f)*TX-W,h,keep=1,wave=0,d0=Out[id];C col={0,0,0,0};int sid=id;
    if(rip&&ramp>0){F r=sqrtf(x*x+y*y)+1e-5f,q=r-rho,g=expf(-q*q/(.17f*.17f))*ramp;if(g>1e-4f){F D=.085f*g;wave=.05f*g*cosf(q*15);x-=x/r*D;y-=y/r*D;d0=outline(x,y);sid=min(N-1,max(0,(int)((y+W)/TX)))*N+min(N-1,max(0,(int)((x+W)/TX)));}keep=ss(-.008f,.008f,q);}
    else if(rip)keep=0;
    if(d0<=0){H[id]=0;A[id]=col;continue;}
    F hs=T+prof(d0,.055f);
    if(blank){H[id]=hs;A[id]=col;continue;}
    h=hs;
    if(mg<1){F dd[2]={9,9},rv[2]={0,0},c[2]={x,y},lift=0;
      for(int a=0;a<2;a++){Ax&X=ax[a];F p=c[a],q=c[1-a];
        if(X.done){int n=1<<X.done;F f=(p+1)*.5f*n;int k=(int)(f+.5f);if(k>0&&k<n)dd[a]=fabsf(f-k)*2/n-gp;}
        if(X.act){int n=1<<(X.act-1),k=min(n-1,max(0,(int)((p+1)*.5f*n)));F b=X.b,uu=X.s[k]-q,e=fabsf(p-(-1+(2*k+1.f)/n)),d;
          if(uu<=0)d=sqrtf(e*e+uu*uu);else{F v=uu/b;if(v<4){F op=sqrtf(cl(v*7));d=e-gp*op-b*.055f*op*expf(-v*2.6f)*(1+.45f*cosf(v*13));}else d=e-gp;}
          dd[a]=min(dd[a],d);rv[a]=ss(0,.4f*b+.01f,uu);
          F l1=e/(b*.23f),l2=(uu+.03f*b)/(b*.26f),l=l1*l1+l2*l2;if(l<9)lift+=b*.062f*expf(-l);}}
      F m=min(dd[0],dd[1]),d=m;
      if(m>0){F a=max(cr-dd[0],0.f),b=max(cr-dd[1],0.f);if(a>0||b>0)d=min(m,cr-sqrtf(a*a+b*b));F e=max(cr-d0,0.f),f=max(cr-m,0.f);d=min(d,min(d0,cr-sqrtf(e*e+f*f)));}
      F hc=0;if(d>0){F dn=min(d,.5f*cell);hc=T+min(prof(d,R),prof(d0,.055f))-(lev>.01f&&dn<6*pw?puff*expf(-dn/pw)*cl(lev):0);hc=max(0.f,hc+lift*cl(d0/.05f));}
      h=mix(max(hc,min(fill,hs)),hs,mg);
      auto get=[&](int a,int b){int nx=1<<a,ny=1<<b,cx=min(nx-1,max(0,(int)((x+1)*.5f*nx))),cy=min(ny-1,max(0,(int)((y+1)*.5f*ny)));C q=avg[a][b][cy*nx+cx];F s=str[a+b];return C{q.r*s,q.g*s,q.b*s,q.a*s};};
      col=rv[0]<1?get(jx,jy):get(kx,jy);if(rv[0]>0&&rv[0]<1)col=mix(col,get(kx,jy),rv[0]);
      if(rv[1]>0)col=mix(col,mix(get(jx,ky),get(kx,ky),rv[0]),rv[1]);}
    if(mg>0){F s=sdf[sid],mk=ss(-1.5f*TX,TX,s)*keep;V q=lcol[sid];col=mix(col,C{q.x*mk,q.y*mk,q.z*mk,mk},mg);
      if(s>-.8f*TX&&E>0)h+=max(0.f,E+prof(s+.8f*TX,min(.018f,E*.6f)))*keep;h+=wave*cl(d0/.12f);}
    H[id]=h;A[id]=col;}
  gMax=0;for(int j=0;j<NB;j++)for(int i=0;i<NB;i++){F m=0;for(int b=0;b<=BK;b++){const F*r=&H[min(N-1,j*BK+b)*N+i*BK];int e=min(BK,N-1-i*BK);for(int a=0;a<=e;a++)m=max(m,r[a]);}Mx[j*NB+i]=m;gMax=max(gMax,m);}gMax+=.001f;
  // wide blur of the height, for ambient occlusion
  int q4=N/512,M=N/q4;static vector<F> q,z;q.assign(M*M,0);z.resize(M*M);
  for(int j=0;j<M;j++)for(int i=0;i<M;i++){F s=0;for(int b=0;b<q4;b++)for(int a=0;a<q4;a++)s+=H[(j*q4+b)*N+i*q4+a];q[j*M+i]=s/(q4*q4);}
  const int r=9;for(int pass=0;pass<6;pass++){for(int j=0;j<M;j++){F s=0;auto g=[&](int k){return q[j*M+(k<0?0:k>=M?M-1:k)];};for(int k=-r;k<=r;k++)s+=g(k);for(int k=0;k<M;k++){z[k*M+j]=s/(2*r+1);s+=g(k+r+1)-g(k-r);}}swap(q,z);}
  Hb=q;}

// ---- shading ----------------------------------------------------------------------------------
V env(V r){V c=mix(BG*V{.84f,.88f,.90f},V{.32f,.29f,.30f},ss(-.05f,.45f,r.z));if(r.z<.2f)return c*(.25f+.42f*ss(.25f,1.f,r.z));
  F az=atan2f(r.y,-r.x),el=asinf(cl(r.z,-1,1)),s1=ss(.62f,.45f,fabsf(az-.10f))*ss(.28f,.36f,el)*ss(1.02f,.92f,el),az2=atan2f(r.x,-r.y),s2=ss(.85f,.6f,fabsf(az2-.1f))*ss(.30f,.38f,el)*ss(.74f,.66f,el);
  return c*(.25f+.42f*ss(.25f,1.f,r.z))+V{1,.985f,.97f}*(15*s1+7*s2);}
// blades that can shade a spot, binned on the ground plane
const int G=48;const F GW=4.5f;vector<int> sg[G*G];
void binShadows(const vector<Blade>&bl){for(auto&c:sg)c.clear();for(int k=0;k<(int)bl.size();k++){const Blade&b=bl[k];if(b.s<=0)continue;F h=(b.c.z-.12f)/Ld.z,x=b.c.x-Ld.x*h,y=b.c.y-Ld.y*h,r=(b.rad+.22f*max(h,0.f))*1.5f+.16f;
  int x0=max(0,(int)((x-r+GW)/(2*GW)*G)),x1=min(G-1,(int)((x+r+GW)/(2*GW)*G)),y0=max(0,(int)((y-r+GW)/(2*GW)*G)),y1=min(G-1,(int)((y+r+GW)/(2*GW)*G));for(int j=y0;j<=y1;j++)for(int i=x0;i<=x1;i++)sg[j*G+i].push_back(k);}}
F shadow(V p,const vector<Blade>&bl,bool ground){F sh=1,t=.006f;
  // the slab can only shade ground that lies on its far side from the light
  F kx=Ld.x/Ld.z*gMax,ky=Ld.y/Ld.z*gMax;bool near=!ground||(max(p.x,p.x+kx)>-1.22f&&min(p.x,p.x+kx)<1.22f&&max(p.y,p.y+ky)>-1.22f&&min(p.y,p.y+ky)<1.22f);
  if(near){for(int i=0;i<34&&sh>0;i++){V q=p+Ld*t;if(q.z>gMax)break;F hq=bil(H,N,q.x,q.y);if(ground&&gSolid>0&&hq<T)hq=mix(hq,max(0.f,T+prof(bil(Out,N,q.x,q.y),.055f)),gSolid);
    sh=min(sh,.5f+.5f*(q.z-hq)/(.20f*t+.002f));t+=max(.005f,t*.12f);}sh=cl(sh);sh=sh*sh*(3-2*sh);}
  int gx=(p.x+GW)/(2*GW)*G,gy=(p.y+GW)/(2*GW)*G;if(gx<0||gy<0||gx>=G||gy>=G||sh<=0)return sh;
  for(int id:sg[gy*G+gx]){const Blade&b=bl[id];V q=b.c-p;F k=dot(q,Ld);if(k<=0)continue;F dd=dot(q,q)-k*k,R=b.rad+.22f*k;if(dd>R*R)continue;F s2=1,t=max(.01f,k-b.rad),te=k+b.rad;
    for(int i=0;i<14&&t<te;i++){F d=bsd(b,p+Ld*t);s2=min(s2,.5f+.5f*d/(.17f*t+.004f));if(s2<=0)break;t+=max(.012f*b.s,fabsf(d)*.8f);}s2=cl(s2);sh*=s2*s2*(3-2*s2);}
  return sh;}
V lit(V n,V v,V alb,F sh,F ao,F gl){F nl=max(0.f,dot(n,Ld));V d=alb*(V{1.f,.99f,.97f}*(.72f*nl*sh)+mix(BG*V{.42f,.5f,.52f},V{.40f,.385f,.385f},n.z*.5f+.5f)*ao);
  if(gl<=0)return d;F c=cl(-dot(n,v)),f=1-c,f2=f*f;return d+env(v+n*(2*c))*((.042f+.958f*f2*f2*f)*gl*ao*gloss);}
V trace(V o,V d,const vector<Blade>&bl,const vector<int>*cand,const vector<Blade>&mid){
  F tb=1e9;const Blade*hb=0;if(cand)for(int id:*cand){const Blade&b=bl[id];if(b.s<=0)continue;V q=b.c-o;F k=dot(q,d);if(dot(q,q)-k*k>b.rad*b.rad)continue;F t=k-b.rad;for(int i=0;i<40&&t<k+b.rad;i++){F s=bsd(b,o+d*t);if(s<.0004f){if(t<tb){tb=t;hb=&b;}break;}t+=s;}}
  F tg=-o.z/d.z,t=(gMax-o.z)/d.z,th=tg,step=min(TX/sqrtf(d.x*d.x+d.y*d.y+1e-6f),2.05f*TX);V g=o+d*tg,s0=o+d*t;
  if(max(g.x,s0.x)>-1.24f&&min(g.x,s0.x)<1.24f&&max(g.y,s0.y)>-1.24f&&min(g.y,s0.y)<1.24f)while(t<tg){V p=o+d*t;int i=(p.x+W)/TX-.5f,j=(p.y+W)/TX-.5f;if(p.x<-W||p.y<-W||i>=N-1||j>=N-1){t+=.02f;continue;}
    F M=Mx[(j/BK)*NB+i/BK];if(p.z>M+.001f){F bx=((i/BK+(d.x>0))*BK+.5f)*TX-W,by=((j/BK+(d.y>0))*BK+.5f)*TX-W,ex=fabsf(d.x)>1e-6f?(bx-p.x)/d.x:9,ey=fabsf(d.y)>1e-6f?(by-p.y)/d.y:9;t+=max(step,min((M+.0005f-p.z)/d.z,min(ex,ey)));continue;}
    if(p.z<=bil(H,N,p.x,p.y)){F a=t-step,b=t;for(int k=0;k<5;k++){F m=(a+b)/2;V q=o+d*m;(q.z<=bil(H,N,q.x,q.y)?b:a)=m;}th=b;break;}t+=step;}
  if(hb&&tb<th){V p=o+d*tb;F e=.0008f;V n=nrm({bsd(*hb,p+V{e,0,0})-bsd(*hb,p-V{e,0,0}),bsd(*hb,p+V{0,e,0})-bsd(*hb,p-V{0,e,0}),bsd(*hb,p+V{0,0,e})-bsd(*hb,p-V{0,0,e})});return lit(n,d,BLADE*.95f,1,.95f,.35f);}
  V p=o+d*th;F h=bil(H,N,p.x,p.y),blur=bil(Hb,512,p.x,p.y);
  if(p.z<.002f&&h<.004f){F sh=shadow(p+V{0,0,.002f},mid,true),ao=cl(1-.93f*blur/T);V c=BG*((1.03f-.035f*cl(p.x-p.y,-3,3))*(.40f*ao+.60f*sh))+BG*BG*(.10f*(1-sh)*ao);
    if(fabsf(p.x)<1&&fabsf(p.y)<1)c=mix(c,FLOOR,ss(0,.012f,bil(Out,N,p.x,p.y)));return c;}
  F e=TX,gx=(bil(H,N,p.x+e,p.y)-bil(H,N,p.x-e,p.y))/(2*e),gy=(bil(H,N,p.x,p.y+e)-bil(H,N,p.x,p.y-e))/(2*e);V n=nrm({-gx,-gy,1});
  F e2=2.5f*TX,wa=bil(H,N,p.x+e2,p.y),wb=bil(H,N,p.x-e2,p.y),wc=bil(H,N,p.x,p.y+e2),wd=bil(H,N,p.x,p.y-e2),wx=(wa-wb)/(2*e2),wy=(wc-wd)/(2*e2);
  bool wall=gx*gx+gy*gy>30||(wx*wx+wy*wy>25&&p.z<max(max(wa,wb),max(wc,wd))-.014f&&p.z>min(min(wa,wb),min(wc,wd))+.004f);F in=1,dOut=bil(Out,N,p.x,p.y);
  if(wall){static const F cs[8]={1,.70710678f,0,-.70710678f,-1,-.70710678f,0,.70710678f};F mx=0,my=0;for(int k=1;k<=4;k++)for(int a=0;a<8;a++){F c=cs[a],s=cs[(a+6)&7],v=bil(H,N,p.x+c*e*k,p.y+s*e*k);mx-=c*v;my-=s*v;}
    n=nrm({mx+1e-6f,my,.12f*sqrtf(mx*mx+my*my)+1e-5f});in=p.z>T-.004f?.7f:1-ss(.012f,.03f,dOut);}
  F ao=cl(1-1.05f*max(0.f,blur-p.z)/T);ao*=.35f+.65f*in;C c=colAt(p.x,p.y);
  if(p.z<T-.01f||wall){F q=TX*2.5f,l=1/sqrtf(n.x*n.x+n.y*n.y+1e-8f);C c2=colAt(p.x-n.x*l*q,p.y-n.y*l*q);if(c2.a>c.a)c=c2;}
  V alb=SLAB*(1-c.a)+V{c.r,c.g,c.b};F sh=dot(n,Ld)>0?shadow(p+n*.004f,mid,false):0;
  return lit(n,d,alb,sh,ao,mix(1.f,.55f,c.a)*(.12f+.88f*in)*(wall?.6f:n.z<.985f&&gGl<1&&dOut>.06f&&c.a<.5f?gGl:1.f));}

unsigned char lut[4097]; static inline F soft(F z){return z>.8f?.8f+.2f*(1-expf(-(z-.8f)/.2f)):z;}
int main(int argc,char**argv){string dir=argv[1];{ifstream f(dir+"/params.txt");string k;F v;while(f>>k>>v)P[k]=v;}
  N=par("map");TX=2*W/N;NB=N/BK;NL=par("levels");SX=par("width");SY=par("height");SP=par("samples");fps=par("fps");dur=par("duration");t0=par("t0");gap=par("gap");stag=par("stagger");vel=par("velocity");tMerge=par("t_merge");tRipple=par("t_ripple");ripples=par("ripple")>0;
  reach=par("reach");relief=par("relief");corner=par("corner");bladeScale=par("blade_scale");bladeThick=par("blade_thickness");gloss=par("gloss");tilt=par("tilt");sway=par("sway");zoom=par("zoom");SLAB=parV("slab");BG=parV("bg");BLADE=parV("blade");
  FLOOR=SLAB*.3f+V{.003f,.002f,.002f};size_t NN=(size_t)N*N;sdf.resize(NN);lcol.resize(NN);H.assign(NN,0);A.assign(NN,{0,0,0,0});Out.resize(NN);Mx.resize(NB*NB);
  FILE*f=fopen((dir+"/logo.bin").c_str(),"rb");if(!f||fread(&sdf[0],4,NN,f)!=NN||fread(&lcol[0],12,NN,f)!=NN){fprintf(stderr,"bad logo.bin\n");return 2;}fclose(f);
  bladeTex=par("blade_texture")>0;if(bladeTex){bt.resize(BT*BT);f=fopen((dir+"/blade.bin").c_str(),"rb");if(!f||fread(&bt[0],4,BT*BT,f)!=(size_t)BT*BT)return 2;fclose(f);}
  for(int j=0;j<N;j++)for(int i=0;i<N;i++)Out[j*N+i]=outline((i+.5f)*TX-W,(j+.5f)*TX-W);
  {const int M=128;vector<C> fine(M*M);for(int j=0;j<M;j++)for(int i=0;i<M;i++){C s={0,0,0,0};for(int b=0;b<8;b++)for(int a=0;a<8;a++){int x=(-1+(i+(a+.5f)/8)*2/M+W)/TX,y=(-1+(j+(b+.5f)/8)*2/M+W)/TX;if(sdf[y*N+x]>0){V q=lcol[y*N+x];s.r+=q.x;s.g+=q.y;s.b+=q.z;s.a+=1;}}fine[j*M+i]={s.r/64,s.g/64,s.b/64,s.a/64};}
   for(int y=0;y<8;y++)for(int x=0;x<8;x++){int nx=1<<x,ny=1<<y,wx=M/nx,wy=M/ny;F w=1.f/(wx*wy);avg[x][y].assign(nx*ny,{0,0,0,0});for(int j=0;j<M;j++)for(int i=0;i<M;i++){C&q=avg[x][y][(j/wy)*nx+i/wx],p=fine[j*M+i];q.r+=p.r*w;q.g+=p.g*w;q.b+=p.b*w;q.a+=p.a*w;}}}
  static F gam[4097];for(int i=0;i<=4096;i++){F z=i/4096.f;z*=z;gam[i]=(z<=.0031308f?12.92f*z:1.055f*powf(z,1/2.4f)-.055f)*255;} // indexed by sqrt(linear)
  vector<int> fr;for(int i=2;i<argc;i++){int a,b;if(sscanf(argv[i],"%d-%d",&a,&b)==2)for(;a<b;a++)fr.push_back(a);else fr.push_back(atoi(argv[i]));}
  vector<unsigned char> out((size_t)SX*SY*3);vector<V> first((size_t)SX*SY),fg((size_t)SX*SY);const int TL=16;int tx=(SX+TL-1)/TL,ty=(SY+TL-1)/TL;vector<vector<int>> tiles(tx*ty);F half=min(SX,SY)*.5f;
  static const F jx[8]={.125,.625,.375,.875,.0625,.5625,.3125,.8125},jy[8]={.375,.125,.875,.625,.7,.2,.45,.95};
  for(int k:fr){F t=fmodf(k/fps,dur);build(t);
    F ph=2*PI*t/dur,yaw=(-1.f+sway*(-3.8f*sinf(ph-2.2f)+1.2f*sinf(2*ph)))*PI/180,pit=(tilt+sway*3.5f*cosf(ph+.5f))*PI/180,dist=7.4f;
    V eye={0,-sinf(pit)*dist,cosf(pit)*dist},fw=nrm(V{.03f,-.03f,.05f}-eye),rt=nrm(cross(fw,{0,1,0})),up=cross(rt,fw);F cs=cosf(yaw),sn=sinf(yaw);auto rot=[&](V a){return V{a.x*cs-a.y*sn,a.x*sn+a.y*cs,a.z};};eye=rot(eye);fw=rot(fw);rt=rot(rt);up=rot(up);
    vector<vector<Blade>> bl(SP);for(int s=0;s<SP;s++)blades(t+((s+.5f)/SP-.5f)*.5f/fps,bl[s]);vector<Blade> mid;blades(t,mid);binShadows(mid);
    for(auto&c:tiles)c.clear();for(int id=0;id<(int)mid.size();id++){F x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;for(int s=0;s<SP;s++){const Blade&b=bl[s][id];if(b.s<=0)continue;V q=b.c-eye;F z=dot(q,fw),sx=dot(q,rt)/z/zoom*half+SX*.5f,sy=SY*.5f-dot(q,up)/z/zoom*half,r=b.rad/z/zoom*half*1.05f+2;x0=min(x0,sx-r);x1=max(x1,sx+r);y0=min(y0,sy-r);y1=max(y1,sy+r);}
      if(x1<0||y1<0||x0>=SX||y0>=SY)continue;for(int j=max(0,(int)y0/TL);j<=min(ty-1,(int)y1/TL);j++)for(int i=max(0,(int)x0/TL);i<=min(tx-1,(int)x1/TL);i++)tiles[j*tx+i].push_back(id);}
    auto shoot=[&](F px,F py,int s,const vector<int>*cd){V d=nrm(fw+rt*((px-SX*.5f)/half*zoom)+up*((SY*.5f-py)/half*zoom)),q=trace(eye,d,bl[s],cd,mid);return V{min(q.x,1.6f),min(q.y,1.6f),min(q.z,1.6f)};};
    auto cand=[&](int x,int y)->const vector<int>*{auto&c=tiles[(y/TL)*tx+x/TL];return c.empty()?0:&c;};
    // one sample everywhere, then the full set only where the picture has detail or a moving blade
    for(int y=0;y<SY;y++)for(int x=0;x<SX;x++){V q=first[y*SX+x]=shoot(x+jx[0],y+jy[0],0,cand(x,y));fg[y*SX+x]={sqrtf(max(q.x,0.f)),sqrtf(max(q.y,0.f)),sqrtf(max(q.z,0.f))};}
    for(int y=0;y<SY;y++)for(int x=0;x<SX;x++){int id=y*SX+x;V acc=first[id],g=fg[id];bool hard=cand(x,y)!=0;
      for(int j=max(0,y-1);j<=min(SY-1,y+1)&&!hard;j++)for(int i=max(0,x-1);i<=min(SX-1,x+1);i++){V q=fg[j*SX+i];if(fabsf(q.x-g.x)+fabsf(q.y-g.y)+fabsf(q.z-g.z)>.028f){hard=true;break;}}
      if(hard){for(int s=1;s<SP;s++)acc=acc+shoot(x+jx[s],y+jy[s],s,cand(x,y));acc=acc*(1.f/SP);}
      F ch[3]={acc.x,acc.y,acc.z};unsigned hsh=(x*73856093u)^(y*19349663u);hsh=(hsh^(hsh>>13))*1274126177u;for(int a=0;a<3;a++)out[id*3+a]=(unsigned char)cl(gam[(int)(sqrtf(cl(soft(ch[a])))*4096)]+((hsh>>(a*8+4))&63)/64.f,0,255);}
    fwrite(&out[0],1,out.size(),stdout);fflush(stdout);}
}
