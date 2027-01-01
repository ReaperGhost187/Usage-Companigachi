#pragma once
// Included in pulse.cpp. The overview and detail plates are cached separately.
// Cache keys are visible color choices only. All text, arcs and pets stay live.
namespace liquid {
struct Plate {const uint16_t* spans;const uint8_t* palette;const uint8_t* art;};
#include "glass_art.h"
static constexpr int area=480*480;
static constexpr Color colors[]={rgb(255,153,47),rgb(255,184,85),rgb(35,220,255),
  rgb(165,120,255),rgb(71,167,255),rgb(255,49,79),rgb(135,151,170)};
struct Cache {Color* p=nullptr;uint32_t key=0;};
static Cache cache[2];
static Color palettes[5][256];
static Color color(int id,int level,bool old){
  return colors[old||level<0?6:level>85?5:id];
}
static void build(Cache& dst,int n,const int* ids){
  const Plate& art=baked[n-1];
  for(int k=0;k<n;k++){
    const Color c=colors[ids[k]];
    int r=(c>>11)*255/31,g=((c>>5)&63)*255/63,b=(c&31)*255/31;
    const uint8_t* p=art.palette;
    for(int i=0;i<256;i++,p+=4){
      palettes[k][i]=rgb(lo(255,p[0]+((r*p[3]+128)>>8)),lo(255,p[1]+((g*p[3]+128)>>8)),
                         lo(255,p[2]+((b*p[3]+128)>>8)));
    }
  }
  const uint16_t* spans=art.spans;
  const uint8_t* src=art.art;
  int left=0;
  bool repeated=false;
  for(int y=0;y<480;y++){
    int half=ir(sqrtf(57600.f-(y-240)*(y-240)));
    Color* row=dst.p+y*480;
    memset(row,0,(240-half)*2);memset(row+240+half,0,(240-half)*2);
    Color* dest=row+240-half;
    for(int part=*spans++;part;part=*spans++){
      const Color* pal=palettes[part>>10];
      int count=part&1023;
      while(count){
        if(!left){
          int code=*src++;repeated=code>=128;
          left=repeated?code-125:code+1;
        }
        int run=lo(left,count);left-=run;count-=run;
        if(repeated){
          const Color c=pal[*src];
          for(int j=0;j<run;j++)*dest++=c;
          if(!left)++src;
        }else for(int j=0;j<run;j++)*dest++=pal[*src++];
      }
    }
  }
}
static const Color* get(const Screen& s,const bool* old,uint32_t now,int card){
  int n=card>=0?1:s.count();
  int ids[5];
  uint32_t key=n;
  for(int k=0;k<n;k++){
    int i=card>=0?card:s.slot(k);
    int used=ir(s.readings[i].value(now));
    ids[k]=old[i]||used<0?6:used>85?5:i;
    key=(key<<3)|ids[k];
  }
  Cache& dst=cache[n==1?1:0];
  if(dst.key!=key){build(dst,n,ids);dst.key=key;}
  return dst.p;
}
static void background(const Screen& s,const bool* old,uint32_t now,float focus){
  int fade=255;
  const Color* layer=nullptr;
  if(!s.settingsOpen){
    if(s.card<0||focus<.34f){
      layer=get(s,old,now,-1);fade=alpha(1-ramp(focus,0,.34f));
    }else if(s.card<PetCount&&focus>.7f){
      layer=get(s,old,now,s.card);fade=alpha(ramp(focus,.7f,1.f));
    }
  }
  if(layer&&fade==255){memcpy(fb,layer,area*2);return;}
  for(int y=0;y<480;y++){
    int half=ir(sqrtf(57600.f-(y-240)*(y-240)));
    Color* row=fb+y*480;
    memset(row,0,(240-half)*2);memset(row+240+half,0,(240-half)*2);
    for(int x=240-half;x<240+half;x++){
      Color c=sky0[120*(y>>2)+(x>>2)];
      row[x]=layer?mix(c,layer[y*480+x],fade):s.settingsOpen?mix(bg,c,105):c;
    }
  }
}
// Pre-shade the radial cross section, then touch only spans under the dial.
// The angular test is a pair of half planes, just like the original gauge.
static void ring(float x,float y,float r,float width,float fraction,Color hue,int opacity,float focus,float beat,float t,int id){
  if(opacity<3)return;
  constexpr float angle=2.41f;
  float cs=sinf(angle),cy=-cosf(angle),theta=angle*(2*sat(fraction)-1),ex=sinf(theta),ey=-cosf(theta);
  float half=.5f*width,outer=r+half+5,inner=r-half-5;
  Color light[65],rail[65];
  for(int k=0;k<=64;k++){
    float u=(k-32)/32.f;
    float gloss=peak(u,.25f,.58f,.90f)*.53f+peak(u,-1,-.79f,-.48f)*.24f;
    light[k]=mix(mix(hue,ink,alpha(gloss)),bg,alpha(.19f*ramp(-u,.28f,1)));
    rail[k]=mix(rgb(23,34,57),rgb(107,144,193),alpha(.21f+.33f*peak(u,-1,-.75f,-.34f)+.24f*ramp(u,.55f,1)));
  }
  float coeff=32.f/half;
  for(int j=hi(0,ir(y-outer));j<=lo(479,ir(y+outer*cy+2));++j){
    float dy=j-y,d2=dy*dy;
    float outside=sqrtf(fmaxf(0,outer*outer-d2)),inside=sqrtf(fmaxf(0,inner*inner-d2));
    for(int side=-1;side<=1;side+=2){
      int begin=hi(0,ir(x+(side<0?-outside:inside))),end=lo(479,ir(x+(side<0?-inside:outside)));
      if(side==1)begin=hi(begin,ir(x)+1);else end=lo(end,ir(x));
      for(int i=begin;i<=end;i++){
        float dx=i-x;
        if(dy*cs>fabsf(dx)*cy)continue;
        bool on=fraction>0&&((dx<0&&ex>=0)||((dx<0)==(ex<0)&&dx*ey>=dy*ex));
        float d=sqrtf(dx*dx+d2)-r,aa=half+.5f-fabsf(d);
        Color& dest=fb[480*j+i];
        if(aa>0){
          int k=lo(64,hi(0,ir(32+coeff*d)));
          over(dest,on?light[k]:rail[k],aa>=1?opacity:ir(aa*opacity));
        }else if(on&&aa>-5.f)over(dest,hue,ir(opacity*.23f*(1.f+aa*.2f)));
      }
    }
  }
  disc(x-r*cs,y+r*cy,half,fraction>0?hue:rail[32],opacity);
  disc(x+r*cs,y+r*cy,half,rail[32],opacity);
  if(fraction>0){
    float u=x+r*ex,v=y+r*ey;
    disc(u,v,width*(1.03f+.22f*beat),hue,opacity/7);
    disc(u,v,width*.79f,hue,opacity*2/5);
    disc(u,v,width*.66f,mix(hue,ink,160),opacity);
    disc(u,v,width*.49f,hue,opacity);
    disc(u,v,width*.32f,ink,opacity);
  }
  float phi=-1.1f+(.5f+.5f*sinf(t*pi/3+id))*.94f;
  float dx=sinf(phi),dy=-cosf(phi),rr=r+width*.31f;
  for(int j=-11;j<=11;j++){
    float q=rr-j*j*.5f/rr;
    disc(x+q*dx-j*dy,y+q*dy+j*dx,width*.11f,ink,opacity*(12-abs(j))/37);
  }
  if(focus>.25f){
    int a=ir(opacity*ramp(focus,.25f,1));
    for(int j=0;j<=50;j++){
      float b=angle*(j*.04f-1),u=sinf(b),v=-cosf(b);
      for(int h=0;h<=(j%5?0:3);h++){
        float q=r-half-8-h;
        px(ir(x+u*q),ir(y+v*q),j<=50*fraction?hue:quiet,j%5?a/2:a*3/4);
      }
    }
  }
}
} // namespace liquid

void initGlass(){
  using namespace liquid;
  if(cache[0].p)return;
#ifdef ARDUINO_ARCH_ESP32
  auto* p=static_cast<Color*>(heap_caps_malloc(2*area*sizeof(Color),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
  if(!p)return;
#else
  static Color p[area*2];
#endif
  cache[0].p=p;cache[1].p=p+area;
}
bool glassReady(){return liquid::cache[0].p!=nullptr;}
