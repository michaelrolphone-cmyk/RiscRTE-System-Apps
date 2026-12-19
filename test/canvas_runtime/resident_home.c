/* Execute the production Home adapter's launch and Controls callback in Runtime. */
#include "../../lib/PortableApps/src/adapter.c"
#include <assert.h>
extern void canvas_resident_event(unsigned,int);
extern unsigned canvas_resident_mode(void);
const t5_app_manifest_t portable_catalog[]={{.compatible=false}};
const unsigned portable_catalog_count=0;
int portable_home_sleep_admit(const risc_runtime_api_v1*r){(void)r;return 1;}
int portable_home_sleep_close(void){return 1;}
unsigned portable_home_sleep_modes(void){return 0;}
int portable_app_alarm_sleep(const risc_runtime_api_v1*r,const risc_display_output_api_v1*d,const risc_battery_gauge_api_v1*b,const alarm_service_v1*a){(void)r;(void)d;(void)b;(void)a;assert(!"Sleep is outside this handoff fixture");return 0;}
void app_main(void){
 const t5_app_api_v1*app=t5_app_get_api(1);assert(app);
 app->set_back_exits_app(false);
 paper_presentation_get()->begin();app->fill_rect(12,20,40,50,true);app->present(true);
 assert(portable_paper_frame_drain());
 canvas_resident_event(1,1);
 int result=portable_resident_run_foreground("client.elf");
 canvas_resident_event(2,result);
 if(canvas_resident_mode()==2){assert(result==-1&&native_custody_retained);return;}
 assert(result==1);
 assert(!native_custody_retained&&!shared_canvas.retained);
 paper_presentation_get()->begin();app->fill_rect(18,30,40,50,true);app->present(true);
 assert(portable_paper_frame_drain());
 canvas_resident_event(3,1);
}
