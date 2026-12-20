#include <assert.h>
#include <stdio.h>
#include "canvas_sessions.h"
#include "../../Services/canvas_input/input.c"
static unsigned format,subscriptions,calls,unsubscribes;
static bool pending,refuse_unsubscribe,live=true;
static uint64_t token;
static unsigned char pixels[9*13*2];
const risc_runtime_api_v1*risc_runtime_get_api(uint32_t v){static const risc_runtime_api_v1 r={.api_version=1,.struct_size=sizeof(r)};return v==1&&live?&r:NULL;}
static bool alive(void*c){(void)c;return live;}
static bool info(void*c,risc_display_info_v1*out){(void)c;calls++;*out=(risc_display_info_v1){.width=9,.height=13,.supported_formats=RISC_DISPLAY_FORMAT_BIT(format)};return true;}
static bool acquire(void*c,uint32_t f,risc_display_surface_v1*out){(void)c;calls++;assert(!pending&&f==format);unsigned stride=f==5?18:2;*out=(risc_display_surface_v1){1,pixels,9,13,stride,stride*13,f};return true;}
static void release(void*c,uint64_t f){(void)c;calls++;assert(f==1);}
static bool submit(void*c,uint64_t f,const risc_display_rect_v1*d,size_t n,const risc_display_present_options_v1*o,uint64_t*out){(void)c;(void)d;(void)n;(void)o;calls++;assert(f==1&&!pending);pending=true;*out=++token;return true;}
static bool status(void*c,uint64_t t,risc_display_present_status_v1*out){(void)c;calls++;assert(t==token);out->state=pending?RISC_DISPLAY_PRESENT_ACTIVE:RISC_DISPLAY_PRESENT_COMPLETE;return true;}
static uint64_t subscribe(void*c){(void)c;calls++;assert(!subscriptions);subscriptions++;return 7;}
static bool unsubscribe(void*c,uint64_t id){(void)c;calls++;assert(id==7&&subscriptions==1);unsubscribes++;if(refuse_unsubscribe)return false;subscriptions--;return true;}
static bool touch_poll(void*c,size_t n){(void)c;(void)n;calls++;return true;}
static int32_t touch_next(void*c,uint64_t id,risc_touch_event_v1*out){(void)c;(void)id;(void)out;calls++;return 0;}
static bool touch_snapshot(void*c,risc_touch_snapshot_v1*out){(void)c;calls++;*out=(risc_touch_snapshot_v1){.sequence=1,.width=9,.height=13};return true;}
static risc_display_output_api_v1 display={.api_version=1,.struct_size=sizeof(display),.get_info=info,.acquire=acquire,.release=release,.submit=submit,.present_status=status};
static const risc_touch_api_v1 touch_api={1,sizeof(touch_api),NULL,subscribe,unsubscribe,touch_poll,touch_next,touch_snapshot};
static uint64_t open_view(canvas_sessions*g,const risc_canvas_presentation_v1**presentation){
 risc_canvas_open_presentation_v1 q={.base={sizeof(q),RISC_CANVAS_RGB565_ADAPTIVE,RISC_CANVAS_RESPONSIVE,0,0},.presentation_tag=RISC_CANVAS_PRESENTATION_TAG,.presentation_out=presentation};
 uint64_t session=0;assert(g->api.open(g,&q.base,&session)==RISC_CANVAS_OK);return session;
}
static void run(unsigned f){
 format=f;pending=false;canvas_sessions g={0};canvas_sessions_init(&g,&display,NULL,0);g.prototype.frames.alive=alive;
 risc_provider_dependency_v1 deps[]={{.capability_id=RISC_CANVAS_RASTER_CAPABILITY,.api_version=1,.api=&g.api},{.capability_id="input.touch.raw",.api_version=1,.api=&touch_api}};
 assert(start(deps,2));
 const risc_canvas_presentation_v1*hp=NULL,*cp=NULL;uint64_t home=open_view(&g,&hp);assert(!activate(NULL,home)&&subscriptions==1);
 risc_canvas_frame_v1 frame={.struct_size=sizeof(frame)};assert(!g.api.begin_frame(&g,home,&frame));
 risc_canvas_open_v1 q={sizeof(q),RISC_CANVAS_MONO1,RISC_CANVAS_RESPONSIVE,0,0};uint64_t untouched=99;
 assert(g.api.open(&g,&q,&untouched)==RISC_CANVAS_BUSY&&untouched==99);
 assert(g.api.quiesce(&g,home)==RISC_CANVAS_BUSY);
 uint64_t receipt=0;assert(!hp->submit(hp->context,home,frame.lease,NULL,&receipt));
 assert(g.api.quiesce(&g,home)==RISC_CANVAS_AGAIN&&subscriptions==1);
 assert(g.api.open(&g,&q,&untouched)==RISC_CANVAS_BUSY);
 pending=false;risc_canvas_receipt_v1 state={.struct_size=sizeof(state)};assert(!g.api.poll(&g,home,receipt,&state));
 assert(!g.api.forget_receipt(&g,home,receipt));assert(!g.api.quiesce(&g,home)&&!subscriptions);
 /* Home retains its logical input binding, as the native faces view does. */
 uint64_t child=open_view(&g,&cp);assert(child!=home&&!activate(NULL,child)&&subscriptions==1);
 assert(g.api.resume(&g,home)==RISC_CANVAS_BUSY&&subscriptions==1);
 assert(!cp->orientation(cp->context,child,RISC_CANVAS_ORIENTATION_LANDSCAPE,0));
 risc_canvas_geometry_v1 cg={.struct_size=sizeof(cg)},hg={.struct_size=sizeof(hg)};
 assert(!g.api.geometry(&g,child,&cg)&&cg.width==13&&cg.height==9);
 assert(!g.api.geometry(&g,home,&hg)&&hg.width==9&&hg.height==13);
 assert(!g.api.quiesce(&g,child)&&!subscriptions);
 assert(!g.api.resume(&g,home)&&subscriptions==1);
 assert(g.api.resume(&g,child)==RISC_CANVAS_BUSY);
 assert(!g.api.quiesce(&g,home)&&!subscriptions);
 assert(!g.api.resume(&g,child)&&subscriptions==1);
 assert(g.api.close(&g,child)==RISC_CANVAS_BUSY); /* companion still owns binding */
 assert(!deactivate(NULL,child)&&!g.api.close(&g,child));
 assert(cp->orientation(cp->context,child,RISC_CANVAS_ORIENTATION_DEFAULT,0)==RISC_CANVAS_STALE);
 uint64_t next=open_view(&g,&cp);assert(next!=home&&next!=child);
 assert(g.api.resume(&g,child)==RISC_CANVAS_STALE&&activate(NULL,child)==RISC_CANVAS_STALE);
 assert(!g.api.close(&g,next));assert(!deactivate(NULL,home)&&!g.api.close(&g,home));
 assert(quiesce());stop();assert(canvas_sessions_idle(&g)&&canvas_sessions_stop(&g));
 assert(!subscriptions);
}
int main(void){run(RISC_DISPLAY_FORMAT_RGB565);run(RISC_DISPLAY_FORMAT_MONO1);
 canvas_sessions g={0};canvas_sessions_init(&g,&display,&touch_api,0);g.prototype.frames.alive=alive;
 const risc_canvas_presentation_v1*hp=NULL,*cp=NULL;uint64_t h=open_view(&g,&hp);assert(!g.api.quiesce(&g,h));uint64_t c=open_view(&g,&cp);
 refuse_unsubscribe=true;assert(g.api.quiesce(&g,c)==RISC_CANVAS_RETAINED);unsigned at=calls;
 assert(g.api.resume(&g,h)==RISC_CANVAS_RETAINED&&g.api.close(&g,h)==RISC_CANVAS_RETAINED&&g.api.close(&g,c)==RISC_CANVAS_RETAINED);
 assert(!canvas_sessions_idle(&g)&&!canvas_sessions_stop(&g)&&calls==at);
 puts("Canvas sessions: RGB/MONO1 shared Home/foreground binding, pending/lease exclusion, isolated geometry, stable identities and aggregate retained custody PASS");
 return 0;
}
