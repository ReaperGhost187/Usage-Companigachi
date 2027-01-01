#pragma once
#include <stdint.h>

struct Window { int used = -1; int64_t reset = 0; };
struct Account { Window week, session; int64_t observed = 0; char source[24] = ""; };
struct Activity {
  int64_t at=0, shippedAt=0;
  char project[25]="", shipped[25]="", kind[10]="";
  uint16_t shipped7d=0;
};
constexpr int PetCount=5;
struct Snapshot {
  Account a[PetCount];
  Activity activity[PetCount];
  int64_t serverTime = 0;
  uint32_t received = 0;
  bool synced = false, demo = false;
};

namespace pulse {
// Allocate both optional plates once, before the first frame.
void initGlass();
bool glassReady();
enum Mood { unknown = -1, happy, sleepy, hot };
inline Mood mood(int used) {
  return used < 0 ? unknown : used > 85 ? hot : used > 60 ? sleepy : happy;
}
struct Motion {
  int from = -1, target = -1;
  uint32_t when = 0, switched = 0;
  Mood expression=unknown;
  float alarm=0, drowsy=0, prevAlarm=0, prevDrowsy=0;
  void emote(Mood next,uint32_t now);
  float value(uint32_t now) const;
  void track(int amount, uint32_t now);
};
struct Screen {
  // -1 for overview, 0..4 for details, 5 for the companion.
  int card = -1;
  bool closing = false;
  uint32_t changed = 0, opened = 0;
  Motion readings[PetCount];
  bool settingsOpen=false, asleep=false, automatic=false;
  bool projects=true, accountsOpen=false, glass=true;
  uint8_t hidden=0;
  bool visible(int i) const {return i>=0 && i<PetCount && !(hidden & (1u<<i));}
  int count() const;
  int slot(int rank) const;
  uint8_t cycleSeconds=10, sleepMinutes=10, nextCard=0;
  uint32_t lastTouch=0, overviewSince=0;
  void begin(uint32_t now,uint32_t stored=0xffffffffU);
  // Bit 16 is the scene, 17..21 are hidden accounts and 22 is the theme.
  // Older records have no theme bit and open in Liquid Glass.
  static constexpr uint32_t OriginalTheme = 1U<<22;
  uint32_t options() const {
    return (glass?0U:OriginalTheme)|(uint32_t(hidden)<<17)|(projects?0U:0x10000U)|
           (uint32_t(sleepMinutes)<<8)|cycleSeconds;
  }
  void tick(uint32_t now);
  uint8_t brightness(uint32_t now) const;
  void sleep();
  void wake(uint32_t now);
  void tap(int x, int y, uint32_t now);
  void draw(uint16_t* pixels, const Snapshot& state, uint32_t now);
};
void demoData(Snapshot& data, uint32_t now);
}
