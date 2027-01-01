// Both the LCD task and the desktop film call this renderer. A frame contains
// no I/O, random state, or heap allocations. All motion is elapsed-time based.
#include "pulse.h"
#include "fonts.h"
#include "atlas.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef ARDUINO_ARCH_ESP32
#include <esp_heap_caps.h>
#endif

namespace pulse {
using Color = uint16_t;
constexpr float pi = 3.14159265359f;
constexpr Color rgb(int r, int g, int b) {
  return Color(((r&248)<<8)|((g&252)<<3)|(b>>3));
}
constexpr Color bg=rgb(9,12,23), ink=rgb(250,252,255), quiet=rgb(166,181,204),
  alert=rgb(255,59,77), line=rgb(34,43,58), dark=rgb(63,24,5);
constexpr Color accent[]={rgb(255,157,63),rgb(255,186,99),rgb(90,216,255),rgb(182,157,255),rgb(119,196,255)};
const char* const names[]={"CLAUDE 1","CLAUDE 2","GPT","X / GROK","GEMINI"};
#ifdef USAGE_PULSE_PUBLIC_PREVIEW
const char* const identity[]={"AMBER","GOLD","SKY","VIOLET","AURORA"};
#else
const char* const identity[]={"CLAWD","CLAWD","DOT   +   CODEX","GROK BOT","MOFFY  +  ANTIGRAVITY"};
#endif
// Positions are shared by paint and touch. Indices here are visible ranks.
struct Place {int x,y,r;};
constexpr Place layouts[5][5]={
  {{240,240,217}},
  {{129,226,99},{351,226,99}},
  {{240,145,88},{134,317,88},{346,317,88}},
  {{149,149,82},{331,149,82},{149,331,82},{331,331,82}},
  {{148,119,73},{332,119,73},{96,282,73},{384,282,73},{240,350,73}}
};
int Screen::count() const {
  int n=0; for(int i=0;i<PetCount;i++)n+=visible(i);return n;
}
int Screen::slot(int rank) const {
  for(int i=0;i<PetCount;i++)if(visible(i)&&rank--==0)return i;
  return -1;
}
constexpr uint32_t openTime=530,closeTime=440;

static inline int lo(int x,int y){return x<y?x:y;}
static inline int hi(int x,int y){return x>y?x:y;}
static inline int ir(float x){return (int)floorf(x+.5f);}
static inline float sat(float x){return x<0?0:x>1?1:x;}
static inline float lerp(float x,float y,float k){return x+(y-x)*k;}
static inline float ease(float x){x=sat(x);return x*x*(3-2*x);}
static inline float loop(float x){return x-floorf(x);}
static inline float ramp(float t,float a,float b){return ease((t-a)/(b-a));}
static inline float peak(float t,float a,float b,float c){return ramp(t,a,b)-ramp(t,b,c);}
static inline int alpha(float x){return ir(255*sat(x));}

static inline Color mix(Color a,Color b,int k){
  // Interpolate all three channels in parallel with five fractional bits.
  uint32_t f=(k+4)>>3, x=(a|(uint32_t(a)<<16))&0x07e0f81fU, y=(b|(uint32_t(b)<<16))&0x07e0f81fU;
  uint32_t z=(x+(((y-x)*f)>>5))&0x07e0f81fU;
  return Color(z|(z>>16));
}
static inline void over(Color& dest,Color src,int k){
  if(k>=251)dest=src;else if(k>=4)dest=mix(dest,src,k);
}
static Color* fb;
static inline void px(int x,int y,Color c,int a){
  if((unsigned)x<480&&(unsigned)y<480)over(fb[y*480+x],c,a);
}
static void disc(float x,float y,float r,Color c,int a=255){
  if(r<=0||a<=0)return;
  for(int j=hi(0,ir(y-r-1));j<=lo(479,ir(y+r+1));++j){
    float d=(j-y)*(j-y);
    for(int i=hi(0,ir(x-r-1));i<=lo(479,ir(x+r+1));++i){
      float f=r+.5f-sqrtf((i-x)*(i-x)+d);
      if(f>0)over(fb[480*j+i],c,f>=1?a:ir(a*f));
    }
  }
}
static void capsule(float x,float y,float w,float h,float r,Color c,int a){
  r=fminf(r,.5f*fminf(w,h));
  if(r<=0||a<=0)return;
  for(int j=ir(y-h*.5f);j<=ir(y+h*.5f);j++)for(int i=ir(x-w*.5f);i<=ir(x+w*.5f);i++){
    float dx=fmaxf(0,fabsf(i-x)-w*.5f+r),dy=fmaxf(0,fabsf(j-y)-h*.5f+r);
    px(i,j,c,ir(a*sat(.5f+r-sqrtf(dx*dx+dy*dy))));
  }
}
#include "landscape.h"
static int labelWidth(const char* str,const RFont& f,int spacing){
  int width=-spacing;
  while(*str){
    int id=(unsigned char)*str++;
    if(id>=f.first&&id<=f.last)width+=f.g[id-f.first].adv+spacing;
  }
  return width;
}
static void text(int x,int y,const char* str,Color color,int opacity=255,const RFont& f=FONT_MED,int spacing=1){
  if(opacity<4)return;
  x-=labelWidth(str,f,spacing)/2;y+=(&f==&FONT_MED?6:5);
  while(*str){
    int id=(unsigned char)*str++;if(id<f.first||id>f.last)continue;
    const auto& g=f.g[id-f.first];const uint8_t* it=f.bmp+g.off;
    for(int j=0;j<g.h;j++)for(int i=0;i<g.w;i++){
      int a=*it++;if(a)px(x+g.xo+i,y+g.yo+j,color,(a*opacity+127)/255);
    }
    x+=g.adv+spacing;
  }
}
static void amount(int x,int y,int v,int a,bool big,bool percent=true){
  if(a<=0)return;
  if(v<0){text(x,y,"- -",quiet,a);return;}
  int h=big?60:32,w=big?45:24;
  const uint8_t* b=big?Dig60:Dig32;
  int count=v==100?3:v<10?1:2;
  int gap=big?5:3;
  // Optical spacing keeps the narrow 1 and the percent glyph close enough.
  int narrow=v%10==1?(big?10:5):0;
  x-=(count*w+(percent?(big?32:20)+gap-narrow:0))/2;
  for(int i=count-1;i>=0;--i){
    int digit=(v/(i==2?100:i==1?10:1))%10;
    auto p=b+digit*h*w;
    for(int j=0;j<h;j++)for(int k=0;k<w;k++){
      int t=*p++;if(t)px(x+k,y-h/2+j,ink,(a*t+127)/255);
    }
    x+=w;
  }
  if(!percent)return;
  float sc=big?1.48f:1.f,xx=x+gap-narrow+10*sc,yy=y+h*.5f-11*sc;
  for(int i=-7;i<=7;i++)disc(xx+i*.8f*sc,yy-i*sc,1.45f*sc,ink,a);
  for(int i=-1;i<=1;i+=2){
    disc(xx+i*4.4f*sc,yy+i*4.4f*sc,3.7f*sc,ink,a);
    disc(xx+i*4.4f*sc,yy+i*4.4f*sc,1.4f*sc,bg,a);
  }
}
// Only walk spans intersecting the annulus. Clip the progress sweep with
// two half-plane tests so the arc costs no per-pixel angle calculations.
static void gauge(float x,float y,float r,float stroke,float fraction,Color c,int opacity,float detail,float beat){
  if(opacity<3)return;
  float angle=2.41f,cs=sinf(angle),cy=-cosf(angle);
  float theta=angle*(2*sat(fraction)-1),ex=sinf(theta),ey=-cosf(theta);
  float outer=r+stroke*.5f+1,inner=r-stroke*.5f-1;
  Color track=mix(bg,line,opacity),lit=mix(bg,c,opacity);
  for(int j=hi(0,ir(y-outer));j<=lo(479,ir(y+outer*cy+2));j++){
    float dy=j-y,d2=dy*dy;
    float outside=sqrtf(fmaxf(0,outer*outer-d2)),inside=sqrtf(fmaxf(0,inner*inner-d2));
    for(int side=-1;side<=1;side+=2){
      int begin=hi(0,ir(x+(side<0?-outside:inside)));
      int end=lo(479,ir(x+(side<0?-inside:outside)));
      for(int i=begin;i<=end;i++){
        float dx=i-x;
        if(dy*cs>fabsf(dx)*cy)continue;
        float aa=stroke*.5f+.5f-fabsf(sqrtf(dx*dx+d2)-r);
        if(aa<=0)continue;
        bool passed=(dx<0&&ex>=0)||((dx<0)==(ex<0)&&dx*ey>=dy*ex);
        over(fb[480*j+i],fraction>0&&passed?lit:track,alpha(aa));
      }
    }
  }
  disc(x-r*cs,y+r*cy,stroke*.5f,fraction>0?lit:track);
  disc(x+r*cs,y+r*cy,stroke*.5f,track);
  if(fraction>0){
    float u=x+r*ex,v=y+r*ey;
    disc(u,v,stroke*(1.1f+.14f*beat),lit,43);
    disc(u,v,stroke*.7f,lit);
    disc(u,v,stroke*.32f,mix(lit,ink,opacity));
  }
  if(detail>.2f){
    int a=alpha((detail-.2f)*1.25f);
    for(int j=0;j<=50;j++){
      float t=angle*(j*.04f-1),dx=sinf(t),dy=-cosf(t);
      float rr=r-stroke*.5f-9;
      disc(x+rr*dx,y+rr*dy,j%5?.92f:1.85f,j<=50*fraction?c:quiet,j%5?a/2:a*3/4);
    }
  }
}
// Fixed-point inverse sampling, using separate overview textures. The exact
// same material follows each articulated joint through scale and tilt.
static void stamp(const Texture& tex,float cx,float cy,float sx,float sy,float rot,int opacity,
                  float lid=0,float incline=0){
  if(opacity<4||sx<.02f||sy<.02f)return;
  const Patch& t=sx<.61f?tex.small:tex.full;
  float w=sx*tex.full.w,h=sy*tex.full.h;
  float co=cosf(rot),si=sinf(rot);
  float rx=.5f*(fabsf(co)*w+fabsf(si)*h),ry=.5f*(fabsf(si)*w+fabsf(co)*h);
  int l=hi(0,ir(cx-rx)),r=lo(479,ir(cx+rx));
  int top=hi(0,ir(cy-ry)),bottom=lo(479,ir(cy+ry));
  int ux=ir(65536*co*t.w/w),uy=ir(65536*si*t.w/w);
  int vx=ir(-65536*si*t.h/h),vy=ir(65536*co*t.h/h);
  int u0=ir((t.w-1)*32768.f+(l-cx)*ux+(top-cy)*uy);
  int v0=ir((t.h-1)*32768.f+(l-cx)*vx+(top-cy)*vy);
  int cut=ir(lid*t.h*65536),bend=ir(incline*65536.f);
  for(int y=top;y<=bottom;y++,u0+=uy,v0+=vy){
    int u=u0,v=v0;
    for(int x=l;x<=r;x++,u+=ux,v+=vx){
      int i=u>>16,j=v>>16;
      if((unsigned)i>=(unsigned)(t.w-1)||(unsigned)j>=(unsigned)(t.h-1))continue;
      int a=j*t.w+i,f=(u>>8)&255,g=(v>>8)&255,m=a+t.w;
      int k=t.a[a];
      if(k!=255||t.a[m]!=255||t.a[a+1]!=255||t.a[m+1]!=255){
        int ca=k*(256-f)+t.a[a+1]*f,cb=t.a[m]*(256-f)+t.a[m+1]*f;
        k=(ca*(256-g)+cb*g)>>16;
      }
      if(k<4)continue;
      if(cut){
        int edge=(v-cut-(i-t.w/2)*bend)>>8;
        if(edge<=0)continue;
        if(edge<255)k=k*edge>>8;
      }
      Color c=t.rgb[a];
      if(k<250){
        if(!t.a[a])c=t.a[a+1]?t.rgb[a+1]:t.a[m]?t.rgb[m]:t.rgb[m+1];
      }else if(f>3||g>3){
        c=mix(mix(c,t.rgb[a+1],f),mix(t.rgb[m],t.rgb[m+1],f),g);
      }
      over(fb[y*480+x],c,(k*opacity+127)/255);
    }
  }
}

struct Puppet {
  float x,y,z,tilt;
  int opacity;
  float X(float u,float v) const {return x+z*(u-tilt*v);}
  float Y(float u,float v) const {return y+z*(v+tilt*u);}
  void part(const Texture& p,float u,float v,float sz=1,float rot=0,float sy=1) const {
    stamp(p,X(u,v),Y(u,v),z*sz,z*sz*sy,tilt+rot,opacity);
  }
  void bar(float u,float v,float w,float h,float r,Color color,int a=255) const {
    capsule(X(u,v),Y(u,v),z*w,z*h,r*z,color,opacity*a/255);
  }
  void spot(float u,float v,float radius,Color color,int a=255) const {
    disc(X(u,v),Y(u,v),z*radius,color,opacity*a/255);
  }
};
// Grok looks, settles, then brings the shell along a fraction of a second later.
// Durations keep the fastest turns visible even on the 10 fps panel.
static float glance(float t,float start,float end){
  return ramp(t,start,start+.23f)-ramp(t,end,end+.30f);
}
#include "moffy.h"
static float grokLook(float t){
  return -.96f*glance(t,1.24f,2.36f)+.14f*glance(t,1.74f,1.98f)
         +.58f*glance(t,3.39f,3.91f)+glance(t,4.29f,5.39f)
         -.66f*glance(t,7.48f,8.35f)+.72f*glance(t,8.26f,9.23f)
         -.36f*glance(t,10.37f,10.86f);
}
static void actor(int id,float x,float y,float z,int opacity,float t,float tired,
                  float stress,float sinceOpen,bool missing){
  if(opacity<4)return;
#ifdef USAGE_PULSE_PUBLIC_PREVIEW
  // Independently drawn, brand-neutral preview: a little lantern companion.
  // The existing textured pets remain private while asset rights are checked.
  Color c=accent[id],shade=mix(c,bg,145);
  float bob=3*sinf(2.4f*t+id)*z, cy=y-bob;
  float w=120*z,h=124*z;
  disc(x,cy+71*z,38*z,shade,opacity/2);
  capsule(x,cy,w,h,24*z,shade,opacity);
  capsule(x,cy-4*z,w-8*z,h-12*z,21*z,c,opacity);
  capsule(x,cy-49*z,36*z,14*z,7*z,ink,opacity);
  capsule(x,cy+6*z,w-24*z,h-42*z,17*z,bg,opacity);
  float eyeH=(missing?10.f:stress>.5f?22.f:tired>.5f?6.f:15.f)*z;
  for(int side=-1;side<=1;side+=2){
    float ex=x+side*20*z+4*z*sinf(t*1.8f+id);
    capsule(ex,cy-5*z,13*z,eyeH,6*z,ink,opacity);
    disc(x+side*35*z,cy+18*z,4*z,c,opacity);
  }
  if(stress>.2f){
    disc(x,cy+21*z,6*z,ink,opacity);
    disc(x+69*z,cy-18*z+12*z*sinf(t*5),7*z,accent[2],opacity);
  }else{
    capsule(x,cy+24*z,21*z,5*z,2*z,ink,opacity);
  }
  return;
#endif
  if(id==4){
    plush::draw(x,y,z,ir(t*1000),missing?0:tired,missing?0:stress,true,opacity);
    return;
  }
  bool crab=id<2,dot=id==2;
  const float phases[]={0,1.83f,4.3f,2.9f};
  float time=t+phases[id];
  float breath=sinf(time*(2.47f-id*.11f));
  float cycle=loop(time/(id==1?6.7f:5.45f));
  float look=ramp(cycle,.11f,.136f)-ramp(cycle,.26f,.289f)
             -ramp(cycle,.58f,.604f)+ramp(cycle,.78f,.822f);
  bool grok=id==3;
  float phase=12.f*loop(t/12.f);
  float dart=grok?grokLook(phase)*(1-.26f*tired):look*(id==1?-1:1);
  float flick=peak(cycle,.37f,.395f,.422f);
  float blinkTime=loop(time/(id==0?4.9f:id==1?5.67f:id==2?4.1f:3.97f));
  float blink=peak(blinkTime,.34f,.355f,.387f)+peak(blinkTime,.871f,.887f,.918f);
  if(id==0)blink+=peak(blinkTime,.411f,.422f,.444f);
  if(grok)blink=peak(phase,2.40f,2.52f,2.68f)+peak(phase,5.61f,5.74f,5.89f)
              +peak(phase,6.01f,6.11f,6.24f)+peak(phase,9.52f,9.66f,9.85f);
  blink*=1-.93f*stress;
  float lid=lerp(.48f+.085f*breath,1,blink)*tired+blink*(1-tired);
  // Acknowledge a tap with a short, damped motion specific to the character.
  float greet=peak(sinceOpen,.19f,.51f,1.32f)*(1-.6f*tired);
  float head=greet*sinf((sinceOpen-.25f)*9);
  float pulse=sinf(13.5f*time),tremor=stress*sinf(time*37.5f);
  float jump=peak(cycle,.385f,.436f,.515f)*(1-tired)*(1-stress);
  float prep=peak(cycle,.34f,.382f,.418f)+peak(cycle,.482f,.514f,.557f)*.68f;
  float squash=prep*(1-tired)*(1-stress);
  float spring=jump*8-squash*3+greet*2.6f;
  float lean=(dart*.045f+breath*.015f)*(1-tired)+.03f*tired;
  float shift=1.9f*dart+1.85f*tremor;
  float lift=2.7f*breath+spring-stress*2.2f*pulse-tired*5;
  float faceY=2.2f*breath+6*tired-3*stress;
  if(missing){tired=stress=0;lift=breath*1.7f;shift=lean=0;faceY=0;lid=.18f+blink*.82f;}
  if(dot){
    lift+=6*sinf(time*1.86f);
    lean+=.108f*sinf(time*1.61f)+.065f*dart+head*.245f;
  }else if(!crab){
    float follow=grokLook(phase-.14f)*(1-.36f*tired);
    lift+=4.8f*sinf(time*2.06f)+2.6f*head;
    shift+=4.7f*follow;
    lean=.095f*follow+.028f*sinf(time*3.0f)-head*.115f;
    faceY+=4.f*head+(1-.42f*tired)*(-6.f*glance(phase,1.34f,2.28f)
             +5.5f*glance(phase,4.33f,5.33f)-5.f*glance(phase,7.97f,9.08f)
             +3.2f*glance(phase,10.46f,10.86f));
  }
  z*=1+.013f*jump;
  Puppet p{x+shift*z,y-lift*z,z,lean,opacity};
  if(crab){
    for(int s=-1;s<=1;s+=2){
      float q=sinf(time*3.2f+s*.8f);
      float swing=s*(.057f*q+.28f*jump-.24f*tired+.15f*stress*pulse)+.05f*dart+.23f*head;
      float dx=33*s;
      float dy=-74+3.4f*squash+4*tired;
      p.part(Stalk,dx,dy,.99f,swing);
      p.part(Tip,dx+15*swing,dy-17+q*1.42f+3*stress*pulse,1,swing,.98f+q*.025f);
      float wave=peak(cycle,.09f,.158f,.273f)*(s==(id?1:-1)?1.f:0.f)*(1-tired);
      float hello=s==(id==1?-1:1)?greet:0;
      float pawLift=wave*(7+6*sinf(32*time))+stress*3.5f*sinf(19*time+s)+hello*(15+11*sinf(sinceOpen*23));
      for(int i=2;i>=0;i--){
        float offset=i==2?8:0;
        float xx=(92+offset+2.1f*sinf(time*3+i*.94f)+wave*6+hello*(i==0?10:3))*s;
        float yy=-8+33*i-(i==2?11:0)+q*2-pawLift*(1-i*.31f);
        p.part(Nub,xx,yy,i==2?.87f:1.f,s*(i==2?.22f:-.06f)-s*pawLift*.022f);
      }
    }
    p.part(Body,0,13+3*squash,1,0,1+.014f*breath-.051f*squash-.019f*tired);
    for(int s=-1;s<=1;s+=2){
      float step=s*2.6f*sinf(time*3)+jump*(s>0?7:-3)-4*squash;
      float xx=76*s,yy=80-step+stress*s*3*pulse;
      p.part(Palm,xx-s*3,yy-18,1,s*.08f);
      p.part(Heel,xx-s*15,yy+9,1,s*.12f);
      p.part(Toe,xx+s*9,yy,1,-s*.072f);
      p.part(PatchPad,xx-s*3,yy+11,.97f);
    }
  }else if(dot){
    p.part(Cloud,0,0,1+.019f*squash,.05f*sinf(.9f*time),1+.026f*breath-.066f*squash);
  }else{
    p.part(Pearl,0,0,1,0,1+.01f*breath-.026f*squash);
    // Cool little reflections on the polished side of the shell.
    p.spot(-53,-61,7,ink,138);p.spot(-65,-48,3,ink,173);
  }
  // The lenses are upright at rest. Separate the face from the shell roll,
  // so breathing, the tap greeting and delayed follow never tilt a forward gaze.
  if(grok)p.tilt=.076f*dart;
  float gaze=dart*(grok?18.f:crab?4.8f:9.6f)*(1-(grok?.12f:.55f)*tired);
  float chin=crab?10:dot?-7:-17;
  float face=chin+faceY+(dot?dart*2:0);
  for(int s=-1;s<=1;s+=2){
    float ex=(crab?36:dot?29:32-2.8f*dart*dart)*s+gaze,ey=face+(dot?-.14f*s*gaze:0);
    float scale=(crab?1.01f:dot?1.09f:1.00f)*(1+.31f*stress+.04f*flick);
    if(grok)scale*=1-.058f*s*dart;
    float angle=grok?.285f*dart:lean;
    float incline=grok?0:s*.094f*tired;
    const Texture& eye=crab?Button:dot?Glass:Lens;
    float open=1-ramp(lid,.67f,grok?.90f:1.f);
    if(crab)p.bar(ex,ey+1,27*scale,29*scale,5,dark,ir(46*open*(1-lid)));
    if(open>.02f)stamp(eye,p.X(ex,ey),p.Y(ex,ey),z*scale,z*scale*(1+.075f*stress),
                       angle,ir(opacity*open),lid*.87f,incline);
    if(lid>.14f){
      float lidY=ey+scale*eye.full.h*(.78f*fminf(.62f,lid)-.44f);
      float f=ramp(lid,.14f,.4f);
      for(int k=-7;k<=7;k++){
        float u=k/7.f;
        float dx=u*(crab?12:12.8f)*scale;
        float dy=lidY-ey+(grok?0:s*1.9f*u*tired)-(1-u*u)*2.35f*blink;
        float rot=grok?angle-p.tilt:0;
        p.spot(ex+dx-rot*dy,ey+dy+rot*dx,
               2.45f,crab?dark:rgb(15,21,39),ir(255*f));
      }
    }
    if(!missing){
      int warm=ir((1-tired)*(1-stress)*(88+21*breath));
      p.bar(ex+s*6,ey+(crab?20:26),16,5.8f,2.9f,crab?rgb(227,56,12):rgb(255,120,152),warm);
    }
  }
  float my=face+(crab?20:25),mx=gaze*.88f;
  if(crab){
    p.bar(mx,my,30-14*stress,5+8*stress,2+2*stress,dark);
    for(int s=-1;s<=1;s+=2)p.bar(mx+s*(13-8*stress),my-1+2*tired,6,14-8*tired,1.3f,dark);
    if(stress>.45f)p.bar(mx,my+3,8,3,1,rgb(255,148,93));
  }else if(stress>.2f){
    p.spot(mx,my+1,7*stress,rgb(14,22,37));
  }else if(!missing){
    // Let the eyes carry the expression. A small grin appears on the bounce.
    for(int k=-7;k<=7;k++){
      float u=k/7.f;
      p.spot(mx+u*9,my+3.6f*(1-u*u)*(1-tired),2.1f,rgb(17,25,39),ir((.43f+.57f*jump)*(1-tired)*255));
    }
  }
  if(stress>.01f){
    for(int j=0;j<3;j++){
      float q=loop(time*(j==1?.85f:1.05f)+j*.34f);
      float grow=ramp(q,0,.13f)*(1-ramp(q,.73f,.98f));
      float mini=1-ramp(z,.4f,.8f);
      float sz=(j==0?1.08f:j==1?.82f:.63f)*grow*stress*(1+.52f*mini);
      float x0=(j==1?-1:1)*((crab?73:81)+16*sinf(pi*q)+j*5+mini*21);
      float y0=(crab?-42:-53)+q*q*100-j*6;
      stamp(Bead,p.X(x0,y0),p.Y(x0,y0),sz*z,sz*z*(1+.18f*q),j==1?-.21f:.16f,opacity);
    }
  }

}


float Motion::value(uint32_t now) const {
  if(from<0||target<0)return float(target);
  return lerp(float(from),float(target),ease((now-when)/1080.f));
}
void Motion::track(int amount,uint32_t now){
  if(amount==target)return;
  from=ir(value(now));target=amount;when=now;
}

void Motion::emote(Mood next,uint32_t now){
  if(next!=expression){
    switched=now;
    prevAlarm=alarm;prevDrowsy=drowsy;
    if(expression==unknown||next==unknown){
      prevAlarm=next==hot;prevDrowsy=next==sleepy;
    }
    expression=next;
  }
  // Lids droop slowly. The surprised double take is much faster.
  float u=ease((now-switched)/(next==hot?170.f:320.f));
  drowsy=lerp(prevDrowsy,next==sleepy,u);
  alarm=lerp(prevAlarm,next==hot,u);
}
constexpr uint8_t dwellOptions[]={0,5,10,15,20,30};
constexpr uint8_t idleOptions[]={0,1,2,5,10,15,30,60};
template<unsigned N>
static uint8_t adjust(const uint8_t (&choices)[N],uint8_t value,int step){
  for(int i=0;i<(int)N;i++)if(choices[i]==value)return choices[(i+step+N)%N];
  return 10;
}
void Screen::begin(uint32_t now,uint32_t stored){
  hidden=(stored>>17)&31U;
  projects=!(stored&0x10000U);
  glass=!(stored&OriginalTheme);
  cycleSeconds=adjust(dwellOptions,stored&255,0);
  sleepMinutes=adjust(idleOptions,(stored>>8)&255,0);
  if(options()!=stored){cycleSeconds=sleepMinutes=10;projects=glass=true;hidden=0;}
  if(!count())hidden=0;
  wake(now);
}
void Screen::sleep(){
  asleep=true;
  automatic=closing=settingsOpen=accountsOpen=false;
  card=-1;
  nextCard=0;
}
void Screen::wake(uint32_t now){
  asleep=automatic=closing=settingsOpen=accountsOpen=false;
  lastTouch=overviewSince=changed=now;
  card=-1;
  nextCard=0;
}
uint8_t Screen::brightness(uint32_t now) const {
  if(asleep)return 0;
  uint32_t idle=now-lastTouch,limit=sleepMinutes*60000U;
  if(!limit||idle<=limit-1200)return 75;
  if(idle>=limit)return 0;
  return uint8_t(1+74*ease((limit-idle)/1200.f));
}
void Screen::tick(uint32_t now){
  if(asleep)return;
  // Only physical interaction (or an explicit wake) resets inactivity.
  if(sleepMinutes&&now-lastTouch>=sleepMinutes*60000U){sleep();return;}
  if(settingsOpen)return;
  uint32_t interval=cycleSeconds*1000U;
  if(closing&&now-changed>=closeTime){
    overviewSince=changed+closeTime;
    card=-1;closing=false;
    if(nextCard==0)automatic=false;
  }
  if(!interval||closing||count()==1)return;
  if(card<0){
    // Leave the overview visible for a beat between cards and a full
    // interval after the last visible pet. Reuse the same zoom as a fingertip tap.
    if(now-overviewSince<(automatic?650U-closeTime:interval))return;
    card=slot(nextCard);nextCard=(nextCard+1)%count();
    automatic=true;opened=changed=now;
  }else if(now-changed>=(automatic?interval:(interval<15000?15000:interval))){
    closing=true;changed=now;
  }
}
void Screen::tap(int x,int y,uint32_t now){
  if((unsigned)x>=480||(unsigned)y>=480||(x-240)*(x-240)+(y-240)*(y-240)>240*240)return;
  if(asleep){wake(now);return;}
  lastTouch=overviewSince=now;
  if(settingsOpen){
    if(accountsOpen){
      if(y>=389&&y<=453&&x>=148&&x<=332){accountsOpen=false;return;}
      if(x>=82&&x<=398){
        for(int i=0;i<PetCount;i++)if(abs(y-(103+i*62))<=28){
          uint8_t updated=hidden^(1u<<i);
          if(updated!=31){hidden=updated;nextCard=0;}
          return;
        }
      }
      return;
    }
    if(x>=123&&x<=357&&y>=22&&y<=71){accountsOpen=true;return;}
    if(x>=94&&x<=386&&y>=74&&y<=123){glass=x<240;return;}
    if(y>=345&&y<=415){
      if(x>=88&&x<=232)sleep();
      else if(x>=248&&x<=392)wake(now);
      return;
    }
    int step=(x>=47&&x<=137)?-1:(x>=343&&x<=433)?1:0;
    if(step&&y>=132&&y<=207)cycleSeconds=adjust(dwellOptions,cycleSeconds,step);
    if(step&&y>=211&&y<=284)sleepMinutes=adjust(idleOptions,sleepMinutes,step);
    if(y>=288&&y<=343&&x>=95&&x<=385)projects=x<240;
    return;
  }
  bool inTour=automatic;
  automatic=false;nextCard=0;
  if(card>=0){
    if(closing||(!inTour&&now-changed<175))return;
    if(now-changed<openTime)changed=now-ir(closeTime*(1-(now-changed)/float(openTime)));
    else changed=now;
    closing=true;
    return;
  }
  int n=count();
  if(y>=(n==5?430:416)&&x>=140&&x<=340){settingsOpen=true;return;}
  if(inTour)return;
  if((y<(n==5?47:65)&&abs(x-240)<=70)||(n==5&&(x-240)*(x-240)+(y-225)*(y-225)<=53*53))card=PetCount;
  else{
    if(n==1)return;
    int best=480*480;
    for(int k=0;k<n;k++){
      Place pos=layouts[n-1][k];
      int distance=(x-pos.x)*(x-pos.x)+(y-pos.y)*(y-pos.y);
      if(distance<best && distance<=(pos.r+9)*(pos.r+9)){best=distance;card=slot(k);}
    }
    if(card<0)return;
  }
  opened=changed=now;closing=false;
}
static int64_t nowOf(const Snapshot& s,uint32_t now){
  return s.serverTime+(uint32_t)(now-s.received)/1000;
}
static bool stale(const Snapshot& s,const Account& a,uint32_t now){
  if(s.demo)return false;
  auto utc=nowOf(s,now);
    return a.observed<=0||a.observed>utc||(utc-a.observed>1800||!s.synced||(now-s.received)>180000||
    (a.week.reset>0&&utc>=a.week.reset)||(a.session.reset>0&&utc>=a.session.reset));
}
static void nextReset(const Window& w,int64_t now,char* out,size_t cap){
  if(!w.reset){snprintf(out,cap,"RESET UNKNOWN");return;}
  int64_t delta=w.reset-now;
  if(delta<=0){snprintf(out,cap,"AWAITING UPDATE");return;}
  int h=(int)(delta/3600),m=(int)((delta/60)%60);
  if(h>=24)snprintf(out,cap,"RESETS IN %dD %dH",h/24,h%24);
  else if(h==0&&m==0)snprintf(out,cap,"RESETS IN <1M");
  else snprintf(out,cap,"RESETS IN %dH %02dM",h,m);
}
struct ProjectView {
  const char *title=nullptr,*action=nullptr;
  int64_t age=0;
  bool release=false,coding=false;
  float opacity=1, reveal=0;
};
static ProjectView projectAt(const Snapshot& s,int i,uint32_t now,float elapsed,int tourSeconds,uint8_t hidden){
  ProjectView v;
  const auto &a=s.activity[i];
  if(a.at<=0||!a.project[0]){
    // Keep the scenic layout consistent through a tour. A hub with no
    // project support still renders the original large pets on every card.
    for(int j=0;j<PetCount;j++)if(!(hidden&(1u<<j))&&s.activity[j].at>0&&s.activity[j].project[0]){
      v.title="NO PROJECT YET";
      v.action=identity[i];
      v.age=-1;
      break;
    }
    return v;
  }
  const auto utc=nowOf(s,now);
  const bool shipOnly=!strcmp(a.kind,"shipped");
  const bool alternate=!shipOnly&&a.shippedAt>0&&a.shippedAt<=s.serverTime&&a.shipped[0];
  const float dwell=tourSeconds==5?2.5f:5.f;
  // The shortest tour still shows both captions. Hold the last one through
  // the closing zoom so the first caption doesn't flash on the way out.
  float clock=tourSeconds?fminf(elapsed,tourSeconds-.35f):elapsed;
  int page=int(clock/dwell);
  float phase=clock-page*dwell;
  bool useLast=alternate&&(page&1);
  if(alternate)v.opacity=(page? ramp(phase,0,.30f):1.f)*(1-ramp(phase,dwell-.30f,dwell));
  v.release=shipOnly||useLast;
  v.reveal=elapsed-(useLast?dwell:0.f);
  v.title=useLast?a.shipped:a.project;
  v.age=utc-(useLast?a.shippedAt:a.at);
  bool recent=v.age>=0&&v.age<900&&(s.demo||(s.synced&&now-s.received<180000));
  v.coding=recent&&!v.release&&!strcmp(a.kind,"coding");
  v.action=v.release?"LAST SHIPPED":!recent?"LAST ACTIVE":v.coding?"CODING":
            !strcmp(a.kind,"research")?"RESEARCH":"WORKING ON";
  return v;
}
static void projectLabels(const ProjectView& v,Color c,int opacity){
  char age[20],label[52],name[25];
  if(v.age<60)snprintf(age,sizeof age,"JUST NOW");
  else if(v.age<3600)snprintf(age,sizeof age,"%dM AGO",int(v.age/60));
  else if(v.age<86400)snprintf(age,sizeof age,"%dH AGO",int(v.age/3600));
  else snprintf(age,sizeof age,"%dD AGO",int(v.age/86400));
  if(v.age<0)snprintf(label,sizeof label,"%s",v.action);
  else snprintf(label,sizeof label,"%s  /  %s",v.action,age);
  text(240,80,label,c,opacity,FONT_SMALL,labelWidth(label,FONT_SMALL,1)>214?0:1);
  snprintf(name,sizeof name,"%.24s",v.title);
  for(auto& ch:name)if(ch>='a'&&ch<='z')ch-=32;
  const RFont& f=labelWidth(name,FONT_MED,0)>330?FONT_SMALL:FONT_MED;
  int spacing=labelWidth(name,f,2)>330?0:2;
  int dx=labelWidth(name,f,spacing)/2+23;
  if(dx<167)for(int side=-1;side<=1;side+=2)capsule(240+side*dx,279,23,2,1,c,opacity*2/3);
  text(240,279,name,ink,opacity,f,spacing);
}
static void projectMotion(const ProjectView& v,float t,Color c,int opacity){
  if(v.coding){
    // Tiny laptop with a breathing status lamp and an advancing code line.
    int y=234+ir(1.2f*sinf(4*t));
    capsule(240,y,66,38,5,mix(c,ink,80),opacity);
    capsule(240,y,62,34,4,rgb(19,31,55),opacity);
    for(int j=0;j<3;j++)disc(216+j*5,y-11,1.2f,j==1?ink:c,opacity);
    for(int j=0;j<3;j++){
      int n=j==0?21:j==1?32:ir(20*loop(t*.67f));
      if(n>1)capsule(215+n*.5f+(j==1?6:0),y-4+j*6,n,2,1,j==1?ink:c,opacity);
    }
    capsule(240,y+19,78,5,2.5f,mix(c,ink,160),opacity);
    disc(261,y+19,1.4f,bg,ir(opacity*(.5f+.47f*sinf(t*6))));
  }else if(v.release&&v.age<900&&v.reveal<3){
    // Brief starbursts on entry. Stay clear of the face and the dial.
    float from=v.reveal;
    for(int j=0;j<22;j++){
      float u=(from-.43f-(j%5)*.095f)/1.95f;
      if(u<=0||u>=1)continue;
      int side=j%2?1:-1;
      float x=240+side*(65+(55+j%6*5)*u+6*sinf(j*11+u*9));
      float y=217-(105+j%7*17)*u+190*u*u-16*(j%4);
      int k=ir(opacity*peak(u,0,.2f,.92f));
      Color col=j%3==0?c:j%3==1?ink:rgb(112,242,214);
      float r=1.4f+1.2f*sinf(j+u*13);
      capsule(x,y,r*2+1,2,1,col,k);
      capsule(x,y,2,7-r,1,col,k);
    }
  }
}
#include "glass.h"
static void paint(int i,const Snapshot& s,const Motion& motion,uint32_t now,float t,
                  const Place& pos,float focus,int fade,bool old,float sinceOpen=2,bool projects=false,
                  int tourSeconds=0,uint8_t hidden=0,bool single=false,bool glazed=false){
  const Account& a=s.a[i];
  bool weekly=a.week.used>=a.session.used;
  const Window &primary=weekly?a.week:a.session,&other=weekly?a.session:a.week;
  float val=motion.value(now);
  int used=ir(val);
  bool missing=old||used<0;
  float stress=missing?0:motion.alarm;
  float tired=missing?0:motion.drowsy;
  Color hue=missing?quiet:used>85?alert:accent[i];
  float x=lerp(pos.x,240,focus),y=lerp(pos.y,240,focus);
  float ratio=pos.r/82.f;
  float beat=.5f+.5f*sinf(t*7.6f);
  if(!missing&&used>85)hue=mix(hue,rgb(255,93,91),alpha(beat*.65f));
  if(glazed){
    hue=liquid::color(i,used,old);
    liquid::ring(x,y,lerp(pos.r-2,219,focus),lerp(7.5f,13,focus),val*.01f,hue,fade,focus,beat,t,i);
    hue=mix(hue,ink,100);
  }else gauge(x,y,lerp(pos.r,217,focus),lerp(7.5f*ratio,13,focus),val*.01f,hue,fade,focus,beat);
  int outline=ir(fade*(1-ramp(focus,0,.18f)));
  int info=alpha(ramp(focus,.82f,1));
  ProjectView project=projects?projectAt(s,i,now,sinceOpen,tourSeconds,hidden):ProjectView{};
  int caption=ir(info*project.opacity);
  if(outline>0){
    text(ir(x),ir(y-53*ratio-100*focus),names[i],glazed?mix(hue,ink,116):mix(accent[i],ink,108),outline);
    amount(ir(x),ir(y+(glazed?45:52)*ratio+80*focus),used,outline,false);
    text(ir(x),ir(y+53*ratio+(glazed?16:23)+26*focus),used<0?"NO DATA":old?"STALE":weekly?"WEEK":"5 HOUR",hue,outline,FONT_SMALL,1);
  }
  if(info>0){
    if(project.title)landscape(fb,now,accent[i],info,glazed?liquid::cache[1].p:nullptr);
    text(240,58,names[i],ink,info,FONT_MED,3);
    if(project.title)projectLabels(project,accent[i],caption);
    else text(240,79,identity[i],glazed?hue:accent[i],info,FONT_SMALL,2);
    char buf[64];
    int dy=ir(14*(1-ramp(focus,.59f,1)));
    if(used>=0){
      amount(used==100?(glazed?187:175):185,338+dy,used,info,true);
      text(used==100&&glazed?326:317,327+dy,old?"LAST KNOWN":weekly?"WEEK USED":"5H USED",hue,info);
      snprintf(buf,sizeof(buf),"%d%% LEFT",100-used);
      text(317,350+dy,buf,ink,info);
      nextReset(primary,nowOf(s,now),buf,sizeof buf);
      text(240,(glazed?397:388)+dy,buf,glazed?ink:quiet,info);
      if(other.used>=0){
        char reset[32];nextReset(other,nowOf(s,now),reset,sizeof reset);
        snprintf(buf,sizeof(buf),"%s  %d%% USED  /  %s",weekly?"5H":"WEEK",other.used,reset);
      }else snprintf(buf,sizeof(buf),"%s",i<2?(weekly?"5H DATA UNAVAILABLE":"WEEK DATA UNAVAILABLE"):i==4?"ANTIGRAVITY":"SHARED ALLOWANCE");
      text(240,(glazed?417:411)+dy,buf,glazed?rgb(201,222,245):quiet,info,FONT_SMALL,0);
    }else text(240,354,"AWAITING DATA",quiet,info);
    if(!single)text(240,440,s.demo?"DEMO":old?"STALE DATA":"TAP TO RETURN",s.demo?accent[0]:quiet,info,FONT_SMALL,2);
  }
  float size=lerp((i==4?.296f:i<2?.318f:.335f)*ratio*(glazed?.965f:1.f),
                  project.title?(i==4?.672f:i<2?.69f:.73f):(i==4?.831f:i<2?.86f:.889f)*(glazed?.986f:1.f),focus);
  float bump=.025f*peak(focus,.64f,.91f,1.f);
  actor(i,x,lerp(y-(glazed?7:4),project.title?(i==4?177:180):(glazed?192:196),focus),size+bump,fade,t,tired,stress,sinceOpen,missing);
  if(project.title&&caption>0)projectMotion(project,t,accent[i],caption);
}
static void sliders(int x,int y,Color c,int a){
  for(int s=-1;s<=1;s+=2){
    capsule(x,y+s*4,17,2,1,c,a);
    disc(x+s*3,y+s*4,3.3f,c,a);
  }
}
static void timerRow(int y,int value,bool cycle){
  Color c=cycle?accent[2]:accent[3];
  text(240,y-33,cycle?"CYCLE ACCOUNTS":"SLEEP AFTER",c,255,FONT_MED,2);
  for(int s=-1;s<=1;s+=2){
    int x=240+s*148;
    disc(x,y,30,mix(line,c,70));
    disc(x,y,28,mix(bg,c,32));
    capsule(x,y,23,3.5f,1.75f,ink,255);
    if(s==1)capsule(x,y,3.5f,23,1.75f,ink,255);
  }
  if(value){
    amount(217,y,value,255,false,false);
    text(272,y+3,cycle?"SEC":"MIN",quiet,255,FONT_MED,2);
  }else text(240,y,cycle?"OFF":"NEVER",ink,255,FONT_MED,3);
}
static void settingsPanel(const Screen& p){
  if(p.accountsOpen){
    text(240,40,"ACCOUNTS",ink,255,FONT_MED,3);
    text(240,62,p.count()==1?"KEEP ONE ON":"SHOW ON DISPLAY",quiet,255,FONT_SMALL,1);
    for(int i=0;i<PetCount;i++){
      int y=103+62*i;
      bool enabled=p.visible(i);
      Color c=enabled?accent[i]:quiet;
      capsule(240,y,302,54,22,mix(bg,line,enabled?205:106),255);
      disc(118,y,5,c);
      text(192,y,names[i],enabled?ink:quiet,255,FONT_MED,1);
      capsule(332,y,76,34,17,enabled?c:rgb(63,74,94),255);
      disc(enabled?351:313,y,12.5f,enabled?bg:ink);
      text(enabled?319:345,y,enabled?"ON":"OFF",enabled?bg:ink,255,FONT_SMALL,0);
    }
    capsule(240,420,154,46,23,accent[2],255);
    text(240,420,"DONE",bg,255,FONT_MED,2);
    return;
  }
  capsule(240,48,216,42,21,line,255);
  sliders(163,48,accent[2],255);
  text(235,48,"ACCOUNTS",ink,255,FONT_MED,2);
  char count[]={char('0'+p.count()),'/', '5',0};
  text(315,48,count,accent[2],255,FONT_SMALL,1);
  capsule(240,98,292,47,23,line,255);
  capsule(p.glass?168:312,98,140,39,20,accent[2],255);
  text(168,98,"LIQUID GLASS",p.glass?bg:ink,255,FONT_MED,0);
  text(312,98,"ORIGINAL",p.glass?ink:bg);
  timerRow(172,p.cycleSeconds,true);
  timerRow(248,p.sleepMinutes,false);
  capsule(240,315,292,51,25,line,255);
  capsule(p.projects?168:312,315,140,43,22,accent[0],255);
  text(168,315,"PROJECTS",p.projects?bg:ink);
  text(312,315,"CLASSIC",p.projects?ink:bg);
  capsule(160,380,143,55,27,line,255);
  text(160,380,"SLEEP NOW",ink);
  capsule(320,380,143,55,27,accent[2],255);
  text(320,380,"DONE",bg,255,FONT_MED,2);
}
void Screen::draw(Color* pixels,const Snapshot& s,uint32_t now){
  tick(now);
  fb=pixels;
  if(asleep){memset(fb,0,480*480*sizeof(Color));return;}
#ifndef ARDUINO_ARCH_ESP32
  if(glass)initGlass();
#endif
  const bool glazed=glass&&glassReady();
  // The black corners are outside the physical round mask.
  if(!glazed)for(int y=0;y<480;y++){
    int n=ir(sqrtf(240*240-(y-240)*(y-240)));
    Color* p=fb+480*y;
    memset(p,0,(240-n)*2);memset(p+240+n,0,(240-n)*2);
    for(int x=240-n;x<240+n;++x)p[x]=bg;
  }
  if(settingsOpen){
    if(glazed)liquid::background(*this,nullptr,now,0);
    settingsPanel(*this);return;
  }
  uint32_t elapsed=now-changed;
  float u=card<0?0:closing?1-sat(elapsed/float(closeTime)):sat(elapsed/float(openTime));
  float focus=ease(u);
  int rest=alpha(1-ramp(focus,0,.32f));
  float t=(now%3600000UL)*.001f;
  int n=count(),worst=slot(0),active=-1;
  bool old[PetCount]={};
  if(!n)return;
  for(int k=0;k<n;k++){
    int i=slot(k);
    if(i==card)active=k;
    readings[i].track(hi(s.a[i].week.used,s.a[i].session.used),now);
    old[i]=stale(s,s.a[i],now);
    readings[i].emote(old[i]?unknown:mood(ir(readings[i].value(now))),now);
  }
  if(visible(0)&&visible(1)&&(old[0]||(!old[1]&&readings[1].target>readings[0].target)))worst=1;
  if(glazed)liquid::background(*this,old,now,focus);
  if(rest){
    bool online=s.synced&&now-s.received<180000;
    if(n==1){
      int i=slot(0);
      if(card<0)paint(i,s,readings[i],now,t,layouts[0][0],1,255,old[i],
                         (now-overviewSince)*.001f,projects,0,hidden,true,glazed);
    }else{
      if(n==5){
        text(240,213,"USAGE",ink,rest,FONT_MED,3);
        text(240,234,"COMPANIGACHI",ink,rest,FONT_SMALL,1);
      }else{
        text(240,32,"USAGE COMPANIGACHI",ink,rest,FONT_SMALL,1);
        if(n!=3)text(240,53,"PERCENT USED",quiet,rest,FONT_SMALL,2);
      }
      for(int k=0;k<n;k++){
        int i=slot(k);
        if(i!=card)paint(i,s,readings[i],now,t,layouts[n-1][k],0,rest,old[i],2,false,0,0,false,glazed);
      }
    }
    int sy=n==5?451:440;
    const char* label=s.demo?"DEMO":!online?"OFFLINE":"LIVE";
    Color status=s.demo?accent[0]:!online?quiet:rgb(104,229,195);
    if(n==5){
      text(240,256,label,status,rest,FONT_SMALL,1);
      if(!glazed)capsule(240,sy,122,34,17,line,rest);
      sliders(198,sy,accent[2],rest);
      text(252,sy,"SETTINGS",ink,rest,FONT_MED,1);
    }else{
      text(177,sy,label,status,rest,FONT_SMALL,1);
      if(!glazed||n==1)capsule(270,sy,124,34,17,line,rest);
      sliders(228,sy,accent[2],rest);
      text(282,sy,"SETTINGS",ink,rest,FONT_MED,1);
    }
  }
  if(active>=0){
    paint(card,s,readings[card],now,t,layouts[n-1][active],focus,255,old[card],
          (now-opened)*.001f,projects,automatic?cycleSeconds:0,hidden,false,glazed);
    if(automatic)for(int k=0;k<n;k++)
      capsule(240+26*k-13*(n-1),458,20,3,1.5f,k==active?accent[card]:line,alpha(focus));
  }
  if(card==PetCount){
    int v=ir(readings[worst].value(now)),op=alpha(ramp(focus,.18f,.9f));
    Mood m=old[worst]?unknown:mood(v);
#ifdef USAGE_PULSE_PUBLIC_PREVIEW
    const char* badge=identity[worst];
#else
    const char* badge=worst<2?"CLAWD":worst==2?"DOT":worst==3?"GROK BOT":"MOFFY";
#endif
    text(240,63,badge,accent[worst],op,FONT_MED,3);
    actor(worst,240,228,focus*(worst==4?1.12f:1.22f),op,t,m==sleepy,m==hot,1,m==unknown);
    text(240,398,m==unknown?"AWAITING DATA":m==hot?"RUNNING LOW":m==sleepy?"GETTING TIRED":"READY TO BUILD",m==hot?alert:ink,op);
    text(240,431,s.demo?"DEMO DATA":"TAP FOR USAGE",quiet,op,FONT_SMALL,2);
  }
}
void demoData(Snapshot& data,uint32_t now){
  data=Snapshot();data.demo=true;data.serverTime=1;data.received=now;data.synced=true;
  const int week[]={32,92,24,68,3},session[]={41,53,-1,-1,4};
  for(int i=0;i<PetCount;i++){
    data.a[i].week={week[i],1+86400*(i+1)+3600*5+1420};
    data.a[i].session={session[i],session[i]<0?0:1+7860+i*1140};
    data.a[i].observed=1;
  }
}
} // namespace pulse
