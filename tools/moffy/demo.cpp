// This is a desktop-only demonstration harness. It never opens the serial port.
#include "../../firmware/UsageTracker/pulse.cpp"
#include <chrono>
#include <algorithm>
#include <stdlib.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
namespace pulse {
// pulse.cpp now includes the on-device material and actor.
static uint16_t pixels[480*480];
static void scene(unsigned ms, bool cycling=true){
  fb=pixels;
  for(int y=0;y<480;y++){
    int n=ir(sqrtf(240*240-(y-240)*(y-240)));
    auto row=pixels+480*y;
    for(int x=0;x<480;x++)row[x]=abs(x-240)<n?bg:0;
  }
  float t=(ms%12000)*.001f;
  const float used=26+45*ramp(t,4.75f,5.8f)+21*ramp(t,7.55f,8.55f)-66*ramp(t,10.01f,11.15f);
  int pct=ir(used);
  float tired=ramp(t,5.41f,5.85f)-ramp(t,8.12f,8.42f)+.35f*peak(t,10.26f,10.42f,10.66f);
  float stress=ramp(t,8.18f,8.46f)-ramp(t,10.22f,10.52f);
  Color blue=rgb(119,196,255), col=pct>85?alert:blue;
  gauge(240,240,217,13,used/100.f,col,255,1,.5f+.5f*sinf(2*pi*t*.6666667f));
  text(240,58,"GEMINI",ink,255,FONT_MED,3);
  text(240,79,"MOFFY",blue,255,FONT_SMALL,2);
  landscape(fb,ms,blue);
  for(int j=0;j<5;j++)capsule(240,253-j,119-j*10,5,2.5f,rgb(4,12,24),49);
  plush::draw(240,177,.672f,ms,tired,stress,cycling);
  ProjectView v;
  v.action="";v.title=pct>85?"RUNNING LOW":pct>60?"GETTING TIRED":"READY TO BUILD";
  text(240,279,v.title,ink,255,FONT_MED,2);
  int dx=labelWidth(v.title,FONT_MED,2)/2+23;
  for(int s=-1;s<=1;s+=2)capsule(240+dx*s,279,23,2,1,col,180);
  amount(184,338,pct,255,true);
  text(317,327,"USED",col);
  char s[15];snprintf(s,sizeof(s),"%d%% LEFT",100-pct);
  text(317,350,s,ink);
  text(240,398,"DEMO",accent[0],255,FONT_SMALL,2);
}
static int check(){
  for(int i=0;i<120;i++){
    int ms=i*100;
    plush::palette.set(0);
    scene(ms,false);
    static Color fixed[480*480]; memcpy(fixed,pixels,sizeof fixed);
    scene(ms,true);
    int diff=0;
    for(int k=0;k<480*480;k++)if(fixed[k]!=pixels[k]){
      int x=k%480,y=k/480;
      if(x<125||x>=355||y<88||y>=265)return 2;
      diff++;
    }
    if(i==0&&diff)return 3;
    if(i==30)printf("changed pixels at 3s %d\n",diff);
    plush::palette.set(0);
  }
  plush::Paint p=plush::palette;
  plush::palette.set(12000);
  if(memcmp(&p,&plush::palette,sizeof p))return 5;
  printf("palette bytes %zu, phase loop OK, 120 masked pixel checks OK\n",sizeof p);
  typedef std::chrono::steady_clock Clock;
  double timings[2][15]; volatile uint32_t check=0;
  for(int j=0;j<15;j++)for(int s=0;s<2;s++){
    int mode=(j+s)&1;
    plush::palette.set(0);auto start=Clock::now();
    for(unsigned i=0;i<120;i++){scene(i*100,mode);check=check+pixels[212*480+236];}
    timings[mode][j]=std::chrono::duration<double,std::micro>(Clock::now()-start).count()/120;
  }
  for(auto& a:timings)std::sort(a,a+15);
  printf("desktop median microseconds per entire frame fixed %.2f, cycling %.2f, check %u\n",timings[0][7],timings[1][7],unsigned(check));
  return 0;
}
}
int main(int argc,char** argv){
#ifdef _WIN32
  _setmode(_fileno(stdout),_O_BINARY);
#endif
  pulse::plush::palette.set(0);
  if(argc>1&&!strcmp(argv[1],"--bench"))return pulse::check();
  int first=argc==2?atoi(argv[1]):0;
  for(int i=first;i<(argc==2?first+1:120);i++){
    pulse::scene(100*i);
    if(fwrite(pulse::pixels,sizeof pulse::pixels,1,stdout)!=1)return 1;
  }
  return 0;
}
