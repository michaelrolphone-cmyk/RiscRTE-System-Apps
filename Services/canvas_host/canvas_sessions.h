#pragma once
#include "canvas_provider.h"
/* Logical views survive a resident handoff. Only one session may own the
 * physical display/input at a time. Quiesce is the checked transfer boundary;
 * it never discards a lease, a pending receipt or uncertain custody.
 *
 * Slots keep stable extension contexts until provider stop, including after
 * close. A later open receives a new identity, so stale calls cannot revive a
 * closed view. Allocation grows only to the concurrent-session high water. */
typedef struct canvas_session_slot {
 struct canvas_session_slot *next;
 canvas_provider provider;
 risc_canvas_presentation_v1 presentation;
} canvas_session_slot;
typedef struct {
 canvas_provider prototype;
 canvas_session_slot *slots;
 uint64_t serial,sleep_owner;
 bool retained;
 risc_canvas_api_v1 api;
 risc_canvas_binding_v1 binding;
} canvas_sessions;

static int32_t canvas_sessions_live(canvas_sessions*g){
 if(g->retained)return RISC_CANVAS_RETAINED;
 for(canvas_session_slot*s=g->slots;s;s=s->next)
  if(!canvas_frames_alive(&s->provider.frames)){g->retained=true;return RISC_CANVAS_RETAINED;}
 if(!canvas_frames_alive(&g->prototype.frames)){g->retained=true;return RISC_CANVAS_RETAINED;}
 return RISC_CANVAS_OK;
}
static int32_t canvas_sessions_result(canvas_sessions*g,int32_t rc){
 if(rc<RISC_CANVAS_UNSUPPORTED||rc>RISC_CANVAS_AGAIN){g->retained=true;return RISC_CANVAS_RETAINED;}
 return canvas_sessions_live(g)?RISC_CANVAS_RETAINED:rc;
}
static int32_t canvas_sessions_find(canvas_sessions*g,uint64_t session,canvas_provider**out){
 int32_t rc=canvas_sessions_live(g);if(rc)return rc;
 if(!session)return RISC_CANVAS_STALE;
 for(canvas_session_slot*s=g->slots;s;s=s->next)
  if(s->provider.frames.session==session){*out=&s->provider;return RISC_CANVAS_OK;}
 return RISC_CANVAS_STALE;
}
static int32_t canvas_sessions_turn(canvas_sessions*g,canvas_provider*next){
 int32_t rc=canvas_sessions_live(g);if(rc)return rc;
 if(g->sleep_owner&&(!next||next->frames.session!=g->sleep_owner))return RISC_CANVAS_BUSY;
 for(canvas_session_slot*s=g->slots;s;s=s->next){
  canvas_provider*p=&s->provider;
  if(p==next||!p->frames.session)continue;
  if(!p->frames.quiesced||p->frames.lease||p->frames.seeded.frame||p->subscription||p->claimed)return RISC_CANVAS_BUSY;
  for(canvas_receipt_node*n=p->frames.receipts;n;n=n->next)
   if(!canvas_receipt_settled(n->state))return RISC_CANVAS_BUSY;
 }
 return RISC_CANVAS_OK;
}
#define CANVAS_SESSION_ROUTE(body) canvas_sessions*g=ctx;canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;return canvas_sessions_result(g,(body))
static int32_t canvas_sessions_geometry(void*ctx,uint64_t s,risc_canvas_geometry_v1*out){CANVAS_SESSION_ROUTE(canvas_provider_geometry(p,s,out));}
static int32_t canvas_sessions_begin(void*ctx,uint64_t s,risc_canvas_frame_v1*out){CANVAS_SESSION_ROUTE(canvas_provider_begin(p,s,out));}
static int32_t canvas_sessions_submit(void*ctx,uint64_t s,uint64_t lease,uint64_t*out){CANVAS_SESSION_ROUTE(canvas_provider_submit(p,s,lease,out));}
static int32_t canvas_sessions_cancel(void*ctx,uint64_t s,uint64_t lease){CANVAS_SESSION_ROUTE(canvas_provider_cancel(p,s,lease));}
static int32_t canvas_sessions_poll(void*ctx,uint64_t s,uint64_t receipt,risc_canvas_receipt_v1*out){CANVAS_SESSION_ROUTE(canvas_provider_poll(p,s,receipt,out));}
static int32_t canvas_sessions_forget(void*ctx,uint64_t s,uint64_t receipt){CANVAS_SESSION_ROUTE(canvas_provider_forget(p,s,receipt));}
static int32_t canvas_sessions_next(void*ctx,uint64_t s,risc_canvas_event_v1*out){CANVAS_SESSION_ROUTE(canvas_provider_next(p,s,out));}
static int32_t canvas_sessions_contacts(void*ctx,uint64_t s,risc_canvas_event_v1*out,size_t capacity,size_t*count,uint64_t*sequence){CANVAS_SESSION_ROUTE(canvas_provider_contacts(p,s,out,capacity,count,sequence));}
static int32_t canvas_sessions_quiesce(void*ctx,uint64_t s){CANVAS_SESSION_ROUTE(canvas_provider_quiesce(p,s));}
static int32_t canvas_sessions_close(void*ctx,uint64_t s){
 canvas_sessions*g=ctx;canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;
 /* The companion must release its logical binding before the session dies. */
 if(p->companion_bound)return RISC_CANVAS_BUSY;
 return canvas_sessions_result(g,canvas_provider_close(p,s));
}
static int32_t canvas_sessions_resume(void*ctx,uint64_t s){
 canvas_sessions*g=ctx;canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;
 rc=canvas_sessions_turn(g,p);return rc?rc:canvas_sessions_result(g,canvas_provider_resume(p,s));
}
static int32_t canvas_sessions_present(void*ctx,uint64_t s,uint64_t lease,const risc_canvas_present_v1*intent,uint64_t*out){CANVAS_SESSION_ROUTE(canvas_provider_present(p,s,lease,intent,out));}
static int32_t canvas_sessions_seed(void*ctx,uint64_t s,uint64_t lease){CANVAS_SESSION_ROUTE(canvas_provider_seed(p,s,lease));}
static int32_t canvas_sessions_orientation(void*ctx,uint64_t s,uint32_t orientation,uint32_t reverse){CANVAS_SESSION_ROUTE(canvas_provider_orientation(p,s,orientation,reverse));}
static int32_t canvas_sessions_copy(void*ctx,uint64_t s,uint32_t revision,void*out,size_t bytes,uint32_t stride){CANVAS_SESSION_ROUTE(canvas_provider_copy_completed(p,s,revision,out,bytes,stride));}
static int32_t canvas_sessions_bind(void*ctx,uint64_t s,const risc_touch_api_v1*t,const risc_input_navigation_api_v1*n){
 canvas_sessions*g=ctx;canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;
 rc=canvas_sessions_turn(g,p);return rc?rc:canvas_sessions_result(g,canvas_provider_bind_inputs(p,s,t,n));
}
static int32_t canvas_sessions_unbind(void*ctx,uint64_t s){CANVAS_SESSION_ROUTE(canvas_provider_unbind_inputs(p,s));}
static int32_t canvas_sessions_reserve_sleep(void*ctx,uint64_t s){
 canvas_sessions*g=ctx;canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;
 rc=canvas_sessions_turn(g,p);if(rc)return rc;
 rc=canvas_sessions_result(g,canvas_provider_reserve_sleep(p,s));
 if(!rc)g->sleep_owner=s;
 return rc;
}
static int32_t canvas_sessions_finish_sleep(void*ctx,uint64_t s,bool restored){
 canvas_sessions*g=ctx;
 /* Unknown physical preparation/resume seals every session without calling
  * Runtime or any physical provider after the unconfirmed outcome. */
 if(!s||g->sleep_owner!=s)return RISC_CANVAS_STALE;
 if(!restored){g->retained=true;return RISC_CANVAS_RETAINED;}
 canvas_provider*p=NULL;int32_t rc=canvas_sessions_find(g,s,&p);if(rc)return rc;
 rc=canvas_sessions_result(g,canvas_provider_finish_sleep(p,s,true));
 if(!rc)g->sleep_owner=0;
 return rc;
}
#undef CANVAS_SESSION_ROUTE
static int32_t canvas_sessions_open(void*ctx,const risc_canvas_open_v1*request,uint64_t*out){
 canvas_sessions*g=ctx;int32_t rc=canvas_sessions_live(g);if(rc)return rc;
 if(!request||request->struct_size<sizeof(*request)||!out)return RISC_CANVAS_INVALID;
 if(request->struct_size>=sizeof(risc_canvas_open_input_binding_v1)){
  const risc_canvas_open_input_binding_v1*q=(const risc_canvas_open_input_binding_v1*)request;
  if(q->binding_tag==RISC_CANVAS_BINDING_TAG){
   if(!q->binding_out||request->encoding||request->layout||request->logical_width||request->logical_height)return RISC_CANVAS_INVALID;
   *q->binding_out=NULL;canvas_provider*p=NULL;rc=canvas_sessions_find(g,q->session,&p);if(rc)return rc;
   *q->binding_out=&g->binding;*out=q->session;return RISC_CANVAS_OK;
  }
 }
 rc=canvas_sessions_turn(g,NULL);if(rc)return rc;
 if(g->serial==UINT64_MAX)return RISC_CANVAS_UNAVAILABLE;
 canvas_session_slot*slot=g->slots;
 while(slot&&slot->provider.frames.session)slot=slot->next;
 if(!slot){slot=malloc(sizeof(*slot));if(!slot)return RISC_CANVAS_AGAIN;memset(slot,0,sizeof(*slot));slot->next=g->slots;g->slots=slot;}
 canvas_provider*p=&slot->provider;
 canvas_provider_init(p,g->prototype.frames.display,g->prototype.touch,g->prototype.rotation);
 p->navigation=g->prototype.navigation;p->preferred_format=g->prototype.preferred_format;p->touch_rotation=g->prototype.touch_rotation;
 p->frames.alive=g->prototype.frames.alive;p->frames.cooperate=g->prototype.frames.cooperate;p->frames.cooperate_context=g->prototype.frames.cooperate_context;
 p->frames.serial=g->serial;
 /* Never publish the underlying per-view extension table, including on an
  * authority loss after open. All caller-visible operations keep the shared
  * retention fence and session arbiter. */
 const risc_canvas_open_presentation_v1*extended=NULL;
 const risc_canvas_presentation_v1*ignored=NULL;
 risc_canvas_open_presentation_v1 local={0};
 if(request->struct_size>=sizeof(local)){
  extended=(const risc_canvas_open_presentation_v1*)request;
  if(extended->presentation_tag!=RISC_CANVAS_PRESENTATION_TAG||!extended->presentation_out)return RISC_CANVAS_UNSUPPORTED;
  *extended->presentation_out=NULL;local=*extended;local.base.struct_size=sizeof(local);local.presentation_out=&ignored;
 }
 uint64_t opened=0;
 rc=canvas_provider_open(p,extended?&local.base:request,&opened);rc=canvas_sessions_result(g,rc);if(rc)return rc;
 g->serial=p->frames.session;
 slot->presentation=p->presentation;slot->presentation.context=g;
 slot->presentation.submit=canvas_sessions_present;slot->presentation.seed_previous=canvas_sessions_seed;
 slot->presentation.orientation=canvas_sessions_orientation;slot->presentation.copy_completed=canvas_sessions_copy;
 if(extended)*extended->presentation_out=&slot->presentation;
 *out=opened;
 return RISC_CANVAS_OK;
}
static inline bool canvas_sessions_idle(const canvas_sessions*g){
 if(g->retained||g->sleep_owner||g->prototype.frames.retained)return false;
 for(const canvas_session_slot*s=g->slots;s;s=s->next){const canvas_provider*p=&s->provider;
  if(p->frames.retained||p->frames.session||p->frames.lease||p->frames.receipts||p->subscription||p->claimed||p->companion_bound)return false;
 }
 return true;
}
static inline void canvas_sessions_init(canvas_sessions*g,const risc_display_output_api_v1*d,const risc_touch_api_v1*t,uint32_t rotation){
 /* Called only after a clean provider stop, which freed the slot registry. */
 memset(g,0,sizeof(*g));canvas_provider_init(&g->prototype,d,t,rotation);
 g->api=(risc_canvas_api_v1){1,sizeof(g->api),RISC_CANVAS_TAG,g,canvas_sessions_open,canvas_sessions_geometry,canvas_sessions_begin,canvas_sessions_submit,canvas_sessions_cancel,canvas_sessions_poll,canvas_sessions_forget,canvas_sessions_next,canvas_sessions_contacts,canvas_sessions_quiesce,canvas_sessions_resume,canvas_sessions_close};
 g->binding=(risc_canvas_binding_v1){sizeof(g->binding),1,RISC_CANVAS_BINDING_TAG,g,canvas_sessions_bind,canvas_sessions_unbind,canvas_sessions_reserve_sleep,canvas_sessions_finish_sleep};
}
static inline bool canvas_sessions_stop(canvas_sessions*g){
 if(!canvas_sessions_idle(g))return false;
 while(g->slots){canvas_session_slot*s=g->slots;g->slots=s->next;free(s);}
 g->prototype.frames.display=NULL;g->prototype.touch=NULL;g->prototype.navigation=NULL;return true;
}
