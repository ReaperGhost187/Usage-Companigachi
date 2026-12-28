#pragma once
// Included after the Usage Pulse renderer, inside namespace pulse.
// Bits 15..10 give coverage, 9..4 select a band and 3..0 preserve the lighting.
namespace plush {
struct Coat {const uint16_t* p; int w,h;};
}
#include "coat.h"
namespace plush {
struct Paint {
  Color colors[64][16];
  void set(uint32_t ms){
    const uint32_t phase=((ms%12000)*65536U)/12000;
    for(int band=0;band<64;band++){
      int n=hi(0,band-9);
      unsigned idx=(phase+n*773U)&65535U;
      int i=idx>>8;
      Color col=mix(spectrum[i],spectrum[(i+1)&255],idx&255);
      // The upper face stays blue. The lower half follows the scrolling wave.
      col=mix(rgb(99,172,245),col,alpha(ramp(band,4,21)));
      for(int l=0;l<16;l++){
        colors[band][l]=l<9?mix(col,rgb(6,18,52),(9-l)*20):mix(col,rgb(235,254,255),(l-9)*22);
      }
    }
  }
};
// Kept off the task stack. Only the renderer writes this table.
static Paint palette;
static void fur(const Coat& part,const Puppet& p,float x,float y,float angle,float sx,float sy){
  float cx=p.X(x,y),cy=p.Y(x,y),co=cosf(p.tilt+angle),si=sinf(p.tilt+angle);
  sx*=p.z;sy*=p.z;
  float hw=.5f*(fabsf(co*sx)*part.w+fabsf(si*sy)*part.h);
  float hh=.5f*(fabsf(si*sx)*part.w+fabsf(co*sy)*part.h);
  int left=hi(0,ir(cx-hw)),right=lo(479,ir(cx+hw)),top=hi(0,ir(cy-hh)),end=lo(479,ir(cy+hh));
  int ux=ir(65536*co/sx),vx=ir(-65536*si/sy),uy=ir(65536*si/sx),vy=ir(65536*co/sy);
  int u0=ir(part.w*32768.f+(left-cx)*ux+(top-cy)*uy);
  int v0=ir(part.h*32768.f+(left-cx)*vx+(top-cy)*vy);
  for(int yy=top;yy<=end;yy++,u0+=uy,v0+=vy){
    int u=u0,v=v0;
    for(int xx=left;xx<=right;xx++,u+=ux,v+=vx){
      int i=u>>16,j=v>>16;
      if(unsigned(i)>=unsigned(part.w)||unsigned(j)>=unsigned(part.h))continue;
      unsigned pixel=part.p[i+j*part.w];
      if(!pixel)continue;
      Color color=palette.colors[(pixel>>4)&63][pixel&15];
      unsigned coverage=pixel>>10;
      Color& dst=fb[yy*480+xx];
      if(coverage==63&&p.opacity==255) dst=color;
      else over(dst,color,(coverage*p.opacity+31)/63);
    }
  }
}
static void draw(float x,float y,float scale,uint32_t now,float tired=0,float stress=0,bool cycle=true,int opacity=255){
  if(opacity<4 || scale<.02f)return;
  if(cycle)palette.set(now);
  const float t=(now%12000)*.001f, tau=2*pi*t/12;
  const float breath=sinf(4*tau), wiggle=sinf(2*tau), tremor=stress*sinf(26*tau);
  const float blink=(peak(t,2.0f,2.11f,2.28f)+peak(t,5.01f,5.13f,5.27f)+peak(t,10.92f,11.04f,11.18f))*(1-stress);
  const float look=(glance(t,.85f,1.88f)-glance(t,3.36f,4.76f)+.58f*glance(t,6.f,6.86f))*(1-.61f*tired);
  const float nod=peak(t,2.20f,2.49f,3.26f)-.8f*peak(t,4.7f,5.15f,5.73f);
  const float hop=peak(t,3.04f,3.29f,3.57f)+.68f*peak(t,3.6f,3.8f,4.04f);
  const float squash=peak(t,2.71f,3.00f,3.23f)+.65f*peak(t,3.4f,3.57f,3.78f)+.52f*peak(t,3.94f,4.05f,4.29f);
  const float wave=peak(t, .12f,.64f,1.86f);
  const float tilt=.021f*wiggle+.051f*look+.104f*nod+.02f*tremor;
  const float z=scale;
  const float h=1.f+.016f*breath-.049f*squash+.016f*hop-.029f*tired;
  Puppet p{x+z*(look*2+1.7f*tremor),y-z*(12*hop+98*(h-1)+1.2f*stress*sinf(18*tau)),z,tilt,opacity};
  for(int s=-1;s<=1;s+=2){
    float footY=96-5*hop+2*hop*s;
    float xx=x+z*(s*42+look*2), yy=y+z*(footY-hop*9);
    stamp(foot,xx,yy,z,z,s*.065f,opacity);
    for(int j=0;j<3;j++)disc(xx+z*((j-1)*10),yy+z*(8+abs(j-1)),z*(4.6f-.4f*abs(j-1)),rgb(28,46,70),opacity);
    float a=.045f*sinf(6*tau+s)+s*(.16f*hop-.07f*squash+.07f*nod);
    p.part(s<0?leftHorn:rightHorn,64*s,-78*h+2*squash,1,a,.98f);
  }
  for(int s=-1;s<=1;s+=2){
    const float a=wave*(s==1?1:0);
    const float swing=s*(.31f+.059f*sinf(4*tau+.5f*s)+.23f*hop+a*(1.4f+.31f*sinf(18*tau))+.16f*tremor);
    float dx=78*s+32*sinf(swing),dy=-1+32*cosf(swing)-7*a;
    for(int j=-1;j<=1;j++){
      float u=11*j,v=j?40:44;
      p.spot(dx+u*cosf(swing)+v*sinf(swing),dy+v*cosf(swing)-u*sinf(swing),5.8f,rgb(34,39,63));
    }
    fur(arm,p,dx,dy,-swing,1,1);
  }
  fur(body,p,0,0,0,1+.021f*squash,h);
  float lids=tired*(.52f+.042f*breath)*(1-blink)+blink;
  float gaze=look*4.5f;
  const float mouthY=-4+5*tired-2*hop;
  for(int s=-1;s<=1;s+=2){
    float ex=s*32+gaze,ey=-30+5*tired+1.5f*breath+1.6f*look*s;
    float f=1+.13f*stress+.027f*hop;
    const int op=ir(opacity*(1-ramp(lids,.70f,.92f)));
    float bx=ex-s*3,by=ey-32-3.5f*stress+2.6f*tired-2*nod*s+1.4f*blink;
    p.part(brow,bx,by,1,s*(-.10f+.27f*tired+.06f*look));
    stamp(eye,p.X(ex,ey),p.Y(ex,ey),z*f,z*f,tilt,op,lids*.92f,-.065f*s*tired);
    const float spark=.97f+.12f*sinf(7*tau+.6f*s)+.12f*hop;
    float dx=ex+look*2.8f,dy=ey+1.35f*nod;
    // Keep the star below the same lid line as the iris.
    float cut=sat(.5f+((ey+(lids*.92f-.5f)*eye.full.h*f)-dy)/(light.full.h*f*spark));
    stamp(light,p.X(dx,dy),p.Y(dx,dy),z*f*spark,z*f*spark,tilt,op,cut);
    if(lids>.09f){
      for(int k=-11;k<=11;k++){
        float u=k/11.f;
        p.spot(ex+u*21,ey+f*(lo(ir(45*lids),24)-23)-2.8f*tired*s*u-2.5f*blink*(1-u*u),
               1.85f,rgb(26,55,97),alpha(ramp(lids,.09f,.4f)));
      }
    }
    p.bar(ex+s*11,ey+24,13,4.7f,2.35f,rgb(251,143,180),ir(120*(1-tired)*(1-stress)));
    for(int j=0;j<6;j++)p.spot(gaze+13.7f*s,mouthY+1.f+j,2.8f-j*.39f,ink,ir(255*(1-stress)));
  }
  if(stress>.45f){
    p.spot(gaze,mouthY+4,7,rgb(14,30,60));
    p.spot(gaze,mouthY+7,3.2f,rgb(241,132,141));
  }else{
    for(int k=-18;k<=18;k++){
      float u=k/18.f;
      p.spot(gaze+16*u,mouthY+(.5f-.5f*cosf(2*pi*u))*(2.6f+hop*2)*(1-tired)-u*u*(1-tired),1.55f,rgb(15,38,73));
    }
  }
  if(stress>0){
    for(int j=0;j<3;j++){
      float q=loop(t+j*.35f);
      float width=stress*peak(q,0,.2f,1)*(j==0?.98f:.77f);
      p.part(Bead,(j==1?-1:1)*(83+24*sinf(pi*q)),-53+q*q*93-5*j,width,j==1?-.15f:.14f);
    }
  }
}
} // namespace plush
