// Native-only generator. Compile with a C++17 compiler and run with the output header path.
// Two passes measure reflected color and the contribution of the account tint.
// Only the round screen's visible pixels are indexed. The device recolors this
// indexed image using the currently visible accounts, mood and stale status.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>
#include <cassert>
#include <array>
using Color=uint16_t;
int ir(float x){return int(floorf(x+.5f));}
float sat(float x){return std::clamp(x,0.f,1.f);}
float ramp(float x,float a,float b){float u=sat((x-a)/(b-a));return u*u*(3-2*u);}
Color rgb(int r,int g,int b){return ((r&248)<<8)|((g&252)<<3)|(b>>3);}
struct V{
  float r,g,b;
  V operator*(float k)const{return {r*k,g*k,b*k};}
  V operator+(V c)const{return {r+c.r,g+c.g,b+c.b};}
};
V ice{203,237,255},white{254,255,255},deep{9,14,31};
V blend(V v,V b,float t){return v*(1-sat(t))+b*sat(t);}
float sq(float a){return a*a;}
float ga(float d){return expf(-d*d);}
float mag(float a,float b){return sqrtf(a*a+b*b);}
float hash(int x,int y){
  uint32_t k=uint32_t(x)*1597334677u+uint32_t(y)*3812015801u;
  k=(k^(k>>16))*2246822519u;k=(k^(k>>13))*3266489917u;
  return ((k^(k>>16))&65535u)/65535.f;
}
unsigned chan(float f,int step,float n){return std::min(255,std::max(0,int(f+(step-1)*n+.5f)));}
Color encode(V a,int x,int y){
  float n=.5f+(hash(x,y)-.5f)*.74f;
  return rgb(chan(a.r,8,n),chan(a.g,4,n),chan(a.b,8,n));
}
V hue[8];
V tint(int i){return i<0?V{120,176,248}:hue[i];}

