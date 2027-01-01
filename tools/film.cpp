// Capture raw RGB565 from the firmware renderer. No emulator or art overrides.
#include "pulse.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
constexpr int FPS=30, duration=50;
constexpr int X[]={148,332,96,384,240},Y[]={119,119,282,282,350};
static uint16_t pixels[480*480];
static void set(Snapshot& s,int id,int usage){
  if(id==0||id==4)s.a[id].session.used=usage;
  else s.a[id].week.used=usage;
}
static void sample(Snapshot& data){
  static_assert(sizeof(data.a)/sizeof(data.a[0])>=5,"This preview needs the five-account renderer");
  pulse::demoData(data,0);
  // Leave room for relative project ages. Keep every sample window relative to
  // the same clock as the firmware, including Antigravity's two reset times.
  for(auto& a:data.a){
    if(a.observed)a.observed+=86400;
    if(a.week.reset)a.week.reset+=86400;
    if(a.session.reset)a.session.reset+=86400;
  }
  data.serverTime+=86400;
  Account& gemini=data.a[4];
  gemini.session={4,data.serverTime+5*3600};
  gemini.week={3,data.serverTime+7*86400};
  gemini.observed=data.serverTime;
  strcpy(gemini.source,"antigravity");
}
int main(int argc, char** argv){
#ifdef _WIN32
  _setmode(_fileno(stdout),_O_BINARY);
#endif
  Snapshot data;sample(data);
  pulse::Screen screen;
  screen.begin(0,0);  // Scripted touches drive every chapter.
  if(argc>1&&!strcmp(argv[1],"--layouts")){
    screen.begin(0);
    data.activity[4]={data.serverTime-120,data.serverTime-420,
                      "Aurora Clock","Signal Meter","coding",1};
    for(int frame=0;frame<260;frame++){
      uint32_t ms=frame*100;
      switch(frame){
        case 20:case 80:case 120:case 160:case 215:screen.tap(240,451,ms);break;
        case 31:case 85:case 125:case 165:case 220:screen.tap(240,55,ms);break;
        case 45:case 228:screen.tap(332,165,ms);break;
        case 90:case 234:screen.tap(332,289,ms);break;
        case 130:case 225:screen.tap(332,103,ms);break;
        case 170:case 231:screen.tap(332,227,ms);break;
        case 54:case 96:case 136:case 178:case 239:screen.tap(240,420,ms);break;
        case 59:case 101:case 141:case 183:case 244:screen.tap(320,380,ms);break;
      }
      screen.draw(pixels,data,ms);
      if(frame==60||frame==102||frame==142||frame==184||frame==245){
        int expected=frame==60?4:frame==102?3:frame==142?2:frame==184?1:5;
        if(screen.settingsOpen||screen.count()!=expected||screen.card!=-1)return 3;
      }
      if(fwrite(pixels,sizeof pixels,1,stdout)!=1)return 2;
    }
    return 0;
  }
  if(argc>1&&!strcmp(argv[1],"--five")){
    data.activity[4]={data.serverTime-120,data.serverTime-420,
                      "Aurora Clock","Signal Meter","coding",1};
    for(int frame=0;frame<200;frame++){
      uint32_t ms=frame*100;
      switch(frame){
        case 30:screen.tap(X[4],Y[4],ms);break;
        case 62:set(data,4,72);break;
        case 97:set(data,4,92);break;
        case 139:set(data,4,4);break;
        case 170:screen.tap(240,240,ms);break;
      }
      screen.draw(pixels,data,ms);
      if(frame>=36&&frame<170&&screen.card!=4)return 3;
      if(frame>=175&&screen.card!=-1)return 3;
      if(fwrite(pixels,sizeof pixels,1,stdout)!=1)return 2;
    }
    return 0;
  }
  if(argc>1&&!strcmp(argv[1],"--projects")){
    // Distinct demo slots, including a commit newer than the work event.
    data.activity[0]={86100,86100,"Gateway Pulse","Gateway Pulse","shipped",1};
    data.activity[2]={86100,86300,"Usage Companigachi","Companigachi Hub","coding",1};
    data.activity[3]={85560,0,"Mesh Monitor","","research",0};
    // Claude 2 has no events. Never borrow another pet's project.
    for(int frame=0;frame<280;frame++){
      uint32_t ms=frame*100;
      switch(frame){
        case 12:screen.tap(X[0],Y[0],ms);break;
        case 55:case 139:case 185:case 226:screen.tap(240,240,ms);break;
        case 62:screen.tap(X[2],Y[2],ms);break;
        case 146:screen.tap(X[3],Y[3],ms);break;
        case 192:screen.tap(X[1],Y[1],ms);break;
        case 233:screen.tap(240,455,ms);break;
        case 243:screen.tap(312,315,ms);break;
        case 252:screen.tap(320,380,ms);break;
        case 257:screen.tap(X[0],Y[0],ms);break;
      }
      screen.draw(pixels,data,ms);
      if(fwrite(pixels,sizeof pixels,1,stdout)!=1)return 2;
    }
    return 0;
  }
  // One full glance cycle at panel cadence, followed by tired and alarm poses.
  if(argc>1&&!strcmp(argv[1],"--grok")){
    screen.tap(X[3],Y[3],0);
    for(int i=0;i<210;i++){
      set(data,3,i<120?18:i<165?72:92);
      screen.draw(pixels,data,i*100);
      if(fwrite(pixels,sizeof pixels,1,stdout)!=1)return 2;
    }
    return 0;
  }
  bool metadata=argc>1&&!strcmp(argv[1],"--index");
  int single=argc>1&&!metadata?atoi(argv[1]):-1;
  if(argc>2&&!strcmp(argv[2],"original"))screen.begin(0,pulse::Screen::OriginalTheme);
  if(argc>2&&!strcmp(argv[2],"project"))
    data.activity[0]={data.serverTime-30,data.serverTime-720,"Aurora Clock","Signal Meter","coding",1};
  int last=-100;
  if(metadata)printf("[");
  for(int frame=0;frame<duration*FPS;frame++){
    uint32_t ms=frame*1000/FPS;
    const int order[]={0,2,3,1,4};
    const int calm[]={41,55,24,36,4},mid[]={71,76,67,73,72},danger[]={93,92,88,97,92},finish[]={41,92,24,68,4};
    for(int j=0;j<5;j++){
      int id=order[j],f=frame-(3+8*j)*FPS;
      if(f==-8)set(data,id,calm[id]);
      if(f==0)screen.tap(X[id],Y[id],ms);
      if(f==54)set(data,id,mid[id]);
      if(f==115)set(data,id,danger[id]);
      if(f==175)set(data,id,finish[id]);
      if(f==196)screen.tap(240,240,ms);
    }
    // The center of the overview opens Clawd as it does on the LCD.
    if(frame==43*FPS)screen.tap(240,225,ms);
    if(frame==44*FPS+10)set(data,1,73);
    if(frame==45*FPS+22)set(data,1,54);
    if(frame==48*FPS)screen.tap(240,240,ms);
    if(frame==48*FPS+15)set(data,1,92);
    if(argc>2){
      if(!strcmp(argv[2],"companion")&&frame==0)screen.tap(240,225,ms);
      if(!strcmp(argv[2],"offline"))data=Snapshot();
      if(!strcmp(argv[2],"settings")&&frame==0){screen.begin(0);screen.tap(240,455,ms);}
    }
    screen.draw(pixels,data,ms);
    if(metadata){
      int current=screen.card>=0&&screen.card<5?(int)screen.readings[screen.card].expression:-1;
      if(current!=last){
        if(last!=-100)printf(",");
        printf("[%d,%d]",frame,current);last=current;
      }
    }else if(single<0||frame==single){
      if(fwrite(pixels,sizeof pixels,1,stdout)!=1)return 2;
      if(frame==single)break;
    }
  }
  if(metadata)printf("]\n");
}
