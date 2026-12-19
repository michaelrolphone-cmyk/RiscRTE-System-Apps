#include "RiscRuntimeV1.h"
#include "RiscResidentShellV1.h"
#include "PortableHomeCanvas.h"
#include "RiscCanvasInputV1.h"
#include <assert.h>
#include <string.h>
extern void canvas_resident_event(unsigned,int);
extern unsigned canvas_resident_mode(void);
__attribute__((visibility("default"))) const risc_resident_app_descriptor_v1_t risc_resident_app_descriptor_v1={1,sizeof(risc_resident_app_descriptor_v1_t),RISC_RESIDENT_ROLE_FOREGROUND,0};
__attribute__((visibility("default"))) void app_main(void){
 const risc_runtime_api_v1*rt=risc_runtime_get_api(1);assert(rt);
 risc_runtime_capability_v1 grant={.struct_size=sizeof(grant)},input_grant={.struct_size=sizeof(input_grant)};
 assert(rt->acquire(RISC_CANVAS_RASTER_CAPABILITY,1,0,&grant));
 home_canvas_surface view={0};
 bool opened=home_canvas_open_content_owned(&view,grant.api,RISC_DISPLAY_FORMAT_MONO1,true,NULL,NULL,NULL,NULL);
 canvas_resident_event(4,opened);assert(opened);
 assert(rt->acquire(RISC_CANVAS_INPUT_CAPABILITY,1,0,&input_grant));
 const risc_canvas_input_v1*input=input_grant.api;
 assert(input->activate(input->context,view.session)==RISC_CANVAS_OK);
 risc_display_surface_v1 frame={0};
 assert(view.display.acquire(view.display.context,RISC_DISPLAY_FORMAT_MONO1,&frame));
 if(canvas_resident_mode()==3)assert(view.canvas->quiesce(view.canvas->context,view.session)==RISC_CANVAS_BUSY);
 memset(frame.pixels,0x5a,frame.size_bytes);
 uint64_t receipt=0;assert(view.display.submit(view.display.context,frame.frame,NULL,0,NULL,&receipt));
 if(canvas_resident_mode()==3)assert(view.canvas->quiesce(view.canvas->context,view.session)==RISC_CANVAS_AGAIN);
 risc_display_present_status_v1 status={0};
 do{assert(view.display.present_status(view.display.context,receipt,&status));rt->yield_ms(1);}while(status.state==RISC_DISPLAY_PRESENT_ACTIVE);
 int model=71,page=3;uint64_t session=view.session;
 assert(home_canvas_quiesce(&view));
 assert(input->deactivate(input->context,view.session)==RISC_CANVAS_OK);
 risc_resident_client_v1 resident={.struct_size=sizeof(resident)};assert(rt->resident_shell(&resident));
 risc_resident_request_v1 request={.struct_size=sizeof(request),.reason=RISC_RESIDENT_CHECKPOINT_CONTROLS};
 risc_resident_reply_v1 reply={.struct_size=sizeof(reply)};
 canvas_resident_event(5,1);
 int rc=resident.checkpoint(resident.invocation,&request,&reply);
 canvas_resident_event(6,rc);
 unsigned mode=canvas_resident_mode();
 assert(rc==(mode==1?RISC_RESIDENT_BUSY:mode==2?RISC_RESIDENT_RETAINED:mode==4?RISC_RESIDENT_EXIT:RISC_RESIDENT_OK));
 if(mode==2)return; /* Runtime owns both invocations; no speculative teardown. */
 assert(model==71&&page==3&&session==view.session);
 if(mode!=4){
  assert(home_canvas_resume(&view));assert(input->activate(input->context,view.session)==RISC_CANVAS_OK);
  request.reason=RISC_RESIDENT_CHECKPOINT_POLL;request.flags=RISC_RESIDENT_POLL_INHIBIT_POLICY;
  reply=(risc_resident_reply_v1){.struct_size=sizeof(reply)};
  assert(resident.checkpoint(resident.invocation,&request,&reply)==RISC_RESIDENT_OK);
  assert(view.display.acquire(view.display.context,RISC_DISPLAY_FORMAT_MONO1,&frame));
  view.display.release(view.display.context,frame.frame);
  assert(input->deactivate(input->context,view.session)==RISC_CANVAS_OK);
 }
 assert(home_canvas_close(&view));
 assert(rt->release(&input_grant)&&rt->release(&grant));
 canvas_resident_event(7,1);
}