V wash(float x,float y){
  float X=x/480.f,Y=y/480.f;
  float a=.48f+.235f*sinf(4.61f*X-2.1f)-Y;
  float b=.33f+.26f*sinf(4.6f*X+1.68f)-Y;
  float c=.83f+.215f*sinf(4.73f*X+.40f)-Y;
  float d=.13f+.52f*X+.114f*sinf(6.4f*X+1.7f)-Y;
  V sky={5,10,28};
  sky=sky+V{12,49,131}*ga(mag(X-.21f,Y-.08f)*2.5f)+V{76,22,105}*ga(mag(X-.99f,Y-.74f)*3);
  sky=sky+V{9,25,54}*ga(mag(X-.27f,Y-.85f)*3);
  V blue{0,128,191},violet{117,66,238},pale{121,195,255};
  auto fold=[](float t,float thin){return (.17f*ga(t/.15f)+.43f*ga(t/.046f)+.33f*ga(t/.017f)+thin*ga(t/.0045f))*(.34f+.66f*ramp(t,-.004f,.009f));};
  sky=sky+blend(violet,blue,X*1.4f)*fold(b,.16f)*(.8f-.32f*X);
  sky=sky+blend(blue,violet,X)*fold(a,.24f)*(.95f-.60f*ga((X-.5f)/.24f));
  sky=sky+blend(V{4,197,215},violet,X*1.2f)*fold(c,.29f)*(.82f+.24f*X);
  sky=sky+V{38,79,152}*fold(d,.18f)*(.6f*ga((X-.19f)/.3f));
  sky=sky+pale*(.16f*ga((a+.014f)/.0024f)+.12f*ga((c+.018f)/.0035f))*(.5f+.5f*cosf(X*7.f));
  sky=sky*(1-.42f*ga(mag(X-.5f,Y-.47f)*6));
  return sky;
}
static V plate[480*480];
static int W,H;
V& at(int x,int y){return plate[y*480+x];}
template<class F>
void rect(float x,float y,float w,float h,F fn){
 for(int j=std::max(0,ir(y-h));j<=std::min(H-1,ir(y+h));j++)
  for(int i=std::max(0,ir(x-w));i<=std::min(W-1,ir(x+w));i++)
    fn(i,j,at(i,j),i-x,j-y);
}
void background(bool compact,int active){
 W=compact?320:480;H=compact?240:480;
 float sx=480.f/W,sy=480.f/H;
 rect(W*.5f,H*.5f,W,H,[&](int i,int j,V& v,float u,float w){
  v=wash(i*sx,j*sy);
  if(active>=0)v=v*.95f+tint(active)*(.16f*ga(mag(i-(compact?102:236),j-(compact?79:154))/(compact?90:182)));
  if(hash(i+54,j-129)>.9988f)v=v+ice*(.18f+.31f*hash(i,j));
 });
}
// A rounded refracting surface with a shaded underside and two clear bevels.
void glass(float cx,float cy,float width,float height,float radius,int which,float strength=1,bool sphere=false){
 float depth=sphere?std::min(15.f,radius*.116f):std::min(6.f,radius*.32f);
 V hue=tint(which);
 rect(cx,cy,width*.5f+25,height*.5f+25,[&](int i,int j,V& v,float x,float y){
  float dx=std::max(fabsf(x)-width*.5f+radius,0.f),dy=std::max(fabsf(y)-height*.5f+radius,0.f);
  float r=mag(dx,dy),s=radius-r,nx=dx/(r+.0001f)*(x<0?-1:1),ny=dy/(r+.0001f)*(y<0?-1:1);
  float sun=-.48f*nx-.88f*ny;
  float u=x*2/width,w=y*2/height;
  if(s<-.5f){v=v*(1-.65f*ga((s+std::max(0.f,ny)*3)/(4+depth*.57f)));return;}
  float lens=ga(s/depth);
  float lip=ga((s-1.4f)/1.25f);
  V caustic=wash((i-depth*nx*(1.5f*lens-.95f*lip))*480/W,(j-depth*ny*(1.5f*lens-.95f*lip))*480/H);
  V a=blend(v,caustic,lens*.94f)*(.32f+.35f*lens)+V{9,15,30}*.68f;
  a=a+hue*strength*(.065f+.16f*ga(mag(u+.25f,w+.8f)*1.53f)+.104f*ga((w-.85f)*4.f));
  a=a+ice*(.052f*sat(.45f-w)+.165f*lens*(.46f+.5f*sun));
  if(sphere){
   a=a+hue*(.095f*ga((r/radius-.75f)/.19f)*(.67f-.3f*u));
   float bow=w+.41f+.35f*u-.16f*u*u;
   a=a+white*(.095f*ga((bow+.18f)/.28f)*(.38f+.62f*sat(-u+.4f))*(1-ramp(bow,-.055f,0.f)));
   a=a+ice*(.085f*ga((s-depth*.82f)/(depth*.46f))*ga((sun-.95f)/.19f));
   a=a+white*(.38f*ga((s-2.3f)/.89f)*ga((sun-.97f)/.06f));
  }else{
   a=a+ice*(.047f*sat(.55f-w)+.065f*ga((s-2.1f)/1.9f)*sat(sun));
  }
  float gloss=.13f+.53f*powf(fabsf(sun),3.f)+.21f*ga((sun+.1f)/.18f);
  a=a+ice*(gloss*ga((s-.58f)/.72f)) + hue*(.20f*ga((s-1.7f)/1.15f)*sat(-sun));
  a=a*(1-.28f*ga((s-3.0f)/1.05f)*sat(-sun));
  v=blend(v,a,sat(.5f+s));
 });
}
void shadow(float x,float y,float length,V tint){
 rect(x,y,length*1.6f,length*.45f,[&](int i,int j,V& v,float u,float w){
  v=v+tint*(.16f*ga(mag(u/length,w/(length*.28f))));
  v=v*(1-.81f*ga(mag(u/(.83f*length),w/(length*.125f))));
 });
}

