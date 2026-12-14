/* Real Runtime / ProviderGraph / resident host / Scene / Stopwatch. Only the
 * physical display, input, storage and clocks below are deterministic doubles. */
#include "bootstrap/Runtime.h"
#include "RuntimeFileFixture.h"
#include "RiscDisplayOutputSnapshotV1.h"
#include "RiscTouchV1.h"
#include "RiscInputNavigationV1.h"
#include "RiscPlatformClockV1.h"
#include "RiscRealtimeV1.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <string>
#include <vector>
static RiscBoot::Runtime *runtime;
static uint64_t milliseconds,present_at,touch_sequence,subscription_serial;
static unsigned width,height,format,frames,completed_frames,phase,controls_at;
static unsigned started_at,returned_at,nav_stage,nav_wait,gesture_stage;
static unsigned back_pressed_at;
static bool back_sent,back_released;
static unsigned inits,finis,unloads,writes,host_frames,child_frames,control_frames;
static unsigned acquisitions,releases,submits,provider_starts[3],provider_stops[3];
static unsigned owner_at_acquire,owner_at_submit;
static bool held,pending,touch_down,controls_returned,home_key;
static bool changed_controls_image;
static uint64_t subscription;
static std::deque<risc_touch_event_v1> touch_events;
static unsigned char pixels[800*480*2+32],completed[800*480*2];
static unsigned char before_controls[sizeof(completed)];
static const uint8_t old_utc[]={0x53,0x57,0x55,0x31,0,0,0,0,0x40,0xf5,0x06,0,0,0,0,0,0xf0,0x6b,0xf0,0xc8};
static const uint8_t old_raw[]={0x53,0x57,0x30,0x31,0,0,0,0,0x78,0xe0,0x01,0,0,0,0,0,0x65,0xe9,0x93,0x8e};
static constexpr uint32_t saved_elapsed=456000;
static std::map<std::string,std::vector<uint8_t>> saved;
static unsigned role(){risc_resident_client_v1 c{};c.struct_size=sizeof(c);return runtime&&runtime->residentClient(&c)?c.role:0;}
static unsigned stride(){return format==5?width*2:(width+7)/8;}
static size_t image_bytes(){return stride()*height;}
static void guards(){for(unsigned i=0;i<16;i++){assert(pixels[i]==0xa5);assert(pixels[16+image_bytes()+i]==0xa5);}}
extern "C" unsigned canvas_resident_mode(){return 0;}
extern "C" void canvas_resident_event(unsigned event,int value){
 fprintf(stderr,"event=%u value=%d role=%u time=%llu frames=%u writes=%u\n",event,value,role(),(unsigned long long)milliseconds,frames,writes);
 /* Loader init/fini occur outside the foreground execution scope. */
 if(event==8){assert(++inits==1);return;}
 if(event==9){assert(++finis==1&&controls_returned);return;}
 if(event==10){assert(++unloads==1&&finis==1);return;}
 if(event==5){assert(role()==2&&!held&&!pending&&!subscription&&!touch_down&&writes==1);controls_at=milliseconds;memcpy(before_controls,completed,image_bytes());}
 if(event==6){assert(role()==2&&value==0&&!held&&!pending&&!subscription&&control_frames>0&&changed_controls_image);controls_returned=true;returned_at=milliseconds;}
 if(event==2){if(value!=1)fprintf(stderr,"Home return error: %s\n",runtime->error());assert(role()==1&&value==1&&finis==1&&unloads==1&&controls_returned&&home_key);}
 phase=event;
}
extern "C" void stopwatch_home_result(uint32_t elapsed,bool running){
 assert(running&&writes==1&&controls_returned&&elapsed>=saved_elapsed+milliseconds-started_at-60);
 assert(elapsed>=saved_elapsed+milliseconds-controls_at&&inits==1);
 assert(saved.at("stopwatch")==std::vector<uint8_t>(old_raw,old_raw+sizeof(old_raw)));
 printf("same Stopwatch invocation elapsed=%u running=%d writes=%u controls_ms=%u\n",elapsed,running,writes,returned_at-controls_at);
}
static bool info(void*,risc_display_info_v1*out){
 *out={};out->api_version=1;out->struct_size=sizeof(*out);out->width=width;out->height=height;
 out->supported_formats=RISC_DISPLAY_FORMAT_BIT(format);out->preferred_format=format;out->flags=RISC_DISPLAY_INFO_RETAINS_IMAGE;return true;
}
static bool acquire(void*,uint32_t f,risc_display_surface_v1*out){
 assert(!held&&!pending&&f==format);held=true;++acquisitions;owner_at_acquire=role();assert(owner_at_acquire==1||owner_at_acquire==2);
 memset(pixels,0xa5,sizeof(pixels));*out={acquisitions,pixels+16,width,height,stride(),(uint32_t)image_bytes(),format};return true;
}
static void release(void*,uint64_t frame){assert(held&&!pending&&frame==acquisitions&&role()==owner_at_acquire);guards();held=false;++releases;}
static bool submit(void*,uint64_t frame,const risc_display_rect_v1*,size_t,const risc_display_present_options_v1*,uint64_t*out){
 assert(held&&!pending&&frame==acquisitions&&role()==owner_at_acquire);guards();held=false;pending=true;present_at=milliseconds;owner_at_submit=role();
 *out=++frames;++submits;memcpy(completed,pixels+16,image_bytes());
 if(role()==2)++child_frames;
 else if(phase==5){++control_frames;changed_controls_image|=memcmp(before_controls,completed,image_bytes())!=0;}
 else ++host_frames;
 return true;
}
static bool status(void*,uint64_t token,risc_display_present_status_v1*out){
 assert(token==frames&&!held&&role()==owner_at_submit);
 if(pending&&milliseconds-present_at>=5){pending=false;++completed_frames;}
 out->state=pending?RISC_DISPLAY_PRESENT_ACTIVE:RISC_DISPLAY_PRESENT_COMPLETE;return true;
}
static bool brightness(void*,uint16_t level,uint16_t maximum){assert(role()==1&&level<=maximum);return true;}
static bool snapshot(void*,uint32_t f,void*out,size_t n,uint32_t row){assert(!held&&!pending&&role()==1&&f==format&&row==stride()&&n>=image_bytes());memcpy(out,completed,image_bytes());return true;}
static bool seed(void*,uint64_t f){assert(held&&f);return true;}
static int32_t power(void*,uint32_t){assert(!"Physical sleep is outside the Controls round trip");return -1;}
static bool metrics(void*,risc_display_present_metrics_v1*){return false;}
static const risc_display_output_api_v1_snapshot display={
 .metrics={.power={.history={.base={1,sizeof(display),nullptr,info,acquire,release,submit,status,nullptr,brightness},.extension_tag=RISC_DISPLAY_HISTORY_TAG,.extension_version=1,.seed_previous=seed},.power_tag=RISC_DISPLAY_POWER_TAG,.power_version=1,.prepare=power,.resume=power},.metrics_tag=RISC_DISPLAY_METRICS_TAG,.metrics_version=1,.snapshot=metrics},.snapshot_tag=RISC_DISPLAY_SNAPSHOT_TAG,.snapshot_version=1,.copy_completed=snapshot};
