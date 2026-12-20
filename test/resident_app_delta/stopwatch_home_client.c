/* Witness around the unchanged owning controller. The dispatch underneath this
 * observer is the production inline bridge and actual Runtime callback. */
#include "RiscSceneResidentV1.h"
#include <assert.h>
static int32_t observe_dispatch(risc_scene_resident_v1 *,uint32_t);
static int32_t observe_poll(risc_scene_resident_v1 *,uint32_t,uint32_t);
#define risc_scene_resident_dispatch_v1 observe_dispatch
#define risc_scene_resident_poll_work_v1 observe_poll
#define app_main owning_stopwatch_app_main
#include STOPWATCH_SOURCE
#undef app_main
#undef risc_scene_resident_dispatch_v1
#undef risc_scene_resident_poll_work_v1
extern void canvas_resident_event(unsigned,int);
extern void stopwatch_home_result(uint32_t,bool);
static unsigned initialized,controls;
static int32_t observe_poll(risc_scene_resident_v1 *owner,uint32_t flags,uint32_t work){
 int32_t rc=risc_scene_resident_poll_work_v1(owner,flags,work);
 if(rc!=RISC_RESIDENT_OK&&rc!=RISC_RESIDENT_BUSY)
  fprintf(stderr,"Stopwatch poll scene_flags=%u work=%u result=%d\n",flags,work,rc);
 return rc;
}
__attribute__((visibility("default"))) void app_main(void){
 owning_stopwatch_app_main();
 fprintf(stderr,"Stopwatch return terminal=%d loaded=%d uncertain=%d running=%d resident=%d session=%llu elapsed=%u notice=%s\n",
         terminal,loaded,uncertain,clock_state.running,resident.enabled,
         (unsigned long long)session,clock_state.elapsed_ms,notice);
}
static int32_t observe_dispatch(risc_scene_resident_v1 *owner,uint32_t reason){
 sw_clock before=clock_state;
 risc_scene_navigation_v1 before_navigation=navigation;
 bool before_domain=utc_domain;
 if(reason==RISC_RESIDENT_CHECKPOINT_CONTROLS){
  assert(initialized==1&&++controls==1&&owner->enabled);
  assert(session==0&&loaded&&!uncertain&&!pending_pause&&clock_state.running);
  canvas_resident_event(5,1);
 }
 fprintf(stderr,"Stopwatch dispatch reason=%u closed_session=%llu\n",reason,(unsigned long long)session);
 int32_t rc=risc_scene_resident_dispatch_v1(owner,reason);
 fprintf(stderr,"Stopwatch dispatch reason=%u result=%d\n",reason,rc);
 if(reason==RISC_RESIDENT_CHECKPOINT_CONTROLS){
  assert(rc==RISC_RESIDENT_OK);
  assert(!memcmp(&clock_state,&before,sizeof(before)));
  assert(!memcmp(&navigation,&before_navigation,sizeof(navigation)));
  assert(utc_domain==before_domain&&!terminal&&session==0);
  canvas_resident_event(6,rc);
 }
 return rc;
}
__attribute__((visibility("default"))) int app_module_init(void){
 assert(initialized++==0);canvas_resident_event(8,1);return 0;
}
__attribute__((visibility("default"))) void app_module_fini(void){
 assert(initialized==1&&controls==1&&!terminal&&session==0);
 assert(loaded&&!uncertain&&!pending_pause&&utc_domain&&clock_state.running);
 for(unsigned i=0;i<4;i++)assert(!held[i]);
 stopwatch_home_result(clock_state.elapsed_ms,clock_state.running);
 canvas_resident_event(9,1);
}
__attribute__((destructor)) static void unloaded(void){
 if(initialized)canvas_resident_event(10,1);
}
