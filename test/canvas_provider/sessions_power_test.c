#define main session_fixture_main
#include "sessions_test.c"
#undef main
static unsigned prepares,resumes;
static int32_t prepare_result,resume_result;
static int32_t prepare_power(void*c,uint32_t budget){(void)c;assert(budget==100&&!subscriptions);calls++;prepares++;return prepare_result;}
static int32_t resume_power(void*c,uint32_t budget){(void)c;assert(budget==100&&!subscriptions);calls++;resumes++;return resume_result;}
static bool nav_poll(void*c,risc_input_navigation_frame_v1*out){(void)c;calls++;*out=(risc_input_navigation_frame_v1){0};return true;}
static bool nav_claim(void*c,const risc_input_foreground_v1*v,size_t n){(void)c;(void)v;(void)n;calls++;return true;}
static bool nav_reset(void*c){(void)c;calls++;return true;}
static void sealed(canvas_sessions*g,uint64_t h,uint64_t c,const risc_canvas_presentation_v1*hp){
 assert(g->retained&&retained);
 unsigned before=calls;uint64_t ignored=0;risc_canvas_open_v1 q={sizeof(q),RISC_CANVAS_MONO1,RISC_CANVAS_RESPONSIVE,0,0};
 risc_canvas_frame_v1 f={.struct_size=sizeof(f)};risc_canvas_geometry_v1 geometry={.struct_size=sizeof(geometry)};
 assert(g->api.open(g,&q,&ignored)==RISC_CANVAS_RETAINED);
 assert(g->api.resume(g,c)==RISC_CANVAS_RETAINED&&g->api.begin_frame(g,h,&f)==RISC_CANVAS_RETAINED);
 assert(g->api.geometry(g,h,&geometry)==RISC_CANVAS_RETAINED);
 assert(hp->submit(hp->context,h,1,NULL,&ignored)==RISC_CANVAS_RETAINED);
 assert(hp->seed_previous(hp->context,h,1)==RISC_CANVAS_RETAINED);
 assert(g->api.close(g,h)==RISC_CANVAS_RETAINED&&g->api.close(g,c)==RISC_CANVAS_RETAINED);
 assert(prepare_sleep(NULL,h,100)==RISC_CANVAS_RETAINED&&resume_sleep(NULL,h,100)==RISC_CANVAS_RETAINED);
 assert(!canvas_sessions_stop(g)&&!quiesce()&&calls==before);
}
static void scenario(unsigned mode,bool navigation_only){
 format=RISC_DISPLAY_FORMAT_RGB565;canvas_sessions g={0};canvas_sessions_init(&g,&display,NULL,0);g.prototype.frames.alive=alive;
 risc_touch_power_api_v1 t={.base=touch_api,.power_tag=RISC_TOUCH_POWER_TAG,.power_version=1,.prepare=prepare_power,.resume=resume_power};t.base.struct_size=sizeof(t);
 const risc_input_navigation_api_v1 n={.api_version=1,.struct_size=sizeof(n),.poll=nav_poll,.foreground=nav_claim,.reset=nav_reset};
 risc_provider_dependency_v1 deps[]={{.capability_id=RISC_CANVAS_RASTER_CAPABILITY,.api_version=1,.api=&g.api},
  {.capability_id=navigation_only?"input.navigation":"input.touch.raw",.api_version=1,.api=navigation_only?(const void*)&n:(const void*)&t}};
 assert(start(deps,2));const risc_canvas_presentation_v1*hp=NULL,*cp=NULL;
 uint64_t h=open_view(&g,&hp);assert(!activate(NULL,h)&&!g.api.quiesce(&g,h));
 uint64_t c=open_view(&g,&cp);assert(!activate(NULL,c));
 unsigned before=calls,power_before=prepares;
 assert(prepare_sleep(NULL,h,100)==RISC_CANVAS_BUSY&&!preparing&&calls==before&&prepares==power_before);
 /* The rejected inactive-Home request cannot wedge foreground cleanup. */
 assert(!deactivate(NULL,c)&&!g.api.quiesce(&g,c));assert(!g.api.resume(&g,c)&&!activate(NULL,c)&&!g.api.quiesce(&g,c));
 if(mode==3){
  /* A historical binding prefix still admits normal input. Power requires
   * affirmative support; no speculative call beyond that shorter table. */
  assert(!deactivate(NULL,h));g.binding.struct_size=offsetof(risc_canvas_binding_v1,reserve_sleep);
  assert(!activate(NULL,h));before=calls;
  assert(!risc_canvas_input_sleep_supported(&api)&&prepare_sleep(NULL,h,100)==RISC_CANVAS_UNSUPPORTED&&calls==before);
  assert(!deactivate(NULL,h)&&!deactivate(NULL,c)&&!g.api.close(&g,h)&&!g.api.close(&g,c));stop();assert(canvas_sessions_stop(&g));return;
 }
 if(mode==1)prepare_result=RISC_TOUCH_POWER_RETAINED;
 if(mode==2)prepare_result=-77;
 if(mode==4)prepare_result=RISC_TOUCH_POWER_BUSY;
 if(mode==5)live=false;
 int rc=prepare_sleep(NULL,h,100);
 if(mode==1||mode==2||mode==5){assert(rc==RISC_CANVAS_RETAINED);sealed(&g,h,c,hp);return;}
 assert(rc==(mode==4?RISC_CANVAS_UNAVAILABLE:RISC_CANVAS_OK)&&g.sleep_owner==h&&preparing);
 before=calls;
 assert(g.binding.finish_sleep(&g,0,false)==RISC_CANVAS_STALE&&g.binding.finish_sleep(&g,c,false)==RISC_CANVAS_STALE);
 assert(g.binding.finish_sleep(&g,c,true)==RISC_CANVAS_STALE&&!g.retained&&g.sleep_owner==h);
 assert(g.binding.bind_inputs(&g,h,&touch_api,NULL)==RISC_CANVAS_BUSY&&calls==before);
 assert(g.api.resume(&g,c)==RISC_CANVAS_BUSY&&g.api.resume(&g,h)==RISC_CANVAS_BUSY);
 uint64_t ignored=0;risc_canvas_open_v1 q={sizeof(q),RISC_CANVAS_MONO1,RISC_CANVAS_RESPONSIVE,0,0};
 assert(g.api.open(&g,&q,&ignored)==RISC_CANVAS_BUSY&&deactivate(NULL,c)==RISC_CANVAS_BUSY);
 prepare_result=0;assert(!prepare_sleep(NULL,h,100));
 resume_result=mode==4?RISC_TOUCH_POWER_BUSY:0;
 if(mode==6)live=false;
 if(mode==7)resume_result=-77;
 rc=resume_sleep(NULL,h,100);
 if(mode==6||mode==7){assert(rc==RISC_CANVAS_RETAINED);sealed(&g,h,c,hp);return;}
 if(mode==4){assert(rc==RISC_CANVAS_UNAVAILABLE&&g.sleep_owner==h&&preparing);resume_result=0;rc=resume_sleep(NULL,h,100);}
 assert(!rc&&!g.sleep_owner&&!preparing);
 assert(!g.api.resume(&g,h)&&g.api.resume(&g,c)==RISC_CANVAS_BUSY);
 assert(!g.api.quiesce(&g,h)&&!g.api.resume(&g,c));
 assert(!deactivate(NULL,c)&&!g.api.close(&g,c));
 assert(!deactivate(NULL,h)&&!g.api.close(&g,h));stop();assert(canvas_sessions_stop(&g));
}
int main(int argc,char**argv){unsigned mode=argc==2?(unsigned)strtoul(argv[1],NULL,10):0;
 if(mode==0){scenario(0,true);scenario(0,false);}else scenario(mode,false);
 printf("Canvas multi-session power mode %u: exact owner, retry reservation, old-prefix refusal and aggregate custody PASS\n",mode);
}