static uint64_t subscribe(void*){assert(!subscription);touch_events.clear();subscription=++subscription_serial;return subscription;}
static bool unsubscribe(void*,uint64_t id){assert(subscription&&id==subscription);subscription=0;touch_events.clear();return true;}
static void contact(unsigned kind,unsigned y){
 touch_down=kind!=RISC_TOUCH_EVENT_UP;
 touch_events.push_back({++touch_sequence,milliseconds,(uint8_t)kind,1,(uint16_t)(width/2),(uint16_t)y});
}
static bool touch_poll(void*,size_t count){
 assert(count<=2);
 if(role()==2&&writes==1&&!controls_returned&&!held&&!pending&&milliseconds-started_at>350){
  if(gesture_stage==0){contact(RISC_TOUCH_EVENT_DOWN,2);gesture_stage=1;}
  else if(gesture_stage==1&&count>=2){contact(RISC_TOUCH_EVENT_MOVE,height/10);contact(RISC_TOUCH_EVENT_UP,height/10);gesture_stage=2;}
 }
 return true;
}
static int32_t touch_next(void*,uint64_t id,risc_touch_event_v1*out){assert(id==subscription&&subscription);if(touch_events.empty())return 0;*out=touch_events.front();touch_events.pop_front();return 1;}
static bool touch_snapshot(void*,risc_touch_snapshot_v1*out){
 *out={};out->sequence=touch_sequence;out->timestamp_ms=milliseconds;out->width=width;out->height=height;out->contact_count=touch_down?1:0;
 if(touch_down)out->contacts[0]={1,0,(uint16_t)(width/2),2};
 return true;
}
static const risc_touch_api_v1 touch={1,sizeof(touch),nullptr,subscribe,unsubscribe,touch_poll,touch_next,touch_snapshot};
static bool navigation(void*,risc_input_navigation_frame_v1*out){
 *out={};
 if(role()==2&&!held&&!pending&&child_frames&&++nav_wait>=3){
  nav_wait=0;
  if(nav_stage==0){out->pressed=RISC_NAV_DOWN;nav_stage=1;}
  else if(nav_stage==1){out->pressed=RISC_NAV_CONFIRM;nav_stage=2;}
  else if(controls_returned&&milliseconds-returned_at>350){out->pressed=RISC_NAV_HOME;home_key=true;nav_stage=3;}
 }else if(role()==1&&phase==5&&milliseconds-controls_at>700){
  if(!back_sent){back_sent=true;back_pressed_at=milliseconds;out->pressed=RISC_NAV_BACK;out->buttons=RISC_NAV_BACK;}
  else if(!back_released){
   if(milliseconds-back_pressed_at>=80){out->released=RISC_NAV_BACK;back_released=true;}
   else out->buttons=RISC_NAV_BACK;
  }
 }
 return true;
}
static bool foreground(void*,const risc_input_foreground_v1 *claims,size_t count){assert(count<=1);if(count)assert(!strcmp(claims[0].capability,"input.touch.raw"));return true;}
static bool reset(void*){return true;}
static const risc_input_navigation_api_v1 nav={1,sizeof(nav),nullptr,navigation,foreground,reset};
static uint64_t now(void*){return milliseconds;}
static void sleep_ms(void*,uint32_t){assert(!"Runtime owns scheduling");}
static const risc_platform_clock_api_v1 clock_api={1,sizeof(clock_api),nullptr,now,sleep_ms};
static int32_t realtime_read(void*,risc_realtime_snapshot_v1*out){*out={sizeof(*out),RISC_REALTIME_VALID,INT64_C(1791547200)+(int64_t)(milliseconds/1000),0,0,milliseconds*1000+1,milliseconds*1000+2};return 0;}
static int32_t seed_clock(void*,int64_t,uint32_t){assert(!"Clock mutation is outside this fixture");return -1;}
static const risc_realtime_control_api_v1 realtime={1,sizeof(realtime),nullptr,realtime_read,seed_clock};
extern "C" const void *stopwatch_home_hardware(unsigned index){assert(index<3);const void*apis[]={&display,&touch,&nav};return apis[index];}
extern "C" bool stopwatch_home_provider_event(unsigned index,unsigned event){
 assert(index<3);if(event==1)++provider_starts[index];else if(event==2)++provider_stops[index];
 else{assert(event==3);return index==0?!held&&!pending:index==1?!subscription:true;}return true;
}
static int32_t get(void*,uint32_t ns,const char *key,void*out,uint32_t cap,uint32_t*n){
 assert(ns==2&&role()==2);auto i=saved.find(key);if(i==saved.end()){*n=0;return RISC_KEY_VALUE_NOT_FOUND;}
 *n=i->second.size();if(cap<*n)return RISC_KEY_VALUE_BUFFER_SMALL;memcpy(out,i->second.data(),*n);return 0;
}
static int32_t put(void*,uint32_t ns,const char*key,const void*data,uint32_t n){
 assert(ns==2&&role()==2&&n==20&&!strcmp(key,"stopwatch_utc")&&++writes==1);
 saved[key]=std::vector<uint8_t>((const uint8_t*)data,(const uint8_t*)data+n);started_at=milliseconds;return 0;
}
int main(int argc,char**argv){
 assert(argc==5);width=(unsigned)strtoul(argv[2],nullptr,10);height=(unsigned)strtoul(argv[3],nullptr,10);format=(unsigned)strtoul(argv[4],nullptr,10);
 assert(image_bytes()<=sizeof(completed));
 saved["stopwatch_utc"]=std::vector<uint8_t>(old_utc,old_utc+sizeof(old_utc));
 saved["stopwatch"]=std::vector<uint8_t>(old_raw,old_raw+sizeof(old_raw));
 RiscBoot::KeyValueBackend storage{nullptr,get,put};
 RiscBoot::Port port{[](){return true;},[](risc_runtime_health_v1*h){assert(milliseconds<60000);h->uptime_ms=(uint32_t)milliseconds;return true;},[](uint32_t n){milliseconds+=n;assert(milliseconds<60000);},[](const char*s){fprintf(stderr,"Runtime: %s\n",s);return true;}};
 /* Runtime also checks this fence for observational POLL. A settled input
  * subscription may remain open there; modal dispatch separately proves its
  * closure at event 5. Match the owning display-custody port contract. */
 port.keyValue=&storage;port.appExitSafe=[](){return !held&&!pending;};
 /* The selected native port supplies a separate provider/storage fence. These
  * physical fixture backends are synchronous memory/clock operations and hold
  * no bus or storage transaction while a display transfer is pending. */
 port.providerStorageSafe=[](){return true;};
 port.monotonicMs=[](uint32_t*out){*out=(uint32_t)milliseconds;return true;};
 port.bindPlatforms=[](RiscBoot::Runtime&r){return r.registerPlatform("platform.clock",1,RiscBoot::Runtime::Scope::Global,0,&clock_api)&&r.registerRealtime(&realtime);};
 RiscTest::FileSources sources({argv[1]});auto owned=std::make_unique<RiscBoot::Runtime>(port);runtime=owned.get();assert(sources.bind(*runtime));
 bool prepared=runtime->prepare(argv[1]);if(!prepared)fprintf(stderr,"prepare: %s\n",runtime->error());assert(prepared);
 bool ok=runtime->run();if(!ok)fprintf(stderr,"run: %s\n",runtime->error());assert(ok&&!runtime->retained()&&phase==3);
 assert(inits==1&&finis==1&&unloads==1&&writes==1&&home_key&&controls_returned&&host_frames>=2&&child_frames>=2&&control_frames>0);
 assert(!held&&!pending&&!subscription&&!touch_down&&acquisitions==submits+releases&&completed_frames==submits);
 owned.reset();for(unsigned i=0;i<3;i++)assert(provider_starts[i]==provider_stops[i]);
 printf("actual Home -> Stopwatch -> Controls -> same running Stopwatch -> Home PASS %ux%u format=%u host_frames=%u controls_frames=%u child_frames=%u\n",width,height,format,host_frames,control_frames,child_frames);
}
