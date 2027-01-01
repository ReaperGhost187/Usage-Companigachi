#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <Wire.h>
#include <atomic>
#include "board_lcd.h"
#include "pulse.h"

// Account secrets remain on the collector. This device holds only a LAN read token.
static Snapshot data;
static SemaphoreHandle_t dataLock;
static Preferences prefs;
static String wifiName, wifiPass, hubUrl, readToken;
static bool setupMode = false;
static TaskHandle_t pollTask = nullptr;
static std::atomic<bool> stopPoll{false}, pollStopped{false};
static bool displayReady = false;
static const char* IDS[] = {"claude1", "claude2", "gpt", "x", "gemini"};
static_assert(sizeof(IDS)/sizeof(*IDS)==PetCount);
static pulse::Screen display;
static uint32_t lastDraw=0, savedDisplay=0;
static uint8_t touchAddress=0x5D;
static bool touchFound=false;
static uint32_t frames=0;
static void setBrightness(uint8_t value){
  static uint8_t last=255;
  if(last!=value){lcd_backlight(value);last=value;}
}
static void saveTimers(uint32_t now){
  static uint32_t lastFailure=0;
  if(display.options()==savedDisplay)return;
  if(display.settingsOpen&&now-display.lastTouch<1200)return;
  if(lastFailure&&now-lastFailure<5000)return;
  if(prefs.putUInt("timers",display.options())==sizeof(uint32_t)){
    savedDisplay=display.options();lastFailure=0;
  }else{lastFailure=now;Serial.println("Could not save display timers");}
}
static void frame(){
  lastDraw=millis();
  uint16_t* target=lcd_backbuffer();
  if(!target)return;
  Snapshot snapshot;
  xSemaphoreTake(dataLock,portMAX_DELAY);
  snapshot=data;
  xSemaphoreGive(dataLock);
  lastDraw=millis();
  display.draw(target,snapshot,lastDraw);
  if(lcd_present())frames++;
}
static bool readReg(uint16_t reg,uint8_t* buf,size_t n){Wire.beginTransmission(touchAddress);Wire.write(reg>>8);Wire.write(reg&255);if(Wire.endTransmission(false)!=0)return false;if(Wire.requestFrom((uint8_t)touchAddress,(uint8_t)n)!=n)return false;for(size_t i=0;i<n;i++)buf[i]=Wire.read();return true;}
static bool readTouch(int&x,int&y,bool&down){uint8_t st;if(!readReg(0x814E,&st,1)||!(st&0x80))return false;down=(st&0x0F)>0;if(down){uint8_t p[8];if(!readReg(0x814F,p,8))down=false;else{x=p[1]|(p[2]<<8);y=p[3]|(p[4]<<8);}}Wire.beginTransmission(touchAddress);Wire.write(0x81);Wire.write(0x4E);Wire.write(0);Wire.endTransmission();return true;}
static Window parseWindow(JsonVariantConst j){Window w;if(j["used"].is<int>()){int n=j["used"].as<int>();if(n>=0&&n<=100)w.used=n;}w.reset=j["reset_at"].as<int64_t>();return w;}
static bool acceptSnapshot(JsonDocument& j){
  if(j["schema"]!=1||!j["accounts"].is<JsonObject>()||!j["now"].is<int64_t>())return false;
  Snapshot n;n.serverTime=j["now"].as<int64_t>();n.demo=j["demo"]|false;
  if(n.serverTime<=0)return false;
  n.synced=true;n.received=millis();
  // A project belongs to exactly one pet. Ignore shared records from older hubs.
  for(int i=0;i<PetCount;i++){
    JsonVariantConst src=j["activity"][IDS[i]];
    Activity& a=n.activity[i];
    if(!src.is<JsonObjectConst>()||!src["project"].is<const char*>())continue;
    a.at=src["at"].as<int64_t>();
    if(a.at<=0||a.at>n.serverTime){a.at=0;continue;}
    snprintf(a.project,sizeof a.project,"%.24s",src["project"]|"");
    snprintf(a.kind,sizeof a.kind,"%.9s",src["kind"]|"");
    a.shippedAt=src["shipped_at"].as<int64_t>();
    // A deployment or commit may have happened after the latest work event.
    if(a.shippedAt>0&&a.shippedAt<=n.serverTime)
      snprintf(a.shipped,sizeof a.shipped,"%.24s",src["shipped"]|"");
    else a.shippedAt=0;
    a.shipped7d=src["shipped_7d"].as<uint16_t>();
  }
  for(int i=0;i<PetCount;i++){
    JsonVariantConst a=j["accounts"][IDS[i]];
    if(i==4 && (!a.is<JsonObjectConst>() || (!n.demo && strcmp(a["source"]|"","antigravity"))))continue;
    if(!a.is<JsonObjectConst>())return false;
    n.a[i].week=parseWindow(a["weekly"]);n.a[i].session=parseWindow(a["session"]);
    n.a[i].observed=a["observed_at"].as<int64_t>();
    if(!n.demo && (n.a[i].observed<=0 || n.a[i].observed>n.serverTime)){
      n.a[i].week=Window{};n.a[i].session=Window{};n.a[i].observed=0;
    }
    snprintf(n.a[i].source,sizeof(n.a[i].source),"%s",a["source"]|"");
  }
  xSemaphoreTake(dataLock,portMAX_DELAY);data=n;xSemaphoreGive(dataLock);
  return true;
}
static void pollHub(void*){
  for(;;){
    if(stopPoll.load()){pollStopped.store(true);vTaskSuspend(nullptr);}
    if(WiFi.status()==WL_CONNECTED&&hubUrl.startsWith("http://")){
      HTTPClient http;http.setConnectTimeout(2000);http.setTimeout(3500);
      if(!http.begin(hubUrl+"/v1/usage")){vTaskDelay(pdMS_TO_TICKS(5000));continue;}
      if(!readToken.isEmpty())http.addHeader("Authorization","Bearer "+readToken);
      if(http.GET()==200){
        JsonDocument j;String body=http.getString();
        if(body.length()<12000&&!deserializeJson(j,body))acceptSnapshot(j);
      }
      http.end();
    }else if(!wifiName.isEmpty())WiFi.reconnect();
    ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(WiFi.status()==WL_CONNECTED?30000:5000));
  }
}
static void statusReport(){
  Snapshot snap;xSemaphoreTake(dataLock,portMAX_DELAY);snap=data;xSemaphoreGive(dataLock);
  int count=0;
  for(int i=0;i<PetCount;i++)if(snap.a[i].week.used>=0||snap.a[i].session.used>=0)count++;
  Serial.printf("WiFi: %s | Hub: %s\n",WiFi.status()==WL_CONNECTED?"connected":"offline",hubUrl.isEmpty()?"not configured":"configured");
  Serial.printf("Display: %s card=%d auto=%d cycle=%us sleep=%umin backlight=%u frames=%lu touch=%s\n",
    display.asleep?"asleep":display.settingsOpen?"settings":"awake",display.card,display.automatic,
    display.cycleSeconds,display.sleepMinutes,display.brightness(millis()),(unsigned long)frames,touchFound?"detected":"unknown");
  Serial.printf("Feed: %s readings=%d age=%lus\n",!snap.synced?"waiting":snap.demo?"demo":setupMode?"usb":"hub",
    snap.demo?0:count,(unsigned long)((millis()-snap.received)/1000));
  Serial.printf("Accounts: shown=%d hidden=0x%X menu=%d gemini=%d/%d\n",display.count(),display.hidden,
    display.accountsOpen,snap.a[4].session.used,snap.a[4].week.used);
  Serial.printf("Memory: heap=%lu minimum=%lu psram=%lu\n",(unsigned long)ESP.getFreeHeap(),
    (unsigned long)ESP.getMinFreeHeap(),(unsigned long)ESP.getFreePsram());
  int visible=0,work=0,shipped=0;
  for(int i=0;i<PetCount;i++){
    const auto& item=snap.activity[i];
    if(!item.at||!item.project[0])continue;
    visible++;
    if(strcmp(item.kind,"shipped"))work|=1<<i;
    if((item.shippedAt&&item.shipped[0])||!strcmp(item.kind,"shipped"))shipped|=1<<i;
  }
  Serial.printf("Scene: %s activity=%d work=0x%X shipped=0x%X\n",
    display.projects?"projects":"classic",visible,work,shipped);
  Serial.printf("Theme: %s cache=%s saved=%d uptime=%lus\n",
    display.glass&&pulse::glassReady()?"glass":"original",pulse::glassReady()?"ready":"unavailable",
    display.options()==savedDisplay,(unsigned long)(millis()/1000));
}
static void provision(){
  // A single JSON line over USB serial; never echo password/token. Reset to apply.
  static String line;
  static bool discard=false;
  while(Serial.available()){char ch=Serial.read();if(ch=='\r')continue;if(ch=='\n'){
      if(discard){discard=false;line="";Serial.println("Invalid oversized line");continue;}
      if(line=="STATUS")statusReport();
      else if(line=="SLEEP"){display.sleep();Serial.println("Display asleep");}
      else if(line=="WAKE"){display.wake(millis());Serial.println("Display awake");}
      else if(line=="CLEAR"){
        if(pollTask){
          stopPoll.store(true);xTaskNotifyGive(pollTask);
          uint32_t start=millis();
          while(!pollStopped.load()&&millis()-start<10000)delay(20);
          if(!pollStopped.load()){Serial.println("Collector busy; retry CLEAR");line="";continue;}
        }
        // Use flash storage for the erase, even though normal connections
        // deliberately use RAM storage. No new credentials are written.
        WiFi.persistent(true);
        bool wifiErased=WiFi.mode(WIFI_STA)&&WiFi.disconnect(true,true);
        WiFi.persistent(false);
        bool settingsErased=prefs.clear();
        if(!settingsErased||!wifiErased){
          Serial.println("Configuration reset incomplete; retry CLEAR");line="";continue;
        }
        Serial.println("Configuration cleared; restarting");delay(200);ESP.restart();
      }
      else {
        JsonDocument j;
        if(!deserializeJson(j,line)){
          if(setupMode&&acceptSnapshot(j)){Serial.println("Snapshot accepted");line="";continue;}
          if(j["ssid"].is<const char*>()&&j["hub"].is<const char*>()){
            String u=j["hub"].as<String>();
            // TLS is not yet supported. Never silently use an unverified HTTPS connection.
            if(u.startsWith("http://")){
              while(u.endsWith("/"))u.remove(u.length()-1);
              prefs.putString("ssid",j["ssid"].as<String>());prefs.putString("pass",j["password"]|"");
              prefs.putString("hub",u);prefs.putString("token",j["read_token"]|"");
              Serial.println("Configuration saved; restarting");delay(200);ESP.restart();
            }
          }
        }
        Serial.println("Invalid configuration");
      }
      line="";
    }else if(!discard){if(line.length()<4096)line+=ch;else{line="";discard=true;}}}
}
void setup(){
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);prefs.begin("usagepulse",false);wifiName=prefs.getString("ssid","");wifiPass=prefs.getString("pass","");hubUrl=prefs.getString("hub","");readToken=prefs.getString("token","");setupMode=wifiName.isEmpty()||hubUrl.isEmpty();
  dataLock=xSemaphoreCreateMutex();if(!lcd_begin()){Serial.println("LCD initialization failed; check OPI PSRAM");return;}displayReady=true;
  if(!setupMode){WiFi.persistent(false);WiFi.mode(WIFI_STA);WiFi.begin(wifiName.c_str(),wifiPass.c_str());xTaskCreatePinnedToCore(pollHub,"usage-poll",8192,nullptr,1,&pollTask,0);}
  else pulse::demoData(data,millis());
  uint8_t product[4]={};
  touchFound=readReg(0x8140,product,4);
  if(!touchFound){
    touchAddress=0x14;touchFound=readReg(0x8140,product,4);
    if(!touchFound)touchAddress=0x5D;
  }
  pulse::initGlass();
  if(!pulse::glassReady())Serial.println("Glass cache unavailable. Using Original.");
  display.begin(millis(),prefs.getUInt("timers",0xffffffffU));
  savedDisplay=display.options();
  frame();setBrightness(75);Serial.println("Usage Companigachi ready. Send STATUS or a JSON configuration line.");
}

void loop(){
  provision();
  if(!displayReady){delay(100);return;}
  static bool prev=false;
  static uint32_t lastTouchPoll=0;
  uint32_t now=millis();
  bool pressed=false;
  if(now-lastTouchPoll>=(display.asleep?30U:12U)){
    lastTouchPoll=now;
    int x=0,y=0;bool down=false;
    if(readTouch(x,y,down)){
      if(down&&!prev){display.tap(x,y,now);pressed=true;}
      prev=down;
    }
  }
  display.tick(now);
  saveTimers(now);
  if(display.asleep){setBrightness(0);delay(10);return;}
  if(pressed||now-lastDraw>=33)frame();
  setBrightness(display.brightness(millis()));
  delay(2);
}
