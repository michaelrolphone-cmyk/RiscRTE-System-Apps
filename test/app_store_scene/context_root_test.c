/* Production App Store root + shared Files controller + settings controller.
 * Context/catalog/storage/resident endpoints are deterministic. Pending effect
 * injection represents an already committed preference, never a storage write. */
#define main baseline_main_loop_tests
#include "main_loop_test.c"
#undef main
#include "../../Apps/app_store_scene_background.c"

static unsigned scenario,context_steps,context_captures,context_pauses,workflow_events;
static unsigned catalog_reads,launches,effect_applies,effect_progress,settings_calls;
static unsigned update_status_reads,context_acquisitions;
static bool capture_live,context_closed,effect_injected;
static int32_t context_get(void *owner,const char *key,void *bytes,uint32_t capacity,uint32_t *size){
 (void)owner;io();assert(!capture_live);*size=0;
 if(!strcmp(key,"contexts_on")){const uint8_t b[]={'C',1,1,1^0xa5};assert(capacity>=sizeof(b));memcpy(bytes,b,sizeof(b));*size=sizeof(b);return RISC_KEY_VALUE_OK;}
 if(!strcmp(key,"quick_radio")){const uint8_t b[]={'Q',1,PORTABLE_RADIO_WIFI,PORTABLE_RADIO_WIFI^0xa5};assert(capacity>=sizeof(b));memcpy(bytes,b,sizeof(b));*size=sizeof(b);return RISC_KEY_VALUE_OK;}
 return RISC_KEY_VALUE_NOT_FOUND;
}
static int32_t context_put(void *owner,const char *key,const void *bytes,uint32_t size){
 (void)owner;(void)key;(void)bytes;(void)size;assert(!"No preference write belongs to these root scenarios");return RISC_KEY_VALUE_IO;
}
static const risc_key_value_v1 context_kv={1,sizeof(context_kv),NULL,context_get,context_put};
static bool context_step(void *owner,const contexts_policy_v1 *policy){
 (void)owner;io();assert(app_store_scene_background_safe());assert(policy->enabled&&policy->audio_allowed);
 ++context_steps;capture_live=true;return true;
}
static bool context_pause(void *owner){(void)owner;io();++context_pauses;capture_live=false;return true;}
static bool context_capture(void *owner){
 (void)owner;io();assert(capture_live&&app_store_scene_background_safe());++context_captures;
 return scenario!=7;
}
static bool context_status(void *owner,contexts_status_v1 *out){
 (void)owner;io();*out=(contexts_status_v1){.struct_size=sizeof(*out)};return true;
}
static bool context_claim(void *owner,uint32_t source,uint32_t slot,const char *name,uint32_t generation){
 (void)owner;(void)source;(void)slot;(void)name;(void)generation;assert(!"No room preset in this fixture");return false;
}
static bool context_result(void *owner,uint32_t source,uint32_t generation,uint32_t result){
 (void)owner;(void)source;(void)generation;(void)result;assert(!"No room preset result in this fixture");return false;
}
static const contexts_service_v1 context_service={.api_version=1,.struct_size=sizeof(context_service),.step=context_step,.pause=context_pause,.status=context_status,.claim_preset=context_claim,.preset_result=context_result,.capture_audio=context_capture};
static int32_t app_snapshot(void *owner,risc_app_catalog_snapshot_v1 *out){
 (void)owner;io();++catalog_reads;*out=(risc_app_catalog_snapshot_v1){.struct_size=sizeof(*out),.generation=(scenario==3&&catalog_reads>1)?2u:1u,.count=1};return RISC_APP_CATALOG_OK;
}
static int32_t app_get(void *owner,uint64_t generation,uint32_t index,risc_app_catalog_entry_v1 *out){
 (void)owner;io();assert(generation==1&&index==0);*out=(risc_app_catalog_entry_v1){.struct_size=sizeof(*out),.flags=scenario==4?0:RISC_APP_CATALOG_AVAILABLE};strcpy(out->file_name,"file_browser.elf");return RISC_APP_CATALOG_OK;
}
static const risc_app_catalog_v1 app_catalog={.api_version=1,.struct_size=sizeof(app_catalog),.snapshot=app_snapshot,.get=app_get};
static bool startup_status(void *owner,software_update_status_v1 *out){
 ++update_status_reads;if((scenario==12&&update_status_reads==1)||scenario==15)return false;
 return ustatus(owner,out);
}
static software_update_v1 startup_service;
static bool context_acquire(const char *name,uint32_t version,uint64_t instance,risc_runtime_capability_v1 *grant){
 io();if(version!=1)return false;
 if(!strcmp(name,CONTEXTS_SERVICE_CAPABILITY)){assert(!instance&&app_store_scene_background_safe());++context_acquisitions;grant->api=&context_service;}
 else if(scenario>=12&&!strcmp(name,SOFTWARE_UPDATE_APPS_CAPABILITY))grant->api=&startup_service;
 else if(!strcmp(name,RISC_KEY_VALUE_CAPABILITY)&&instance==1)grant->api=&context_kv;
 else if(!strcmp(name,RISC_APP_CATALOG_CAPABILITY))grant->api=&app_catalog;
 else return acquire_(name,version,instance,grant);
 grant->slot=2;grant->generation=1;return true;
}
static bool context_release(risc_runtime_capability_v1 *grant){
 io();assert(!capture_live);
 if(grant->api==&context_service)context_closed=true;
 return release_(grant);
}
static bool request_launch(const char *route){
 io();assert(context_closed&&!capture_live&&!as_session&&!as_scene_grant.api&&!asc.service_grant.api);
 assert(!strcmp(route,"file_browser.elf"));++launches;return true;
}
static int32_t context_checkpoint(uint64_t token,const risc_resident_request_v1 *request,risc_resident_reply_v1 *reply){
 io();assert(token==42);
 if(request->reason==RISC_RESIDENT_CHECKPOINT_POLL){
  /* Actual Runtime invokes the native appExitSafe barrier for POLL, even if
   * idle/policy flags are inhibited. Live capture is never legal here. */
  assert(!capture_live&&app_store_scene_background_safe());++polls;if(as_context_message_pending||as_effects.phase)assert((request->flags&(RISC_RESIDENT_POLL_INHIBIT_IDLE|RISC_RESIDENT_POLL_INHIBIT_POLICY))==(RISC_RESIDENT_POLL_INHIBIT_IDLE|RISC_RESIDENT_POLL_INHIBIT_POLICY));
  return RISC_RESIDENT_OK;
 }
 assert(!capture_live&&!as_session);++settings_calls;
 if(request->reason==RISC_SETTINGS_QUERY(RISC_SETTINGS_BRIGHTNESS)){
  if(scenario==11){reply->flags=RISC_RESIDENT_REPLY_REDRAW;return RISC_RESIDENT_BUSY;}
  return scenario==6?RISC_RESIDENT_BUSY:RISC_RESIDENT_OK;
 }
 if(request->reason==RISC_SETTINGS_APPLY(RISC_SETTINGS_BRIGHTNESS)){++effect_applies;return RISC_RESIDENT_OK;}
 if(request->reason==RISC_SETTINGS_PROGRESS(RISC_SETTINGS_BRIGHTNESS)){++effect_progress;return RISC_RESIDENT_OK;}
 for(unsigned result=1;result<=3;result++)if(request->reason==RISC_SETTINGS_RESULT(RISC_SETTINGS_BRIGHTNESS,result)){
  unsigned expected=scenario==5&&!effect_progress?RISC_SETTINGS_PENDING:RISC_SETTINGS_APPLIED;
  return result==expected?RISC_RESIDENT_OK:RISC_RESIDENT_BUSY;
 }
 (void)reply;assert(!"Unexpected resident effect");return RISC_RESIDENT_RETAINED;
}
static bool context_resident(risc_resident_client_v1 *client){
 io();*client=(risc_resident_client_v1){.api_version=1,.struct_size=sizeof(*client),.invocation=42,.role=RISC_RESIDENT_ROLE_FOREGROUND,.checkpoint=context_checkpoint};return true;
}
static int32_t context_next(void *owner,uint64_t token,risc_scene_event_v1 *out){
 (void)owner;io();assert(token==1);++nexts;
 if(scenario==13&&!workflow_events){assert(!context_acquisitions&&!as_background_initialized&&asc.status.resources_open);++workflow_events;return event(out,ASP_CANCEL,false);}
 if((scenario==1||scenario==10)&&yields==1&&!workflow_events){
  if(scenario==10){files_bg.status.pending_effects|=1u<<RISC_SETTINGS_BRIGHTNESS;effect_injected=true;}
  char text[33]="Saved Context message";assert(app_store_scene_background_message(text));memset(text,'x',sizeof(text));
  assert(!strcmp(as_context_message,"Saved Context message"));++workflow_events;
  /* An action from the previously committed screen cannot escape the modal. */
  return event(out,ASP_CHECK,false);
 }
 if((scenario==1||scenario==10)&&as_document.cancel_action==ASP_CONTEXT_DISMISS&&workflow_events==1){++workflow_events;return event(out,ASP_CONTEXT_DISMISS,true);}
 if(scenario>=2&&scenario<=4&&yields==1&&!workflow_events){
  /* The canonical workflow dispatcher pauses Context capture before calling
   * the root's copied launch hook. */
  assert(app_store_scene_background_pause());
  const char name[33]="file_browser.elf";assert(app_store_scene_background_launch(name)== (scenario==2));++workflow_events;
  if(scenario!=2)assert(!as_launch[0]);
 }
 if((scenario==5||scenario==6||scenario==9||scenario==11)&&yields==1&&!effect_injected){
  /* The shared persistence/controller suite separately proves claim/write/
   * result ordering. Here the actual root consumes its copied effect bit. */
  files_bg.status.pending_effects|=1u<<RISC_SETTINGS_BRIGHTNESS;effect_injected=true;
 }
 if(scenario==8&&yields==1&&!workflow_events){
  assert(app_store_scene_background_pause());assert(!capture_live);asc.radio_owned=true;asc.connecting=true;
  unsigned before=context_steps+context_captures+context_pauses;
  assert(app_store_scene_background_capture()&&app_store_scene_background_step(true)&&app_store_scene_background_pause());
  assert(before==context_steps+context_captures+context_pauses);
  asc.radio_owned=asc.connecting=false;++workflow_events;
 }
 if((scenario==16||scenario==17)&&yields==1&&!workflow_events){
  assert(app_store_scene_background_pause());assert(!capture_live);
  if(scenario==16){asc.radio_owned=asc.connecting=asc.cleanup_pending=true;}
  else {test_state.state=SOFTWARE_UPDATE_DOWNLOAD;test_state.resources_open=true;assert(asc_status(&asc));}
  ++workflow_events;
 }
 return RISC_SCENE_IDLE;
}
static bool context_exit(void){
 io();if(scenario==5||scenario==9||scenario==10)return effect_injected&&!as_effects.phase&&!app_store_scene_background_effects();
 return yields>=5;
}
static void context_yield(uint32_t milliseconds){(void)milliseconds;io();++yields;assert(yields<(scenario==15?300u:32u));}
static int32_t context_open(void *owner,const risc_components_document_v1 *document,const risc_scene_navigation_v1 *navigation,uint64_t *token){
 if(scenario==14){io();assert(!context_acquisitions&&!as_background_initialized&&asc.status.resources_open);++opens;return RISC_SCENE_INVALID;}
 return sopen(owner,document,navigation,token);
}
int main(int argc,char **argv){
 assert(argc==2);scenario=(unsigned)atoi(argv[1]);assert(scenario<=17);mode=11;startup_service=service;startup_service.status=startup_status;
 test_rt=(risc_runtime_api_v1){.api_version=1,.struct_size=sizeof(test_rt),.acquire=context_acquire,.release=context_release,.health=health_,.monotonic_ms=mono_,.yield_ms=context_yield,.exit_requested=context_exit,.retain_invocation=retain_,.resident_shell=context_resident,.request_launch=request_launch};test_other=test_rt;
 scene=(risc_scene_components_api_v1){.lifecycle={.base={.api_version=1,.struct_size=sizeof(scene),.next=context_next,.snapshot=snapshot,.close=sclose},.configure=configure},.tag=RISC_COMPONENTS_TAG,.version=1,.open=context_open,.update=supdate};
 test_state=(software_update_status_v1){.struct_size=sizeof(test_state),.state=(scenario==13||scenario==14)?SOFTWARE_UPDATE_VERIFYING:SOFTWARE_UPDATE_LIST,.count=1,.resources_open=scenario==13||scenario==14};
 app_main();
 if(scenario==7){assert(retained==1&&context_captures==1&&!context_closed);}
 else if(scenario==11){assert(retained==1&&!context_closed&&settings_calls==1&&!effect_applies);}
 else if(scenario==15){assert(retained==1&&!context_acquisitions&&!released&&cancels==256&&yields==256);}
 else if(scenario==12||scenario==14){assert(!retained&&!context_acquisitions&&!context_closed&&cancels&&released==2);if(scenario==14)assert(opens==1&&!closes);}
 else {
  assert(!retained&&context_closed&&!capture_live&&context_steps&&context_pauses);
  if(scenario==0)assert(context_captures&&!polls&&!steps);
  if(scenario==1)assert(workflow_events==2&&!as_context_message_pending&&!launches&&!steps);
  if(scenario==2)assert(launches==1&&catalog_reads==2);
  if(scenario==3||scenario==4)assert(!launches&&!as_launch[0]&&catalog_reads==2);
  if(scenario==5)assert(effect_applies==1&&effect_progress==1&&!app_store_scene_background_effects());
  if(scenario==6)assert(!effect_applies&&app_store_scene_background_effects()&&(strstr(asc.message,"Host settings")||cancels));
  if(scenario==8)assert(workflow_events==1&&context_captures);
  if(scenario==9)assert(effect_applies==1&&!effect_progress&&!app_store_scene_background_effects());
  if(scenario==10)assert(workflow_events==2&&!as_context_message_pending&&effect_applies==1&&!app_store_scene_background_effects());
  if(scenario==13)assert(workflow_events==1&&!steps&&context_acquisitions==1);
  if(scenario==16||scenario==17)assert(workflow_events==1&&!polls);
 }
 printf("App Store Context root scenario %u passed\n",scenario);return 0;
}
