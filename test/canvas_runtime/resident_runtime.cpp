#include "bootstrap/Runtime.h"
#include "RuntimeFileFixture.h"
#include "RiscDisplayOutputSnapshotV1.h"
#include "RiscInputNavigationV1.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
static RiscBoot::Runtime*runtime;
static uint64_t milliseconds,present_at;
static unsigned width=480,height=800,format=1,frames,starts,stops,phase,controls_at;
static unsigned mode,lower_calls,terminal_at;
static bool held,pending,terminal;
static unsigned char pixels[480*800*2],completed[sizeof(pixels)],child_image[sizeof(pixels)];
static RiscBoot::Runtime*volatile retained_runtime;
static void lower(){assert(!terminal);lower_calls++;}
extern "C" unsigned canvas_resident_mode(){return mode;}
static unsigned role(){risc_resident_client_v1 r{};r.struct_size=sizeof(r);return runtime&&runtime->residentClient(&r)?r.role:0;}
extern "C" void canvas_resident_event(unsigned event,int value){fprintf(stderr,"event %u value %d role %u\n",event,value,role());phase=event;if(event==5){controls_at=milliseconds;memcpy(child_image,completed,sizeof(completed));}if(event==6&&mode!=2&&mode!=4)assert(!memcmp(child_image,completed,sizeof(completed)));}
static bool info(void*,risc_display_info_v1*out){lower();*out={};out->api_version=1;out->struct_size=sizeof(*out);out->width=width;out->height=height;out->supported_formats=RISC_DISPLAY_FORMAT_BIT(format);out->preferred_format=format;out->flags=RISC_DISPLAY_INFO_RETAINS_IMAGE;return true;}
static bool acquire(void*,uint32_t f,risc_display_surface_v1*out){lower();assert(!held&&!pending&&f==format);held=true;unsigned stride=format==5?width*2:(width+7)/8;*out={frames+1,pixels,width,height,stride,stride*height,format};return true;}
static void release(void*,uint64_t f){lower();assert(held&&f);held=false;}
static bool submit(void*,uint64_t f,const risc_display_rect_v1*,size_t,const risc_display_present_options_v1*,uint64_t*out){lower();assert(held&&!pending&&f);held=false;pending=true;present_at=milliseconds;*out=++frames;memcpy(completed,pixels,sizeof(pixels));return true;}
static bool status(void*,uint64_t token,risc_display_present_status_v1*out){lower();assert(token==frames&&!held);if(milliseconds-present_at>=5)pending=false;out->state=pending?RISC_DISPLAY_PRESENT_ACTIVE:RISC_DISPLAY_PRESENT_COMPLETE;return true;}
static bool snapshot(void*,uint32_t f,void*out,size_t bytes,uint32_t stride){lower();assert(!held&&!pending&&f==format);assert(stride==(format==5?width*2:(width+7)/8)&&bytes>=stride*height);if(mode==1)return false;if(mode==2){assert(risc_runtime_get_api(1)->retain_invocation());terminal=true;terminal_at=lower_calls;return false;}memcpy(out,completed,stride*height);return true;}
static bool seed(void*,uint64_t f){lower();assert(held&&f);return true;}
static int32_t power(void*,uint32_t){return 0;}
static bool metrics(void*,risc_display_present_metrics_v1*){return false;}
static const risc_display_output_api_v1_snapshot display={
 .metrics={.power={.history={.base={1,sizeof(display),nullptr,info,acquire,release,submit,status,nullptr,nullptr},.extension_tag=RISC_DISPLAY_HISTORY_TAG,.extension_version=1,.seed_previous=seed},.power_tag=RISC_DISPLAY_POWER_TAG,.power_version=1,.prepare=power,.resume=power},.metrics_tag=RISC_DISPLAY_METRICS_TAG,.metrics_version=1,.snapshot=metrics},.snapshot_tag=RISC_DISPLAY_SNAPSHOT_TAG,.snapshot_version=1,.copy_completed=snapshot};
extern "C" const void*canvas_runtime_display(){return &display;}
extern "C" bool canvas_runtime_event(unsigned event){if(event==1)starts++;else if(event==2)stops++;else if(event==3)return !held&&!pending;return true;}
extern "C" bool canvas_resident_navigation(risc_input_navigation_frame_v1*out){lower();*out={};if(phase==5&&milliseconds-controls_at>700)out->pressed=mode==4?RISC_NAV_HOME:RISC_NAV_BACK;return true;}
extern "C" void canvas_runtime_input_event(bool){}
int main(int argc,char**argv){assert(argc==3);mode=(unsigned)strtoul(argv[2],nullptr,10);
 RiscBoot::Port port{[](){return true;},[](risc_runtime_health_v1*h){assert(milliseconds<10000);h->uptime_ms=(uint32_t)milliseconds;return true;},[](uint32_t n){milliseconds+=n;},[](const char*s){fprintf(stderr,"diagnostic: %s\n",s);return true;}};
 port.appExitSafe=[](){return !held&&!pending;};
 RiscTest::FileSources sources({argv[1]});auto owned=std::make_unique<RiscBoot::Runtime>(port);runtime=owned.get();assert(sources.bind(*runtime));bool prepared=runtime->prepare(argv[1]);if(!prepared)fprintf(stderr,"prepare: %s\n",runtime->error());assert(prepared);
 bool ok=runtime->run();if(!ok)fprintf(stderr,"run: %s\n",runtime->error());
 if(mode==2){assert(!ok&&runtime->retained()&&terminal&&phase==2&&terminal_at==lower_calls);retained_runtime=owned.release();puts("Real Runtime retained both canvas owners with no lower I/O after uncertain snapshot");}
 else{assert(ok&&phase==3&&frames>=3&&!held&&!pending);owned.reset();assert(starts==stops);puts("Real Runtime, Home adapter and shared canvas: foreground open, Controls, preserved session and clean Home return passed");}
}
