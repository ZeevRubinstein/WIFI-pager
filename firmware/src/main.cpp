#include <Arduino.h>
#include <memory>
#include <SPI.h>
#include <esp32-hal-matrix.h>
#include <soc/gpio_sig_map.h>
#include "display.h"
#include <Preferences.h>
#include <esp_sleep.h>
#include <driver/rtc_io.h>
#include "config.h"
#include "transport.h"
#include "keys.h"
#include "power_control.h"
#include "power_monitor.h"
#include "off_control.h"

PagerDisplay lcd(&SPI,Board::ChipSelect,Board::DataCommand,Board::Reset);
Preferences nv;
JsonDocument config;
QueueHandle_t inputEvents;
enum class Screen { Home, Page, Confirm, Settings, Networks, Profile, Forget, Ssid, Password, Power, Recovery };
Screen screen=Screen::Home;
int menu=0,profilePos=0,cursor=0,frame=0,frames=0,choices=0,shown=-1;
String page,shownId,outId,editSSID,editText,notice,service,line;
int outChoice=0;
uint8_t lastBitmap[Board::FrameBytes];
bool busy=false,dirty=true,dark=false,overflow=false,storageOK=false,suppressGesture=false,serviceOK=false,corruptQueue=false;
bool restarting=false,goingOff=false;
uint32_t lastTouch=0,motorAt=0,issueAt=0,noticeAt=0,restartAt=0;
Link oldLink=Link::Setup;
int oldProfile=-1;
const char* const menuItems[]={"Networks","Power off","USB setup / recovery"};
bool configured() {return config["url"].is<const char*>();}
JsonArrayConst networks() {return config["networks"].as<JsonArrayConst>();}
int numNetworks() {return networks().size();}
String ssid(int at) {return networks()[at]["ssid"].as<String>();}
void show(Screen s) {screen=s;notice="";dirty=true;}
void tell(const String& s) {notice=s;noticeAt=millis();dirty=true;}
void wakeScreen() {lcd.wakePanel();dark=false;lastTouch=millis();dirty=true;}
bool consumeWakeGesture() {
  if (dark) {wakeScreen();suppressGesture=true;return true;}
  return suppressGesture;
}
void idleScreen(uint32_t now,bool keysReleased) {
  if (!dark && now-lastTouch>30000 && keysReleased) {lcd.sleepPanel();dark=true;}
}
void retryNow() {issueAt=millis()-3000;}
bool hasFrame() {return shown==frame && shownId==page && !page.isEmpty();}
bool isChoice() {return frame>=frames-choices;}
void restartSoon() {restarting=true;restartAt=millis();wakeScreen();}
void putLine(int y,const String& text,int size=2) {
  lcd.setTextSize(size);lcd.setCursor(8,y);lcd.print(text);
}
void footer(const char* text) {
  lcd.fillRect(0,209,320,31,ST77XX_WHITE);lcd.drawFastHLine(8,209,304,ST77XX_BLACK);
  putLine(220,text,1);
}
String linkText() {
  switch(connection()) {
    case Link::Setup:return "Setup needed";
    case Link::NoNetworks:return "No saved networks";
    case Link::Joining:return "Finding Wi-Fi";
    case Link::Clock:return "Wi-Fi up; syncing time";
    case Link::Ready:return service.length()?service:(serviceOK?"Connected":"Contacting API");
  }
  return "";
}
String displaySSID(const String& s) {
  // The local GFX font is ASCII. Hex preserves exact bytes for names the font cannot draw.
  String out;
  for (unsigned i=0;i<s.length();++i) {
    uint8_t c=s[i];if (c==92) out+="\\\\";else if (c<128) out+=(char)c;
    else {char h[5];snprintf(h,sizeof(h),"\\x%02X",c);out+=h;}
  }
  return out;
}
void displayFrame() {
  uint16_t pixels[320];
  lcd.startWrite();
  lcd.setAddrWindow(0,0,320,240);
  for (int y=0;y<240;y++) {
    const uint8_t* row=lastBitmap+y*40;
    for (int x=0;x<320;x++) pixels[x]=(row[x/8]&(0x80>>(x%8)))?ST77XX_BLACK:ST77XX_WHITE;
    lcd.writePixels(pixels,320);
  }
  lcd.endWrite();
}
void drawContent() {
  if (!restarting && !goingOff && (screen==Screen::Page||screen==Screen::Confirm) && hasFrame()) {
    displayFrame();
    if (screen==Screen::Confirm) footer("OK Send this reply     Back Cancel");
    else if (isChoice()) footer("< > Choose      OK Review      Back Inbox");
    if (notice.length()) footer(notice.c_str());
    return;
  }
  lcd.fillScreen(ST77XX_WHITE);
  if (restarting) {putLine(30,"Saved. Restarting...");return;}
  if (goingOff) {putLine(30,"Powering off");putLine(65,"Press Back to wake.");return;}
  String name,detail,extra,hint;
  switch(screen) {
    case Screen::Home:
      name="Wi-Fi pager";
      detail=outId.length()?"Reply queued":page.length()?"Page waiting":!configured()?"Set up via USB-C":(serviceOK && service.isEmpty() && connection()==Link::Ready)?"Inbox empty":"Inbox";
      extra=linkText();
      hint="OK Open     Hold Back: settings";break;
    case Screen::Page:
    case Screen::Confirm:
      name="Opening page";detail=linkText();extra="Retrying automatically";
      hint="Back Inbox   Hold Back: settings";break;
    case Screen::Settings:
      name="Settings";detail=menuItems[menu];
      extra=String(menu+1)+" / 3";hint="< > Choose     OK Select     Back";break;
    case Screen::Networks:
      name="Wi-Fi networks";detail=profilePos==numNetworks()?"Add network":String(profilePos+1)+". "+displaySSID(ssid(profilePos));
      extra=String(numNetworks())+" / 10 saved";hint="< > Browse     OK Select     Back";break;
    case Screen::Profile:
      name="Network "+String(profilePos+1);detail=displaySSID(ssid(profilePos));extra=menu==0?"Change password":"Forget network";hint="< > Choose     OK Select     Back";break;
    case Screen::Forget:
      name="Forget network "+String(profilePos+1)+"?";detail=displaySSID(ssid(profilePos));extra="Other profiles stay saved.";
      hint="OK Forget      Back Cancel";break;
    case Screen::Recovery:
      name="USB setup / recovery";detail="Connect USB-C data cable.";
      extra="Run provision.py on host.";hint="OK or Back: settings";break;
    case Screen::Power:
      name="Power off?";detail=outId.length()?"Queued reply stays saved.":"Paging pauses while off.";
      extra="Press Back to wake.";hint="OK Power off   Back Cancel";break;
    case Screen::Password:
    case Screen::Ssid: {
      putLine(8,screen==Screen::Ssid?"Network name":"Wi-Fi password");
      String preview=editText;
      if (screen==Screen::Password) for (int i=0;i<(int)preview.length();i++) preview.setCharAt(i,'*');
      putLine(44,preview.substring(preview.length()>23?preview.length()-23:0)+"_");
      for (int i=0;i<95;i++) {
        int x=10+(i%19)*16,y=86+(i/19)*20;
        if (i==cursor) {lcd.fillRect(x-2,y-2,14,17,ST77XX_BLACK);lcd.setTextColor(ST77XX_WHITE);}
        lcd.setCursor(x,y);lcd.setTextSize(1);
        if (i==0) lcd.drawRect(x,y+3,8,5,i==cursor?ST77XX_WHITE:ST77XX_BLACK);
        else lcd.print(char(i+32));
        lcd.setTextColor(ST77XX_BLACK);
      }
      putLine(192,notice.length()?notice:"OK type / Back erase / hold Back cancel",1);
      footer("Hold OK: finish    < > move / hold scroll");return;
    }
  }
  putLine(10,name);lcd.drawFastHLine(8,35,304,ST77XX_BLACK);
  if (screen==Screen::Networks || screen==Screen::Profile || screen==Screen::Forget) {
    for (unsigned n=0;n<detail.length();n+=49) putLine(54+(n/49)*15,detail.substring(n,n+49),1);
  } else putLine(54,detail);
  putLine(121,extra,1);if (notice.length()) putLine(165,notice,1);
  footer(hint.c_str());
}
void draw() {
  if (dark) return;
  drawContent();
  lcd.finishFrame();
  dirty=false;
}
const char* saveConfig(JsonDocument& candidate) {
  const char* err=validateConfig(candidate);
  if (err) return err;
  if (outId.length() && candidate["url"].as<String>()!=config["url"].as<String>()) return "Send queued reply before changing API";
  String data;
  serializeJson(candidate,data);
  if (!storageOK || nv.putBytes("cfg_e",data.c_str(),data.length()+1)!=data.length()+1) return "Storage write failed";
  restartSoon();return nullptr;
}
const char* changeNetwork(const String& name,const String& password,bool remove) {
  if (!configured()) return "Set up server via USB first";
  JsonDocument c; c.set(config);
  auto profiles=c["networks"].as<JsonArray>();
  int i=profileIndex(profiles,name);
  if (remove) {
    if (i<0) return "Network not found";
    profiles.remove(i);
  } else {
    if (i<0 && profiles.size()>=10) return "All ten slots are full";
    JsonObject entry=i>=0?profiles[i].as<JsonObject>():profiles.add<JsonObject>();
    entry["ssid"]=name;entry["password"]=password;
  }
  return saveConfig(c);
}
void usbReply(const char* error, bool inventory=false) {
  JsonDocument reply;
  reply["ok"]=!error;
  if (error) reply["error"]=error;
  if (inventory) {
    reply["version"]="F";reply["configured"]=configured();reply["connection"]=linkText();
    reply["usbPower"]=usbPowerPresent();reply["chargeMode"]=chargeModeName();
    const auto power=readPowerTelemetry();
    const bool voltageValid=powerTelemetryFresh(power,millis());
    reply["voltageValid"]=voltageValid;reply["adcCalibrated"]=bool(power.calibrated);
    reply["batteryAdcRaw"]=power.batteryRaw;reply["vbusAdcRaw"]=power.vbusRaw;
    if (voltageValid) {reply["batteryMv"]=power.batteryMv;reply["vbusMv"]=power.vbusMv;}
    else {reply["batteryMv"]=nullptr;reply["vbusMv"]=nullptr;}
    if (power.sequence) reply["voltageAgeMs"]=uint32_t(millis()-power.sampledAtMs);
    else reply["voltageAgeMs"]=nullptr;
    reply["pendingReply"]=!outId.isEmpty();reply["corruptOutbox"]=corruptQueue;reply["storageHealthy"]=storageOK;
    auto list=reply["ssids"].to<JsonArray>();
    for (JsonObjectConst p:networks()) list.add(p["ssid"].as<String>());
  }
  String response;serializeJson(reply,response);PagerUSB.println(response);
}
void serialCommand() {
  JsonDocument req;
  if (overflow || deserializeJson(req,line)) {usbReply("Invalid or oversized JSON");return;}
  String op=req["op"]|"configure";
  if (op=="status") {usbReply(nullptr,true);return;}
  if (op=="repair-outbox") {
    if (!corruptQueue || req["confirm"].as<String>()!="DISCARD CORRUPT REPLY") {usbReply("Refused: no confirmed corrupt reply");return;}
    if (!nv.remove("reply")) {usbReply("Storage write failed");return;}
    usbReply(nullptr);restartSoon();return;
  }
  if (op=="configure") {
    if (req.containsKey("op")) req.remove("op");
    usbReply(saveConfig(req));return;
  }
  if ((op=="upsert"||op=="forget")&&plainText(req["ssid"],1,32)) {
    if (op=="upsert" && !validPSK(req["password"])) {usbReply("Invalid Wi-Fi passphrase");return;}
    usbReply(changeNetwork(req["ssid"].as<String>(),req["password"]|"",op=="forget"));return;
  }
  usbReply("Unknown command or invalid SSID");
}
void provision() {
  for (int n=0;n<192 && PagerUSB.available() && !restarting;n++) {
    char c=PagerUSB.read();
    if (c=='\n') {
      serialCommand();line="";overflow=false;
    } else if (c!='\r') {
      if (line.length()>=12000) overflow=true;
      else if (!overflow) line+=c;
    }
  }
}
void queueReply() {
  if (screen!=Screen::Confirm || !hasFrame() || !isChoice() || outId.length()) return;
  JsonDocument record;
  int choice=frame-(frames-choices);
  record["id"]=page;record["index"]=choice;
  String data;serializeJson(record,data);
  if (!storageOK || nv.putString("reply",data)!=data.length()) {tell("Reply not saved: storage error");return;}
  outId=page;outChoice=choice;page="";shownId="";show(Screen::Home);
  tell("Reply saved locally");retryNow();
}
void editPassword(const String& network) {editSSID=network;editText="";cursor='a'-32;show(Screen::Password);}
void finishEdit() {
  if (screen==Screen::Ssid) {
    if (!editText.length()) {tell("Enter a network name");return;}
    if (profileIndex(networks(),editText)>=0) {tell("Already saved; select Change password");return;}
    editPassword(editText);return;
  }
  const char* err=changeNetwork(editSSID,editText,false);
  if (err) tell(err);
}
void onKey(KeyEvent ev) {
  int k=ev.key;
  if (consumeWakeGesture()) return;
  lastTouch=millis();
  bool editor=screen==Screen::Ssid||screen==Screen::Password;
  if (ev.gesture==Gesture::Repeat) {
    if (editor && k<2) {cursor=(cursor+(k==1?1:94))%95;dirty=true;}
    return;
  }
  if (ev.gesture==Gesture::Hold) {
    if (k==3) {menu=0;show(editor?Screen::Networks:Screen::Settings);}
    else if (editor && k==2) finishEdit();
    else if (editor && k<2) {cursor=(cursor+(k==1?1:94))%95;dirty=true;}
    return;
  }
  if (editor) {
    if (k<2) cursor=(cursor+(k==1?1:94))%95;
    else if (k==2 && editText.length()<(screen==Screen::Ssid?32:64)) editText+=char(cursor+32);
    else if (k==3 && editText.length()) editText.remove(editText.length()-1);
    dirty=true;return;
  }
  if (screen==Screen::Power && k==2) {stopNetwork();goingOff=true;dirty=true;return;}
  if (k==3) {
    switch(screen) {
      case Screen::Confirm: show(Screen::Page);return;
      case Screen::Profile:case Screen::Forget: show(Screen::Networks);return;
      case Screen::Networks:case Screen::Power:case Screen::Recovery: menu=0;show(Screen::Settings);return;
      default:show(Screen::Home);return;
    }
  }
  switch(screen) {
    case Screen::Home:
      if (k==2 && page.length()) {show(Screen::Page);retryNow();}
      else if(k==2 && !configured()) show(Screen::Recovery);
      else if(k==2) tell(outId.length()?"Retries automatically when online":"Hold Back for settings");
      break;
    case Screen::Page:
      if (k==2 && !hasFrame()) break;
      if (k==2 && isChoice()) {show(Screen::Confirm);break;}
      if (k==0 && frame>0) frame--;
      else if ((k==1||k==2)&&frame+1<frames) frame++;
      dirty=true;retryNow();break;
    case Screen::Confirm: if (k==2) queueReply();break;
    case Screen::Settings:
      if (k<2) menu=(menu+(k?1:2))%3;
      else if (menu==0) {profilePos=0;show(Screen::Networks);}
      else show(menu==1?Screen::Power:Screen::Recovery);
      dirty=true;break;
    case Screen::Networks:
      if (k<2) profilePos=(profilePos+(k?1:numNetworks()))%(numNetworks()+1);
      else if (profilePos<numNetworks()) {menu=0;show(Screen::Profile);}
      else if (!configured()) show(Screen::Recovery);
      else if (numNetworks()==10) tell("Forget one profile to add another");
      else {editText="";cursor='a'-32;show(Screen::Ssid);}
      dirty=true;break;
    case Screen::Profile:
      if (k<2) menu=1-menu;
      else if (menu==0) editPassword(ssid(profilePos));else show(Screen::Forget);
      dirty=true;break;
    case Screen::Forget:
      if (k==2) {const char* e=changeNetwork(ssid(profilePos),"",true);if(e) tell(e);}
      break;
    case Screen::Recovery: if(k==2){menu=0;show(Screen::Settings);}break;
    default: break;
  }
}
void clearPage() {page="";shownId="";shown=-1;if(screen==Screen::Confirm||screen==Screen::Page) show(Screen::Home);}
void serviceResult(const Result& r) {
  busy=false;
  issueAt=millis();
  String before=service;
  if (r.code==401||r.code==403) service="API rejected credentials";
  else if (r.code<0) service="Check API, TLS and Wi-Fi";
  else if (r.code>=500) service="Server unavailable";
  else if (r.code!=200 && r.code!=404 && r.code!=409) service="API error "+String(r.code);
  else service="";
  if (r.code==200 && !serviceOK) {serviceOK=true;dirty=true;}
  if (before!=service) dirty=true;
  if (r.job.kind==JobKind::Reply && outId==r.job.id &&
      (r.code==200||r.code==404||r.code==409)) {
    if (!nv.remove("reply")) {tell("Storage error; retrying");return;}
    outId="";tell(r.code==200?"Reply delivered":r.code==409?"Previously answered":"Page removed by server");
    retryNow();return;
  }
  if (r.job.kind==JobKind::Next && r.code==200 && r.id[0] && !page.length() && !outId.length()) {
    page=r.id;frames=r.frames;choices=r.choices;frame=0;shown=-1;shownId="";
    if (screen==Screen::Home) show(Screen::Page);
    wakeScreen();digitalWrite(Board::Motor,HIGH);motorAt=millis();retryNow();return;
  }
  if (r.job.kind==JobKind::Frame && page==r.job.id) {
    if (r.code==404) {clearPage();tell("Page unavailable");return;}
    if (r.code==200 && frame==r.job.index) {
      memcpy(lastBitmap,incomingBitmap,sizeof(lastBitmap));shown=frame;shownId=page;dirty=true;
    }
  }
}
void tickNetwork() {
  Result r;if(readResult(r)) serviceResult(r);
  Link now=connection();int profile=activeProfile();
  if (now!=oldLink || profile!=oldProfile) {dirty=true;oldLink=now;oldProfile=profile;}
  if (!storageOK || busy || now!=Link::Ready || millis()-issueAt<2500) return;
  Job j={};
  if (outId.length()) {j.kind=JobKind::Reply;strlcpy(j.id,outId.c_str(),sizeof(j.id));j.index=outChoice;}
  else if (!page.length()) j.kind=JobKind::Next;
  else if (screen==Screen::Page && !hasFrame()) {j.kind=JobKind::Frame;strlcpy(j.id,page.c_str(),sizeof(j.id));j.index=frame;}
  else return;
  busy=startJob(j);issueAt=millis();
}
int readKeys() {
  int raw=-1;
  for (int i=0;i<4;i++) if (digitalRead(Board::Keys[i])==LOW) {if(raw!=-1)return 4;raw=i;}
  return raw;
}
void scanKeys(void*) {
  KeyReader keys;
  TickType_t tick=xTaskGetTickCount();
  for (;;) {
    KeyEvent ev=keys.sample(readKeys(),millis());
    if (ev.gesture!=Gesture::None) xQueueSend(inputEvents,&ev,0);
    vTaskDelayUntil(&tick,pdMS_TO_TICKS(5));
  }
}
void sleepNow() {
  digitalWrite(Board::Motor,LOW);lcd.sleepPanel();
  // Keep the power task and USB stack alive while external power is present.
  // The next loop enters deep sleep only when USB power is absent.
  startOffMode();
}
void setup() {
  rtc_gpio_deinit((gpio_num_t)Board::Back);
  rtc_gpio_deinit((gpio_num_t)Board::PowerGood);
  for (int p:Board::Keys) pinMode(p,INPUT_PULLUP);
  pinMode(Board::Backlight,OUTPUT);pinMode(Board::Motor,OUTPUT);
  digitalWrite(Board::Motor,LOW);digitalWrite(Board::Backlight,LOW);
  startPowerControl();
  startPowerMonitor();
  if (resumeOffMode()) return;
  SPI.begin(Board::Clock,-1,Board::Mosi,Board::ChipSelect);
  // Arduino-ESP32 2.0.17's FSPI HAL substitutes GPIO13 for MISO=-1 and
  // changes it to INPUT. This LCD is write-only; disconnect that input and
  // restore the existing charger/Q3 output without changing its latch value.
  pinMatrixInDetach(FSPIQ_IN_IDX,false,false);
  pinMode(Board::ChargeEn2,OUTPUT);
  lcd.init(240,320,SPI_MODE0);lcd.setRotation(1);lcd.setTextColor(ST77XX_BLACK);
  storageOK=nv.begin("pager",false);
  if (storageOK) {
    size_t bytes=nv.getBytesLength("cfg_e");
    if (!bytes) deserializeJson(config,nv.getString("config","{}"));
    else if (bytes<=12001) {
      std::unique_ptr<char[]> data(new(std::nothrow) char[bytes]);
      if (data && nv.getBytes("cfg_e",data.get(),bytes)==bytes)
        deserializeJson(config,(const char*)data.get(),bytes);
    }
    if (validateConfig(config)) config.clear();
    String saved=nv.getString("reply","");
    if (saved.length()) {
      JsonDocument r;
      if (deserializeJson(r,saved)||!r["id"].is<String>()||r["id"].as<String>().length()!=36||
          !r["index"].is<int>()||r["index"].as<int>()<0||r["index"].as<int>()>3) {storageOK=false;corruptQueue=true;}
      else {outId=r["id"].as<String>();outChoice=r["index"];}
    }
  }
  inputEvents=xQueueCreate(24,sizeof(KeyEvent));
  if (!inputEvents || xTaskCreatePinnedToCore(scanKeys,"pager-keys",2048,nullptr,2,nullptr,1)!=pdPASS) abort();
  wakeScreen();
  if(!storageOK) tell("Storage fault; service via USB");
  startNetwork(config);retryNow();
}
void loop() {
  if (handleOffMode()) return;
  if (restarting) {if(dirty)draw();if(millis()-restartAt>450)ESP.restart();delay(5);return;}
  if (goingOff) {if(dirty)draw();if(readKeys()==-1 && networkStopped())sleepNow();delay(5);return;}
  provision();
  int raw=readKeys();
  KeyEvent ev;
  if (xQueueReceive(inputEvents,&ev,0)==pdTRUE) onKey(ev);
  if (raw==-1) suppressGesture=false;
  if (!restarting && !goingOff) tickNetwork();
  if (motorAt && millis()-motorAt>=120) {digitalWrite(Board::Motor,LOW);motorAt=0;}
  if (notice.length() && millis()-noticeAt>8000) {notice="";dirty=true;}
  idleScreen(millis(),raw==-1);
  if (dirty) draw();
  delay(5);
}
