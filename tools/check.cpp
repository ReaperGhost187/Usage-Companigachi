// Native checks for the on-device state machine and framebuffer. Standard C++17.
#include "pulse.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <algorithm>

using namespace pulse;
static constexpr int count=5, all=(1<<count)-1;
struct Point { int x,y; };
// Physical centers in visible account order. The one-account layout draws
// detail directly and needs no opening tap.
static constexpr Point centers[6][5]={
  {},{},
  {{129,226},{351,226}},
  {{240,145},{134,317},{346,317}},
  {{149,149},{331,149},{149,331},{331,331}},
  {{148,119},{332,119},{96,282},{384,282},{240,350}}
};
static void openFive(Screen& p,int id,uint32_t now){
  const auto& at=centers[5][id];p.tap(at.x,at.y,now);
  assert(p.card==id);
}
static uint16_t guard[480*480+128];
static uint16_t* pixels=guard+64;
static void draw(Screen& p,const Snapshot& s,uint32_t at) {
  std::fill(guard, guard+64, 0xabab);
  std::fill(pixels+480*480, pixels+480*480+64, 0xbaba);
  p.draw(pixels,s,at);
  for(int i=0;i<64;i++)assert(guard[i]==0xabab&&pixels[480*480+i]==0xbaba);
  assert(!pixels[0]&&!pixels[479]&&!pixels[479*480]&&!pixels[480*480-1]);
}
static constexpr uint32_t settings(uint32_t seconds,uint32_t minutes,unsigned hidden=0){
  return (hidden<<17)|(minutes<<8)|seconds;
}
static void checkRotation(){
  Screen p;p.begin(0);
  assert(p.options()==settings(10,10)&&p.brightness(0)==75);
  p.tap(2,2,8000); // Off the glass. It must not restart either timer.
  p.tick(9999);assert(p.card==-1&&!p.settingsOpen);
  uint32_t start=10000;
  for(int i=0;i<count;i++){
    p.tick(start);assert(p.automatic&&p.card==i&&!p.closing);
    p.tick(start+9999);assert(p.card==i&&!p.closing);
    p.tick(start+10000);assert(p.closing);
    p.tick(start+10440);assert(p.card==-1&&!p.closing);
    p.tick(start+10649);assert(p.card==-1);
    if(i!=count-1)start+=10650;
  }
  p.tick(start+19440);assert(p.card==-1);
  p.tick(start+21000);assert(p.automatic&&p.card==0);
  p.tap(240,240,start+22000);
  p.tick(start+22650);assert(p.card==-1&&!p.automatic);
  p.tick(start+31000);assert(p.card==-1);
  p.tick(start+33000);assert(p.automatic&&p.card>=0);

  // Automatic navigation must never count as human activity.
  Screen idle;idle.begin(0);
  for(uint32_t at=0;at<600000;at+=100){
    idle.tick(at);assert(!idle.asleep);
  }
  assert(idle.brightness(599900)<75);
  idle.tick(600000);assert(idle.asleep&&idle.brightness(600000)==0);
  idle.tick(620000);assert(idle.asleep);
  idle.tap(148,119,620001); // First tap over an account only wakes the panel.
  assert(!idle.asleep&&idle.card==-1&&!idle.settingsOpen&&!idle.automatic);
  idle.tick(621001);assert(idle.brightness(621001)==75);
  openFive(idle,0,621002);assert(!idle.automatic);
}
static void checkSettings(const Snapshot& s){
  Screen p;
  for(unsigned seconds:{0,5,10,15,20,30})for(unsigned minutes:{0,1,2,5,10,15,30,60}){
    Screen saved;saved.begin(0,settings(seconds,minutes));
    assert(saved.glass&&!saved.hidden&&saved.projects&&saved.options()==settings(seconds,minutes));
    // Pre-toggle settings have only timer fields and the Classic bit.
    saved.begin(0,settings(seconds,minutes)|0x10000U);
    assert(saved.glass&&!saved.hidden&&!saved.projects&&saved.options()==(settings(seconds,minutes)|0x10000U));
  }
  for(uint32_t invalid:{0xffffffffU,settings(11,10),settings(10,61),settings(5,1)|0xC00000U}){
    Screen saved;saved.begin(0,invalid);
    assert(saved.glass&&!saved.hidden&&saved.options()==settings(10,10));
  }
  for(unsigned mask=0;mask<all;mask++)for(unsigned scene:{0U,0x10000U}){
    const uint32_t legacy=settings(15,30,mask)|scene;
    Screen upgraded;upgraded.begin(0,legacy);
    assert(upgraded.glass&&upgraded.options()==legacy);
    upgraded.tap(240,444,100);upgraded.tap(312,98,200);upgraded.tap(312,98,300);
    assert(upgraded.settingsOpen&&!upgraded.accountsOpen&&!upgraded.glass);
    assert(upgraded.options()==(legacy|(1U<<22)));
    upgraded.tap(320,380,400);assert(!upgraded.settingsOpen);
    upgraded.sleep();upgraded.wake(500);assert(!upgraded.glass);
    Screen restored;restored.begin(0,upgraded.options());
    assert(!restored.glass&&restored.options()==upgraded.options());
    restored.tap(240,444,100);restored.tap(168,98,200);
    assert(restored.glass&&restored.options()==legacy);
  }
  puts("Both themes persisted independently across 31 account masks, two scenes and sleep/wake.");
  Screen empty;empty.begin(0,settings(10,10,all));
  assert(empty.hidden!=all); // Even corrupt settings must leave a way to recover.
  p.begin(0);p.tap(240,444,500);assert(p.settingsOpen);
  draw(p,s,12000);assert(p.settingsOpen&&p.card==-1&&!p.automatic);
  p.tap(240,162,12500);assert(p.options()==settings(10,10)); // Value label.
  p.tap(92,162,13000);p.tap(388,272,13500);
  assert(p.options()==settings(5,15));
  p.tap(388,162,14000);p.tap(92,272,14500);
  assert(p.options()==settings(10,10));
  p.tap(92,162,15000);p.tap(320,380,15500);
  assert(!p.settingsOpen&&p.card==-1&&!p.asleep);
  p.tick(20499);assert(p.card==-1);
  p.tick(20500);assert(p.card==0&&p.automatic);

  Screen disable;disable.begin(0,settings(5,1));
  disable.tap(240,444,500);disable.tap(92,162,1000);disable.tap(92,272,1500);
  disable.tap(320,380,2000);assert(disable.options()==settings(0,0));
  Screen off;off.begin(0,disable.options());
  off.tick(86400000);assert(!off.asleep&&off.card==-1&&off.brightness(86400000)==75);
  off.tap(240,444,86400100);off.tap(160,380,86400600);
  assert(off.asleep&&off.brightness(86400600)==0);
  off.tap(240,444,86401100);assert(!off.asleep&&!off.settingsOpen&&off.card==-1);
  assert(off.options()==settings(0,0));

  Screen menu;menu.begin(0,settings(5,1));
  menu.tap(240,444,3000);
  menu.tick(62999);assert(menu.settingsOpen&&!menu.asleep);
  menu.tick(63000);assert(menu.asleep);
}
static void checkIdleRollover(){
  // Both deadlines cross millis() rollover. Sleep wins over a slideshow change.
  uint32_t origin=UINT32_MAX-5000U;
  Screen p;p.begin(origin,settings(30,1));
  p.tick(origin+29999U);assert(p.card==-1&&!p.asleep);
  p.tick(origin+30000U);assert(p.card==0&&p.automatic);
  p.tick(origin+58800U);assert(p.brightness(origin+58800U)==75);
  p.tick(origin+59400U);
  auto dim=p.brightness(origin+59400U);assert(dim>0&&dim<75);
  p.tick(origin+60000U);assert(p.asleep&&p.brightness(origin+60000U)==0);
  p.tap(384,282,origin+60500U);assert(!p.asleep&&p.card==-1&&!p.automatic);
  p.tick(origin+90499U);assert(p.card==-1);
  p.tick(origin+90500U);assert(p.card==0&&p.automatic);

  // A reduced tour across rollover must skip hidden leading and trailing slots.
  Screen reduced;reduced.begin(origin,settings(5,1,0b10101));
  reduced.tick(origin+5000U);assert(reduced.automatic&&reduced.card==1);
  reduced.tick(origin+10000U);assert(reduced.closing);
  reduced.tick(origin+10440U);assert(reduced.card==-1);
  reduced.tick(origin+10650U);assert(reduced.card==3);
  reduced.tick(origin+60000U);assert(reduced.asleep);
  reduced.tap(240,444,origin+61000U);assert(!reduced.settingsOpen&&!reduced.asleep);
  reduced.tick(origin+66000U);assert(reduced.card==1&&reduced.hidden==0b10101);
}
static void checkMasks(){
  Snapshot base;demoData(base,0);
  base.demo=false;base.synced=true;base.received=0;
  for(auto& item:base.activity)item=Activity{};
  for(int id=0;id<count;id++){
    base.a[id].observed=base.serverTime;
    base.a[id].week={20+id*8,base.serverTime+7*86400};
    base.a[id].session={10+id,base.serverTime+5*3600};
  }
  static uint16_t reference[480*480];
  for(unsigned visible=1;visible<=all;visible++){
    const unsigned hidden=all^visible;
    int ids[count]={},n=0;
    for(int id=0;id<count;id++)if(visible&(1U<<id))ids[n++]=id;
    // Construct the mask through the actual UI and save it with Classic and
    // nondefault timers. Reopening Accounts must permit re-enabling every row.
    Screen menu;menu.begin(0,settings(20,15)|0x10000U);
    auto tap=[&](int x,int y){menu.tap(x,y,menu.lastTouch+250U);};
    tap(240,444);assert(menu.settingsOpen&&!menu.accountsOpen);
    tap(240,58);assert(menu.accountsOpen);
    for(int i=0;i<count;i++)if(hidden&(1U<<i))tap(240,103+i*62);
    if(n==1)tap(240,103+ids[0]*62); // Can't turn off the last visible account.
    assert(menu.accountsOpen&&menu.hidden==hidden);
    draw(menu,base,menu.lastTouch+1U);
    tap(240,420);assert(!menu.accountsOpen&&menu.settingsOpen);
    tap(320,380);assert(!menu.settingsOpen&&!menu.accountsOpen&&!menu.asleep);
    assert(menu.options()==(settings(20,15,hidden)|0x10000U));
    Screen restored;restored.begin(0,menu.options());
    assert(restored.hidden==hidden&&!restored.projects&&restored.options()==menu.options());
    tap(240,444);tap(240,58);
    for(int i=0;i<count;i++)if(hidden&(1U<<i))tap(240,103+i*62);
    assert(menu.hidden==0&&menu.accountsOpen);

    // Compare against a copy with identical visible state but no data for any
    // disabled account. Changing a hidden project must not turn on scenery,
    // change the online indicator, or let a hidden high quota affect a card.
    Snapshot occupied=base,absent=base;
    for(int i=0;i<count;i++)if(hidden&(1U<<i)){
      occupied.a[i].week.used=99;
      occupied.activity[i]={base.serverTime,base.serverTime,"Hidden work","Hidden ship","coding",1};
      absent.a[i]=Account{};
    }
    auto compare=[&](const Screen& view,uint32_t at){
      Screen a=view,b=view;
      draw(a,occupied,at);std::copy(pixels,pixels+480*480,reference);
      draw(b,absent,at);assert(std::equal(pixels,pixels+480*480,reference));
    };
    Screen home;home.begin(0,settings(5,0,hidden));
    Screen companion=home;companion.tap(240,35,100);assert(companion.card==5);
    compare(companion,1200);
    // The visible Claude with more usage is selected on the title screen.
    // With neither Claude enabled, the first enabled account is used.
    const int chosen=visible&2U?1:ids[0];
    Snapshot focused=base;focused.a[chosen].week.used=99;
    draw(companion,focused,1200);
    assert(!std::equal(pixels,pixels+480*480,reference));
    compare(home,1200);
    if(n==1){
      // The single enabled pet is the foreground, even though card stays -1.
      Snapshot high=base;high.a[ids[0]].week.used=98;
      Screen only=home;draw(only,high,1200);
      assert(only.card==-1&&!std::equal(pixels,pixels+480*480,reference));
      assert(only.readings[ids[0]].expression==pulse::hot);
      for(uint32_t t:{5000U,65000U,86400000U}){
        only.tick(t);assert(only.card==-1&&!only.automatic&&!only.closing);
      }
      only.tap(240,444,86401000U);assert(only.settingsOpen);
    }else{
      for(int j=0;j<n;j++){
        Screen detail=home;
        Point at=centers[n][j];
        detail.tap(at.x,at.y,100);assert(detail.card==ids[j]&&!detail.automatic);
        compare(detail,1200);
        detail.tap(240,240,1400);detail.tick(1900);
        assert(detail.card==-1&&!detail.closing&&!detail.automatic&&detail.hidden==hidden);
      }
      uint32_t start=5000;
      for(int j=0;j<n;j++){
        home.tick(start-1);assert(home.card==-1);
        home.tick(start);assert(home.automatic&&home.card==ids[j]);
        home.tick(start+5000);assert(home.closing);
        home.tick(start+5440);assert(home.card==-1&&!home.closing);
        if(j+1<n)start+=5650;
      }
      assert(!home.automatic);
      home.tick(start+10439);assert(home.card==-1);
      home.tick(start+10440);assert(home.automatic&&home.card==ids[0]);
      home.tap(240,240,start+11440);home.tick(start+11940);
      assert(home.card==-1&&!home.automatic&&home.hidden==hidden);
    }
  }
  Screen nested;nested.begin(0,settings(5,1));
  nested.tap(240,444,500);nested.tap(240,58,1000);nested.tap(240,103,1500);
  nested.tick(61499);assert(nested.accountsOpen&&!nested.asleep);
  nested.tick(61500);assert(nested.asleep);
  nested.tap(240,444,62000);
  assert(!nested.asleep&&!nested.accountsOpen&&!nested.settingsOpen&&nested.hidden==1);
  puts("All 31 visibility masks, tap targets, settings, hidden data isolation, reduced tours and solo mode passed.");
}
static void checkProjects(){
  Snapshot s;demoData(s,0);
  Screen p;p.begin(0,settings(15,30));assert(p.projects);
  p.tap(240,444,50);p.tap(312,315,200);
  assert(!p.projects&&p.options()==(0x10000U|settings(15,30)));
  Screen saved;saved.begin(300,p.options());assert(!saved.projects);
  saved.tap(240,444,350);saved.tap(168,315,400);
  assert(saved.projects&&saved.options()==settings(15,30));
  static uint16_t reference[480*480];
  Screen a,b;
  a.begin(0,0);b.begin(0,0x10000U);
  openFive(a,0,0);openFive(b,0,0);
  draw(a,s,1500);std::copy(pixels,pixels+480*480,reference);
  draw(b,s,1500);assert(std::equal(pixels,pixels+480*480,reference));
  s.activity[4]={1,1,"Usage Companigachi","Usage Companigachi","shipped",1};
  draw(b,s,1500);assert(std::equal(pixels,pixels+480*480,reference));
  // Gemini owns the fifth slot. Another visible pet gets the empty-project
  // scene, never Gemini's project name or release.
  draw(a,s,1500);assert(!std::equal(pixels,pixels+480*480,reference));
  for(int y=0;y<480;y++)for(int x=0;x<480;x++){
    if(y>=300||(x-240)*(x-240)+(y-240)*(y-240)>200*200)
      assert(reference[480*y+x]==pixels[480*y+x]);
  }
  std::copy(pixels,pixels+480*480,reference);
  s.activity[2]={1,0,"Another account","","coding",0};
  s.activity[4]=Activity{};
  draw(a,s,1500);assert(std::equal(pixels,pixels+480*480,reference)); // Same empty-slot caption.
  s.activity[0]={1,0,"WWWWWWWWWWWWWWWWWWWWWWWW","","coding",0};
  for(int ms=0;ms<=11000;ms+=100)draw(a,s,ms);
  Screen o,c;o.begin(0,0);c.begin(0,0x10000U);
  draw(o,s,1000);std::copy(pixels,pixels+480*480,reference);
  draw(c,s,1000);assert(std::equal(pixels,pixels+480*480,reference));

  // Compare the top action/age caption and the project name independently
  // against a single-event render. A later commit cannot reset the work age.
  s.serverTime=50000;
  s.activity[4]={49999,49999,"Gemini work","Gemini work","shipped",1};
  const Activity pair={48800,49880,"Build Desk","Radio Hub","coding",1};
  const Activity work={48800,0,"Build Desk","","coding",0};
  const Activity ship={49880,49880,"Radio Hub","Radio Hub","shipped",1};
  auto checkPage=[&](const Activity& events,const Activity& expected,int at,int tour=0,int slot=0){
    Screen page;page.begin(0,settings(tour,0));
    int start=tour*1000;
    if(tour)page.tick(start);
    else openFive(page,slot,start);
    assert(page.card==slot);
    s.activity[slot]=expected;
    draw(page,s,start+at);std::copy(pixels,pixels+480*480,reference);
    s.activity[slot]=events;
    draw(page,s,start+at);
    for(int row:{70,267}){
      int offset=row*480;
      assert(std::equal(pixels+offset,pixels+offset+22*480,reference+offset));
    }
  };
  checkPage(pair,work,1400);
  checkPage(pair,ship,6500);
  checkPage(pair,work,1400,0,4);
  checkPage(pair,ship,6500,0,4);
  checkPage(pair,work,11200);
  checkPage(pair,work,1550,5);
  checkPage(pair,ship,3850,5);
  checkPage(pair,ship,4900,5);
  checkPage(pair,ship,9800,10);
  checkPage(ship,ship,7400);
  checkPage({48800,50001,"Build Desk","Invalid","coding",0},work,6600);
  checkPage({48800,49880,"Radio Hub","Radio Hub","coding",1},ship,6500);
  checkPage(pair,{48800,0,"Build Desk","","working",0},1500); // Both have aged to LAST ACTIVE.
  checkPage({49900,49880,"Build Desk","Radio Hub","coding",1},ship,6600);
  s.activity[0]=work;
  draw(a,s,6500);std::copy(pixels,pixels+480*480,reference);
  s.activity[0]=pair;
  draw(a,s,6500);
  for(int row:{70,267}){
    int offset=row*480;
    assert(!std::equal(pixels+offset,pixels+offset+22*480,reference+offset));
  }
  puts("Independent work and release ages, slot isolation, short tours, fallback, Classic and dashboard passed.");
}
// Check rendered pixels as well as the motion curves. A slope baked into the
// lens texture would otherwise survive a correct zero-angle pose.
static void checkGrokEyes(){
  Snapshot s;demoData(s,0);s.a[3].week.used=18;
  Screen p;p.begin(0,0);openFive(p,3,0);
  for(int ms:{800,1600,3100,4900,6900}){
    draw(p,s,ms);
    int side=ms==1600?-1:ms==4900?1:0;
    int middle=240+21*side;
    for(int sign:{-1,1}){
      int count=0;double x=0,y=0,xy=0,yy=0;
      for(int j=144;j<204;j++){
        int lo=480,hi=0;
        for(int i=middle+sign*28-15;i<=middle+sign*28+15;i++){
          int c=pixels[480*j+i];
          if(c==pixels[240*480+40]||(c>>11)>11||((c>>5)&63)>32)continue;
          lo=std::min(lo,i);hi=std::max(hi,i);
        }
        // Fit the outline, independent of the bright catchlights inside.
        if(hi-lo<7)continue;
        double mid=(hi+lo)*.5;
        ++count;x+=mid;y+=j;xy+=mid*j;yy+=j*j;
      }
      assert(count>17);
      double slope=(count*xy-x*y)/(count*yy-y*y);
      if(!side)assert(slope>-.055&&slope<.055);
      else assert(slope*side<-.065);
    }
  }
  puts("Grok lenses are vertical at rest and tilt in opposite directions for side glances.");
}
static void checkThemeRendering(){
  Snapshot demo,waiting;demoData(demo,0);
  static uint16_t glass[480*480];
  for(unsigned mask=0;mask<all;mask++){
    Screen p;p.begin(0,settings(0,0,mask));
    draw(p,demo,1000);assert(glassReady());
    std::copy(pixels,pixels+480*480,glass);
    p.tap(240,451,1001);p.tap(312,98,1002);p.tap(320,380,1003);
    assert(!p.glass&&!p.settingsOpen);
    Screen original;original.begin(0,p.options());
    draw(original,demo,1000);
    assert(!std::equal(pixels,pixels+480*480,glass));
    // Change the cached tints to offline, then restore the same demo frame.
    Screen offline;offline.begin(0,settings(0,0,mask));draw(offline,waiting,1000);
    original.tap(240,451,1001);original.tap(168,98,1002);original.tap(320,380,1003);
    Screen restored;restored.begin(0,original.options());draw(restored,demo,1000);
    assert(std::equal(pixels,pixels+480*480,glass));
  }
  puts("Original and Liquid Glass renders differ and recover after offline frames for all 31 layouts.");
}
int main(int argc, char** argv){
  checkThemeRendering();
  checkProjects();
  checkGrokEyes();
  assert(mood(-1)==unknown&&mood(0)==happy&&mood(60)==happy);
  assert(mood(61)==sleepy&&mood(85)==sleepy&&mood(86)==hot&&mood(100)==hot);
  Snapshot s;demoData(s,0);Screen p;draw(p,s,0);
  assert(s.demo&&p.card==-1&&p.readings[0].target==41&&p.readings[1].target==92);
  p.tap(2,2,23);assert(p.card==-1);
  for(int i=0;i<=count;i++){
    uint32_t t=2000*i+100;
    if(i==count)p.tap(240,225,t);else openFive(p,i,t);
    assert(p.card==i);
    for(int j=0;j<800;j+=17)draw(p,s,t+j);
    p.tap(240,240,t+800);
    for(int j=0;j<600;j+=17)draw(p,s,t+800+j);
    assert(!p.closing&&p.card==-1);
  }
  for(int i=-1;i<=100;i++){
    Snapshot state;demoData(state,0);state.a[0].session.used=-1;state.a[0].week.used=i;
    Screen trial;openFive(trial,0,0);draw(trial,state,2000);
    assert(trial.readings[0].expression==mood(i));
    int red=0;
    for(int j=0;j<480*480;j++){
      int x=j%480-240, y=j/480-240;
      if(x*x+y*y<210*210) continue;
      int c=pixels[j];
      if((c>>11)>28&&((c>>5)&63)<27&&(c&31)>6)red++;
    }
    assert((i>85)==(red>400));
    if(argc>1&&(i==0||i==100||i==60||i==85||i==86)){
      char path[64];snprintf(path,sizeof path,"quota%d.raw",i);
      FILE* file=fopen(path,"wb");assert(file);
      fwrite(pixels,sizeof(*pixels),480*480,file);fclose(file);
    }
  }
  Screen off;Snapshot absent;draw(off,absent,20);assert(off.readings[0].expression==unknown);
  s.demo=false;draw(off,s,181000);assert(off.readings[1].expression==unknown);
  Screen stale;s.received=100;s.a[0].week.reset=2;draw(stale,s,4100);
  assert(stale.readings[0].expression==unknown&&stale.readings[1].expression==hot);
    Snapshot invalid=s;invalid.a[1].observed=0;Screen noTime;
    draw(noTime,invalid,4100);assert(noTime.readings[1].expression==unknown);
    invalid.a[1].observed=invalid.serverTime+10000;Screen future;
    draw(future,invalid,4100);assert(future.readings[1].expression==unknown);
  Screen wrap;openFive(wrap,0,UINT32_MAX-155);draw(wrap,s,602);
  wrap.tap(240,240,603);draw(wrap,s,1122);assert(wrap.card==-1);
  Motion jump;jump.track(30,UINT32_MAX-500);jump.track(92,UINT32_MAX-300);
  assert(jump.value(200)>30&&jump.value(200)<92&&jump.value(780)==92);
  checkRotation();checkSettings(s);checkIdleRollover();checkMasks();
  puts("Idle slideshow, menu controls, saved options, sleep, wake and timer rollover passed.");
  puts("All 102 quota values, thresholds, ring colors, touch routes, stale/offline, rollover and guard checks passed.");
}
