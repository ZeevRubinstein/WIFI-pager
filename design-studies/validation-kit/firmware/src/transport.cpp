#include "transport.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <atomic>
#include <time.h>

uint8_t incomingBitmap[Board::FrameBytes];
static QueueHandle_t jobs, results;
static std::atomic<Link> state{Link::Setup};
static std::atomic<int> profile{-1};
static const JsonDocument* cfg;
static std::atomic<bool> stopRequested{false}, stopped{false};
void stopNetwork() {stopRequested=true;}
bool networkStopped() {return stopped.load();}
Link connection() {return state.load();}
int activeProfile() {return profile.load();}
bool startJob(const Job& j) {return jobs && xQueueSend(jobs,&j,0)==pdTRUE;}
bool readResult(Result& r) {return results && xQueueReceive(results,&r,0)==pdTRUE;}

static int perform(const Job& j,Result& out) {
  WiFiClientSecure tls;
  tls.setCACert((*cfg)["ca"].as<const char*>());
  tls.setHandshakeTimeout(5);
  HTTPClient http;
  http.setConnectTimeout(4000);
  http.setTimeout(4000);
  String route="/device/next";
  if (j.kind!=JobKind::Next) {
    route="/device/pages/"+String(j.id);
    if (j.kind==JobKind::Frame) route+="/screens/"+String(j.index);
    else route+="/reply";
  }
  if (!http.begin(tls,(*cfg)["url"].as<String>()+route)) return -1;
  http.addHeader("Authorization","Bearer "+(*cfg)["token"].as<String>());
  int code;
  if (j.kind==JobKind::Reply) {
    http.addHeader("Content-Type","application/json");
    code=http.PUT("{\"index\":"+String(j.index)+"}");
  } else code=http.GET();
  if (code==200 && j.kind==JobKind::Frame) {
    if (http.getSize()!=Board::FrameBytes ||
        http.getStream().readBytes(incomingBitmap,Board::FrameBytes)!=Board::FrameBytes) code=-2;
  } else if (code==200 && j.kind==JobKind::Next) {
    JsonDocument m;
    // The backend's JSON response may use HTTP chunked transfer encoding.
    if (http.getSize()>1024 || deserializeJson(m,http.getString()) || !m.is<JsonObject>()) code=-2;
    else if (m.containsKey("id")) {
      String id=m["id"]|"";
      bool uuid=id.length()==36;
      for (int i=0;uuid && i<36;i++)
        uuid=(i==8||i==13||i==18||i==23)?id[i]=='-':isxdigit((unsigned char)id[i]);
      out.frames=m["count"]|0; out.choices=m["choices"]|0;
      if (!uuid || out.choices<2 || out.choices>4 || out.frames<=out.choices || out.frames>256) code=-2;
      else strlcpy(out.id,id.c_str(),sizeof(out.id));
    }
  }
  http.end();
  return code;
}
static void worker(void*) {
  const auto profiles=(*cfg)["networks"].as<JsonArrayConst>();
  if (profiles.isNull() || profiles.size()==0) {
    state=(*cfg)["url"].is<const char*>()?Link::NoNetworks:Link::Setup;
    stopped=true;vTaskDelete(nullptr);return;
  }
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);
  WiFi.setSleep(true);
  configTime(0,0,"time.cloudflare.com","pool.ntp.org");
  size_t next=0;
  unsigned long joinAt=0;
  bool started=false,wasConnected=false;
  while (!stopRequested.load()) {
    if (WiFi.status()!=WL_CONNECTED) {
      state=Link::Joining;
      if (wasConnected) {next=profile.load(); started=false;wasConnected=false;}
      if (!started || millis()-joinAt>=8000) {
        WiFi.disconnect(false,false);
        profile=next;
        auto p=profiles[next]; next=(next+1)%profiles.size();
        WiFi.begin(p["ssid"].as<const char*>(),p["password"].as<const char*>());
        started=true;joinAt=millis();
      }
    } else {
      wasConnected=true;
      state=time(nullptr)<1700000000?Link::Clock:Link::Ready;
    }
    Job j;
    if (xQueueReceive(jobs,&j,pdMS_TO_TICKS(50))==pdTRUE) {
      Result r={};
      r.job=j;
      r.code=state==Link::Ready?perform(j,r):-1;
      // Only one job can be outstanding. The UI consumes the bitmap before issuing the next job.
      xQueueSend(results,&r,portMAX_DELAY);
    }
  }
  WiFi.disconnect(true,false);
  WiFi.mode(WIFI_OFF);
  stopped=true;vTaskDelete(nullptr);
}
void startNetwork(const JsonDocument& conf) {
  cfg=&conf;
  jobs=xQueueCreate(1,sizeof(Job)); results=xQueueCreate(1,sizeof(Result));
  if (!jobs || !results || xTaskCreatePinnedToCore(worker,"pager-io",12288,nullptr,1,nullptr,0)!=pdPASS)
    abort();
}
