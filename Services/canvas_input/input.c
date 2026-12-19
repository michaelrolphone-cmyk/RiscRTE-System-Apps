/* Foreground-only input dependencies. Raster/TIMER Canvas has no dependency
 * edge to this provider, touch or navigation. Acquisition is explicit by Home. */
#include "RiscCanvasInputV1.h"
#include "RiscProviderV2.h"
#include "RiscTouchPowerV1.h"
#include "RiscRuntimeV1.h"
#include <string.h>
#include <stdlib.h>
static const risc_canvas_api_v1*core;
static const risc_touch_api_v1*touch;
static const risc_input_navigation_api_v1*navigation;
static bool started,retained;
/* Activation binds inputs to one logical view. Canvas owns actual physical
 * acquisition, releasing it on quiesce and reacquiring it on resume. An
 * inactive resident Home may therefore keep its binding while a foreground
 * uses the same companion. No input or power operation implicitly switches
 * ownership; the Canvas session arbiter checks every such acquisition. */
typedef struct input_session {
 struct input_session*next;
 uint64_t session;
 const risc_canvas_binding_v1*canvas;
} input_session;
static input_session*sessions,*preparing;
static risc_canvas_input_v1 api;
static int32_t input_result(int32_t rc){if(rc<RISC_CANVAS_UNSUPPORTED||rc>RISC_CANVAS_AGAIN){retained=true;return RISC_CANVAS_RETAINED;}return rc;}
static input_session*find_session(uint64_t session){
 if(!session)return NULL;
 for(input_session*s=sessions;s;s=s->next)if(s->session==session)return s;
 return NULL;
}
static int32_t activate(void*c,uint64_t session){
 (void)c;if(retained)return RISC_CANVAS_RETAINED;
 if(!started||!session)return RISC_CANVAS_INVALID;
 if(preparing)return RISC_CANVAS_BUSY;
 if(find_session(session))return RISC_CANVAS_OK;
 const risc_canvas_binding_v1*canvas=NULL;
 risc_canvas_open_input_binding_v1 request={.base={.struct_size=sizeof(request)},.binding_tag=RISC_CANVAS_BINDING_TAG,.binding_out=&canvas,.session=session};
 uint64_t queried=0;int rc=input_result(core->open(core->context,&request.base,&queried));
 if(rc)return rc;
 if(queried!=session||!risc_canvas_binding_get_v1(canvas)){retained=true;return RISC_CANVAS_RETAINED;}
 if(!risc_canvas_binding_sleep_supported(canvas))api.flags&=~RISC_CANVAS_INPUT_SLEEP_SUPPORTED;
 input_session*s=sessions;while(s&&s->session)s=s->next;
 if(!s){s=malloc(sizeof(*s));if(!s)return RISC_CANVAS_AGAIN;memset(s,0,sizeof(*s));s->next=sessions;sessions=s;}
 s->session=session;s->canvas=canvas;
 rc=input_result(canvas->bind_inputs(canvas->context,session,touch,navigation));
 if(rc==RISC_CANVAS_RETAINED)retained=true;
 else if(rc!=RISC_CANVAS_OK){s->session=0;s->canvas=NULL;}
 return rc;
}
static int32_t deactivate(void*c,uint64_t session){
 (void)c;if(retained)return RISC_CANVAS_RETAINED;
 if(preparing)return RISC_CANVAS_BUSY;
 input_session*s=find_session(session);
 if(!s){
  for(input_session*other=sessions;other;other=other->next)
   if(other->session)return RISC_CANVAS_STALE;
  return RISC_CANVAS_OK;
 }
 int rc=input_result(s->canvas->unbind_inputs(s->canvas->context,session));
 if(rc==RISC_CANVAS_RETAINED)retained=true;
 if(rc==RISC_CANVAS_OK){s->session=0;s->canvas=NULL;}
 return rc;
}
static int32_t sleep_result(input_session*s,int32_t rc){
 rc=input_result(rc);
 if(retained)(void)s->canvas->finish_sleep(s->canvas->context,s->session,false);
 return rc;
}
static int32_t power_result(input_session*s,int32_t rc){
 if(!risc_runtime_get_api(1)||rc==RISC_TOUCH_POWER_RETAINED||rc<RISC_TOUCH_POWER_INVALID||rc>RISC_TOUCH_POWER_OK){
  retained=true;(void)s->canvas->finish_sleep(s->canvas->context,s->session,false);return RISC_CANVAS_RETAINED;
 }
 return rc==RISC_TOUCH_POWER_OK?RISC_CANVAS_OK:RISC_CANVAS_UNAVAILABLE;
}
static int32_t prepare_sleep(void*c,uint64_t session,uint32_t budget){
 (void)c;if(retained)return RISC_CANVAS_RETAINED;
 input_session*s=find_session(session);
 if(!s||budget>RISC_TOUCH_POWER_MAX_BUDGET_MS)return RISC_CANVAS_INVALID;
 if(preparing&&preparing!=s)return RISC_CANVAS_BUSY;
 if(!risc_canvas_binding_sleep_supported(s->canvas))return RISC_CANVAS_UNSUPPORTED;
 const risc_touch_power_api_v1*power=risc_touch_power(touch);
 if(touch&&!power)return RISC_CANVAS_UNSUPPORTED;
 int rc=sleep_result(s,s->canvas->reserve_sleep(s->canvas->context,session));if(rc)return rc;
 if(!preparing){
  rc=sleep_result(s,s->canvas->unbind_inputs(s->canvas->context,session));
  if(rc){
   if(retained)return rc;
   int released=sleep_result(s,s->canvas->finish_sleep(s->canvas->context,session,true));
   return released?released:rc;
  }
 }
 preparing=s;return power?power_result(s,power->prepare(touch->context,budget)):RISC_CANVAS_OK;
}
static int32_t resume_sleep(void*c,uint64_t session,uint32_t budget){
 (void)c;if(retained)return RISC_CANVAS_RETAINED;
 input_session*s=find_session(session);
 if(!s||budget>RISC_TOUCH_POWER_MAX_BUDGET_MS)return RISC_CANVAS_INVALID;
 if(preparing&&preparing!=s)return RISC_CANVAS_BUSY;
 if(!preparing)return RISC_CANVAS_OK;
 if(!risc_canvas_binding_sleep_supported(s->canvas))return RISC_CANVAS_UNSUPPORTED;
 const risc_touch_power_api_v1*power=risc_touch_power(touch);
 if(touch&&!power)return RISC_CANVAS_UNSUPPORTED;
 int rc=sleep_result(s,s->canvas->reserve_sleep(s->canvas->context,session));if(rc)return rc;
 rc=power?power_result(s,power->resume(touch->context,budget)):RISC_CANVAS_OK;if(rc)return rc;
 rc=sleep_result(s,s->canvas->finish_sleep(s->canvas->context,session,true));
 if(!rc)preparing=NULL;
 return rc;
}
static bool start(const risc_provider_dependency_v1*deps,size_t count){
 if(started||sessions||retained||!deps)return false;
 core=NULL;
 for(size_t i=0;i<count;i++){
  if(!deps[i].capability_id||deps[i].api_version!=1||!deps[i].api)return false;
  for(size_t j=0;j<i;j++)if(!strcmp(deps[i].capability_id,deps[j].capability_id))return false;
  if(!strcmp(deps[i].capability_id,RISC_CANVAS_RASTER_CAPABILITY))core=deps[i].api;
  else if(!strcmp(deps[i].capability_id,"input.touch.raw"))touch=deps[i].api;
  else if(!strcmp(deps[i].capability_id,"input.navigation"))navigation=deps[i].api;
  else return false;
 }
 if(!core||!risc_canvas_get_v1(core,core->struct_size)||(!touch&&!navigation))return false;
 api.flags=(!touch||risc_touch_power(touch))?RISC_CANVAS_INPUT_SLEEP_SUPPORTED:0;
 started=true;return true;
}
static bool quiesce(void){
 if(retained||preparing)return false;
 for(input_session*s=sessions;s;s=s->next)if(s->session)return false;
 return true;
}
static void stop(void){
 if(!quiesce())return;
 while(sessions){input_session*s=sessions;sessions=s->next;free(s);}
 started=false;core=NULL;touch=NULL;navigation=NULL;
}
static risc_canvas_input_v1 api={1,sizeof(api),RISC_CANVAS_INPUT_TAG,NULL,activate,deactivate,prepare_sleep,resume_sleep,0};
static const risc_driver_v2 driver={2,sizeof(driver),"canvas-input",RISC_CANVAS_INPUT_CAPABILITY,1,&api,start,stop,quiesce};
__attribute__((visibility("default"))) const risc_driver_v2*t5_driver_get(uint32_t abi){return abi==2?&driver:NULL;}
