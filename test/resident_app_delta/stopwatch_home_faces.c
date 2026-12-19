/* Focused startup witness for the owning native-faces controller. Production
 * draw, input, resident registration, dispatch, launch and cleanup are called
 * unchanged. Full boot, optional services and physical sleep have other gates. */
#define app_main owning_faces_app_main
#include WATCH_CROWN_SOURCE
#undef app_main
#include <assert.h>
extern void canvas_resident_event(unsigned,int);
static void settled_frame(void){
 uint32_t now;assert(alive(&now));risc_display_surface_v1 surface={0};
 assert(frame(&surface)&&draw_clock(now,&surface)&&present());
}
__attribute__((visibility("default"))) void app_main(void){
 rt=risc_runtime_get_api(1);assert(rt);
 assert(watch_runtime_open(&native_clock,rt,false));
 clock_canvas_reset();reset_telemetry();pqa_session_init(&clock_quick);
 held=0;clock_canvas_navigation_focus=0;
 launcher_swipe_pending=launcher_activity_pending=false;
 picker_open_pending=picker_select_pending=picker_save_failed=false;
 picker=(watch_face_picker){0};touch=(watch_launcher_touch){0};
 assert(watch_capabilities_open(&device_clients,rt));
 risc_runtime_capability_v1 physical={.struct_size=sizeof(physical)};
 assert(rt->acquire("display.output",1,0,&physical));
 assert(clock_canvas_open(physical.api)&&clock_canvas_selected);
 display=&clock_canvas.display;
 assert(watch_viewport_open(&clock_viewport,display));display=&clock_viewport.display;
 assert(watch_face_set_size(&picker,clock_viewport.width,clock_viewport.height));
 assert(pqa_set_dimensions(&clock_quick.ui,clock_viewport.width,clock_viewport.height));
 assert(launcher_touch_open(&touch));
 assert(clock_resident_init()&&clock_resident_enabled);
 assert(clock_quick_load());
 settled_frame();canvas_resident_event(1,1);
 int32_t rc=clock_resident_run("client.elf");assert(rc==RISC_RESIDENT_OK);
 canvas_resident_event(2,1);
 assert(!clock_resident_terminal&&!clock_canvas.retained&&clock_resident_continued);
 settled_frame();
 assert(clock_attention_close()&&launcher_touch_close(&touch));
 assert(!clock_viewport.lease.frame);watch_viewport_close(&clock_viewport);
 assert(clock_canvas_close());
 assert(watch_capabilities_close(&device_clients)&&rt->release(&physical));
 assert(watch_runtime_close(&native_clock));
 canvas_resident_event(3,1);
}
