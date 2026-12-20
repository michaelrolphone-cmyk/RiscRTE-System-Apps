#include "OutputStream.h"
#include "FreshIntent.h"
#include "PendingAcks.h"
#include "PlacementCommand.h"
#include <nvs.h>
#include "CompensatedClock.h"
#include "esp_sntp.h"
#include "lwip/apps/sntp_opts.h"
#include "Board.h"
#include <esp_websocket_client.h>
#include <esp_crt_bundle.h>
#include <esp_timer.h>
#include <esp_log.h>
#include "sdkconfig.h"
#include <esp_netif_sntp.h>
#include <sys/time.h>
#include <atomic>
#include <new>
#include <mutex>
namespace BiomeRelay {
static_assert(SNTP_COMP_ROUNDTRIP==1&&SNTP_CHECK_RESPONSE>=2,"Control requires compensated, origin-checked SNTP");
namespace {
CompensatedClock streamClock;
void clockSynchronized(timeval* value){
 const unsigned samples=streamClock.synchronized(value->tv_sec);
 ESP_LOGI("relay-stream","SNTP sync samples=%u utc=%lld.%06ld compensated_ready=%u",samples,
  (long long)value->tv_sec,(long)value->tv_usec,unsigned(streamClock.ready()));
}
}
static_assert(CONFIG_WS_BUFFER_SIZE>=6144,"Stream credentials require the bounded HTTP upgrade buffer");
static_assert(CONFIG_WS_DYNAMIC_BUFFER,"Release the upgrade buffer after connection");
static_assert(CONFIG_MBEDTLS_DYNAMIC_BUFFER&&CONFIG_ESP_WS_CLIENT_ENABLE_DYNAMIC_BUFFER,"Stream and HTTP TLS must share bounded internal RAM");
struct OutputStream::State {
 esp_websocket_client_handle_t socket=nullptr;
 FreshIntent intent;JsonDocument grant;char url[1024]{},headers[4096]{},buffer[2049]{};
 size_t used=0;bool assembling=false,started=false;std::atomic<bool> connected{false},failed{false};
 PendingAcks pending;
 uint64_t lastRejectedLog=0,lastAckFailureLog=0,ackDue=0;std::mutex ackMutex;
 PlacementFence floor; nvs_handle_t storage=0; bool storageReady=false;
 uint64_t preparedAt=0; char challenge[25]{};
 ~State(){if(storage)nvs_close(storage);}
 void loadPlacement(){
  if(nvs_open("biome-relay",NVS_READWRITE,&storage)!=ESP_OK)return;
  size_t size=sizeof(floor);
  const esp_err_t rc=nvs_get_blob(storage,"placement",&floor,&size);
  storageReady=rc==ESP_ERR_NVS_NOT_FOUND || (rc==ESP_OK && size==sizeof(floor) && floor.valid());
 }
 bool adopt(const PlacementFence& claim){
  if(!storageReady)return false;
  if(claim.same(floor))return true;
  if(!claim.advances(floor))return false;
  if(nvs_set_blob(storage,"placement",&claim,sizeof(claim))!=ESP_OK || nvs_commit(storage)!=ESP_OK){
   storageReady=false;
   return false;
  }
  floor=claim;
  return true;
 }
 bool ack(const char* stage,uint64_t sequence){
  std::unique_lock<std::mutex> guard(ackMutex);
  if(!connected.load()||intent.maintenance||sequence>(UINT64_MAX-2)/2)return false;
  const bool applied=!strcmp(stage,"applied");
  if(sequence*2+(applied?2:1)<=intent.ackSequence)return true;
  return intent.acknowledge(sequence,applied,[&](uint64_t next){
   JsonDocument value;value["type"]="ack";value["stage"]=stage;value["sequence"]=next;
   value["intent_sequence"]=sequence;value["epoch"]=grant["epoch"];value["authority"]=grant["authority"];
   value["generation"]=grant["generation"];value["commanded_mask"]=RelayBoard::streamOutput();
   value["contact_feedback"]=false;value["provider_monotonic_ms"]=esp_timer_get_time()/1000;
   if(applied && preparedAt==sequence && !RelayBoard::streamOutput()){
    value["placement_fence_v1"]=true;value["fence_challenge"]=challenge;
    auto stamp=value["controller_fence"].to<JsonObject>();
    stamp["service_id"]=floor.service;stamp["boot_epoch"]=floor.epoch;stamp["grant_generation"]=floor.generation;
   }
   char data[1024];const size_t n=serializeJson(value,data,sizeof(data));
   // Capture placement evidence under the input lock. Only the poller
   // writes acknowledgments, and no transport operation owns this lock.
   guard.unlock();
   const int sent=n<sizeof(data)?esp_websocket_client_send_text(socket,data,n,pdMS_TO_TICKS(20)):-1;
   guard.lock();
   if(sent==int(n))return true;
   const uint64_t now=esp_timer_get_time()/1000;
   if(now-lastAckFailureLog>=5000){
    lastAckFailureLog=now;ESP_LOGW("relay-stream","ACK write failed stage=%s sequence=%llu sent=%d expected=%u",
     stage,(unsigned long long)sequence,sent,unsigned(n));
   }
   return false;
  })!=0;
 }
 void data(const esp_websocket_event_data_t& event){
  if(event.op_code==1&&event.payload_offset==0){used=0;assembling=true;}
  if(!assembling||event.payload_offset!=int(used)||event.data_len<0||
     event.payload_len>int(sizeof(buffer)-1)||used+event.data_len>=sizeof(buffer)){assembling=false;return;}
  memcpy(buffer+used,event.data_ptr,event.data_len);used+=event.data_len;
  if(used!=size_t(event.payload_len)||!event.fin)return;
  assembling=false;buffer[used]=0;JsonDocument msg;
  if(deserializeJson(msg,buffer,used)||!msg["sequence"].is<uint64_t>()||
     msg["type"]!="desired"||
     !msg["issued_at"].is<double>()||!msg["expires_at"].is<double>()||
     !msg["generation"].is<uint64_t>())return;
  PlacementCommand command;
  if(!command.decode(msg,floor,storageReady))return;
  timeval tv{};gettimeofday(&tv,nullptr);
  const uint64_t mono=esp_timer_get_time()/1000;
  if(!streamClock.ready()||tv.tv_sec<1704067200){
   if(mono-lastRejectedLog>=5000){lastRejectedLog=mono;ESP_LOGW("relay-stream","Intent rejected: clock is not synchronized");}
   return;
  } // No unsynchronized clock can authorize motion.
  const uint64_t utc=uint64_t(tv.tv_sec)*1000+tv.tv_usec/1000;
  {
   std::lock_guard<std::mutex> guard(ackMutex);
   if(intent.maintenance)return;
   if(!intent.accept(msg["authority"]|"",msg["generation"],msg["epoch"]|"",msg["sequence"],
       command.mask,uint64_t(msg["issued_at"].as<double>()*1000),uint64_t(msg["expires_at"].as<double>()*1000),utc,mono)){
    if(mono-lastRejectedLog>=5000){lastRejectedLog=mono;ESP_LOGW("relay-stream","Intent rejected: binding, sequence or freshness; sequence=%llu age_ms=%lld remaining_ms=%lld",
     (unsigned long long)msg["sequence"].as<uint64_t>(),
     (long long)(int64_t(utc)-int64_t(msg["issued_at"].as<double>()*1000)),
     (long long)(int64_t(msg["expires_at"].as<double>()*1000)-int64_t(utc)));}
    return;
   }
   RelayBoard::streamDesired(intent.desired,intent.deadline,intent.sequence);
   preparedAt=0;
   if(command.challenge && adopt(command.claim)){
    strcpy(challenge,command.challenge);preparedAt=intent.sequence;
   }
   pending.accepted(intent.sequence);
  }
 }
 static void event(void* context,esp_event_base_t,int32_t id,void* data){
  auto* self=static_cast<State*>(context);
  if(id==WEBSOCKET_EVENT_CONNECTED){self->failed=false;self->connected=true;RelayBoard::streamNeutral();ESP_LOGI("relay-stream","Connected");}
  else if(id==WEBSOCKET_EVENT_DISCONNECTED||id==WEBSOCKET_EVENT_ERROR||id==WEBSOCKET_EVENT_CLOSED){
   self->failed=true;self->connected=false;self->assembling=false;self->intent.detach();RelayBoard::streamNeutral();
  }else if(id==WEBSOCKET_EVENT_DATA)self->data(*static_cast<esp_websocket_event_data_t*>(data));
 }
};
bool OutputStream::attach(JsonObjectConst grant){
 close();
 if(grant["role"]!="provider"||grant["contract"]!="device.outputs.stream:1"||
    !grant["generation"].is<uint64_t>()||!grant["url"].is<const char*>()||
    !grant["attachment_credential"].is<const char*>())return false;
 const char* url=grant["url"];const char* key=grant["attachment_credential"];
 if(strncmp(url,"wss://",6)||strlen(url)>950||strlen(key)>3900||strchr(key,'\r')||strchr(key,'\n'))return false;
 auto* s=new(std::nothrow) State;if(!s)return false;
 s->loadPlacement();s->grant.set(grant);s->intent=retainedIntent;
 if(!s->intent.bind(grant["authority"]|"",grant["generation"],grant["epoch"]|"")||!RelayBoard::streamBegin()){delete s;return false;}
 snprintf(s->url,sizeof(s->url),"%s/control",url);snprintf(s->headers,sizeof(s->headers),"Authorization: Stream %s\r\n",key);
 static bool ntp=false;
 if(!ntp){
  // Preserve subsecond SNTP time. HTTP/TLS session UTC never sets this clock.
  esp_sntp_set_sync_interval(60000);
  esp_sntp_config_t config=ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");config.sync_cb=clockSynchronized;
  if(esp_netif_sntp_init(&config)==ESP_OK)ntp=true;
 }
 if(!ntp){RelayBoard::streamEnd();delete s;return false;}
 esp_websocket_client_config_t config{};config.uri=s->url;config.headers=s->headers;
 config.crt_bundle_attach=esp_crt_bundle_attach;config.buffer_size=2048;config.network_timeout_ms=10000;config.disable_auto_reconnect=true;
 s->socket=esp_websocket_client_init(&config);
 if(!s->socket||esp_websocket_register_events(s->socket,WEBSOCKET_EVENT_ANY,State::event,s)!=ESP_OK){
  if(s->socket)esp_websocket_client_destroy(s->socket);RelayBoard::streamEnd();delete s;return false;
 }
 state=s;return true;
}
void OutputStream::tick(){
 if(!state)return;
 if(!state->started){
  if(!streamClock.ready())return;
  state->started=true;
  // A clock-qualified attachment can now become visible to router readiness.
  // If its signed credential expired while waiting, normal handshake failure
  // causes the provider to fetch a fresh attachment for the same binding.
  if(esp_websocket_client_start(state->socket)!=ESP_OK)state->failed=true;
  return;
 }
 const uint64_t applied=RelayBoard::streamApplied();
 const uint64_t now=esp_timer_get_time()/1000;
 if(state->connected.load()&&now>=state->ackDue){
  if(!state->pending.drain(applied,[&](bool done,uint64_t seq){
    return state->ack(done?"applied":"received",seq);
  }))state->ackDue=now+20;
 }
}
void OutputStream::close(){
 if(!state)return;
 RelayBoard::streamNeutral();
 if(state->socket){if(state->started)esp_websocket_client_stop(state->socket);esp_websocket_client_destroy(state->socket);}
 retainedIntent=state->intent;retainedIntent.detach();
 state->intent.revoke();RelayBoard::streamEnd();delete state;state=nullptr;
}
// An opening transport owns its attempt until the SDK reports a terminal event.
// A provider poll must not tear down an in-flight TLS/WebSocket handshake.
bool OutputStream::active()const{return state&&!state->failed.load();}
bool OutputStream::connected()const{return state&&state->connected.load();}
bool OutputStream::pauseIfNeutral(){
 if(!state)return RelayBoard::safeToRestart();
 // The data callback takes this lock before accepting any sequence and
 // publishing its output. Keep the session attached without acknowledging
 // frames received while the upload owns the board.
 std::lock_guard<std::mutex> guard(state->ackMutex);
 if(!RelayBoard::safeToRestart())return false;
 state->intent.maintenance=true;
 return true;
}
void OutputStream::resume(){
 if(state){
  std::lock_guard<std::mutex> guard(state->ackMutex);
  state->intent.maintenance=false;
 }
}
}