struct Pos {int x,y,r;};
static constexpr Pos places[5][5]={
 {{240,240,217}},
 {{129,226,99},{351,226,99}},
 {{240,145,88},{134,317,88},{346,317,88}},
 {{149,149,82},{331,149,82},{149,331,82},{331,331,82}},
 {{148,119,73},{332,119,73},{96,282,73},{384,282,73},{240,350,73}}
};
static void render(int n,float light){
 for(auto& v:hue)v={light,light,light};
 hue[6]={35,220,255};
 background(false,n==1?0:-1);
 if(n==1){
  glass(240,240,468,468,234,0,.64f,true);
  shadow(240,280,90,hue[0]);
  glass(240,341,287,86,40,0,.86f);
 } else if(n){
  for(int k=0;k<n;k++){
   auto [x,y,r]=places[n-1][k];
   float R=r+4.5f;
   glass(x,y,R*2,R*2,R,k,1,true);
   shadow(x,y+22,31,hue[k]);
  }
  glass(n==5?240:270,n==5?450:440,126,34,17,6,.8f);
 }
}
using Pixel=std::array<int,4>;
struct Group {
 int lo,hi,split=0,spread=-1;
 void measure(const std::vector<Pixel>& p){
  for(int c=0;c<4;c++){
   int a=256,b=-1;
   for(int k=lo;k<hi;k++){a=std::min(a,p[k][c]);b=std::max(b,p[k][c]);}
   if(b-a>spread){split=c;spread=b-a;}
  }
 }
};
static FILE* out;
struct Run{int x,n,rank;};
static void emit(const char* type,const char* name,int key,const std::vector<int>& values){
 fprintf(out,"static constexpr %s %s%d[] = {\n",type,name,key);
 int k=0;for(int x:values)fprintf(out,"%d,%s",x,++k%32?"":"\n");fprintf(out,"\n};\n");
}
static void pack(int n){
 static V black[480*480];
 render(n,0);
 std::copy_n(plate,480*480,black);
 render(n,255);
 std::vector<Pixel> p;
 std::vector<int> spans;
 for(int y=0;y<480;y++){
  int half=ir(sqrtf(57600.f-sq(y-240)));
  int rank=-1,count=0;
  auto push=[&](){if(count)spans.push_back((rank<<10)|count);};
  for(int x=240-half;x<240+half;x++){
   int near=0;
   if(n>1)for(int k=0;k<n;k++){
    const auto& pos=places[n-1][k];
    if(sq(pos.x-x)+sq(pos.y-y)<sq(pos.r+6))near=k;
   }
   if(near!=rank){push();rank=near;count=0;}count++;
   V a=black[480*y+x],b=at(x,y);
   p.push_back({ir(a.r),ir(a.g),ir(a.b),ir(b.r-a.r)});
  }
  push();spans.push_back(0);
 }
 // Adaptive four-channel palette preserves thin highlights and saturated edges.
 auto ordered=p;
 std::vector<Group> groups={{0,int(p.size())}};groups.front().measure(ordered);
 while(groups.size()<256){
  int idx=-1;double best=0;
  for(int i=0;i<int(groups.size());i++){
   auto& g=groups[i];double score=g.spread*pow(g.hi-g.lo,.27);
   if(score>best){idx=i;best=score;}
  }
  assert(idx>=0);auto g=groups[idx];int mid=(g.lo+g.hi)/2,c=g.split;
  std::nth_element(ordered.begin()+g.lo,ordered.begin()+mid,ordered.begin()+g.hi,[c](const Pixel& a,const Pixel& b){return a[c]<b[c];});
  groups[idx]={g.lo,mid};groups[idx].measure(ordered);groups.push_back({mid,g.hi});groups.back().measure(ordered);
 }
 std::vector<Pixel> lut;std::vector<int> palette;
 for(auto g:groups){
  Pixel avg{};
  for(int i=g.lo;i<g.hi;i++)for(int j=0;j<4;j++)avg[j]+=ordered[i][j];
  for(auto& q:avg){q=std::clamp(ir(float(q)/(g.hi-g.lo)),0,255);palette.push_back(q);}
  lut.push_back(avg);
 }
 std::vector<int> bytes;
 for(auto v:p){
  int score=10000000,idx=0;
  for(int i=0;i<256;i++){
   int s=0;
   for(int c=0;c<4;c++){int d=lut[i][c]-v[c];s+=d*d;}
   if(s<score){score=s;idx=i;}
  }
  bytes.push_back(idx);
 }
 // Pack repeated indices. Runs can cross the palette boundaries of adjacent pets.
 std::vector<int> packed;
 for(int i=0,L=int(bytes.size());i<L;){
  auto repeat=[&](int a){int j=a+1;while(j<L&&j-a<130&&bytes[a]==bytes[j])j++;return j-a;};
  int r=repeat(i);
  if(r>=3){packed.push_back(128+r-3);packed.push_back(bytes[i]);i+=r;}
  else{
   int start=i++;
   while(i<L&&i-start<128&&repeat(i)<3)i++;
   packed.push_back(i-start-1);packed.insert(packed.end(),bytes.begin()+start,bytes.begin()+i);
  }
 }
 emit("uint16_t","spans",n,spans);emit("uint8_t","pal",n,palette);emit("uint8_t","art",n,packed);
 printf("Layout %d: %zu pixels, %zu bytes of art\n",n,p.size(),packed.size());
}
int main(int argc,char** argv){
 if(argc!=2)return 1;
 out=fopen(argv[1],"wb");if(!out)return 2;
 fprintf(out,"// Generated by tools/bake_glass.cpp. No account data.\n#pragma once\n");
 render(0,0);
 std::vector<int> sky;
 for(int y=0;y<480;y+=4)for(int x=0;x<480;x+=4)sky.push_back(encode(at(x+2,y+2),x,y));
 emit("uint16_t","sky",0,sky);
 for(int i=1;i<=5;i++)pack(i);
 fprintf(out,"static constexpr Plate baked[] = {\n");
 for(int i=1;i<=5;i++)fprintf(out," {spans%d,pal%d,art%d},\n",i,i,i);
 fprintf(out,"};\n");
 return fclose(out);
}
