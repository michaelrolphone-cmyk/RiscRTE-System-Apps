/* Shared semantic presenter. No application/domain code or product IDs. */
#include "RiscScenePointerV1.h"
#include "pointer_gesture.h"
#include "../canvas_host/canvas_provider.h"
#include "RiscSceneKeypadV1.h"
/* Explicit source profile: the default remains the complete presenter. */
#ifndef SCENE_HOST_WATCH_240
#define SCENE_HOST_WATCH_240 0
#endif
#ifndef SCENE_HOST_TELEMETRY
#define SCENE_HOST_TELEMETRY 1
#endif
#if SCENE_HOST_TELEMETRY != 0 && SCENE_HOST_TELEMETRY != 1
#error "SCENE_HOST_TELEMETRY must be 0 or 1"
#endif
#include <stdlib.h>
#include "RiscProviderV2.h"
#include "RiscRuntimeV1.h"
#include "RiscRuntimeHostControlV1.h"
#include "RiscDisplayOutputV1.h"
#include "PortableSafeViewport.h"
#include "RiscTouchV1.h"
#include "RiscInputNavigationV1.h"
#include "RiscPlatformClockV1.h"
#include "SceneProfileV1.h"
#include "SceneKeyboardV1.h"
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include "glyphs.inc"

#define MAX_HITS (RISC_COMPONENTS_MAX_NODES*4u+4u)
enum { HIT_BACK=1,HIT_HOME,HIT_PREVIOUS,HIT_NEXT,HIT_ACTION,HIT_VALUE,HIT_LINK,HIT_SECONDARY,HIT_TOAST,HIT_POINTER };
typedef struct { int x,y,w,h; uint32_t kind,node,target; int32_t value; } hit;
typedef struct { hit items[MAX_HITS]; unsigned count; uint32_t revision,route,epoch; bool keyboard; } hit_map;
static const risc_display_output_api_v1 *display;
static const risc_touch_api_v1 *touch;
static const risc_input_navigation_api_v1 *navigation;
static const risc_platform_clock_api_v1 *clock_api;
static const risc_scene_profile_v1 *profile;
static risc_display_info_v1 info;
static unsigned session_display_rotation,session_touch_rotation;
static unsigned full_width,full_height;
static portable_safe_viewport content_view;
static risc_display_surface_v1 surface;
static risc_display_present_token_v1 present_token;
/* Logical state is owned by input/application work. Rasterization owns an
 * immutable copy; display completion never publishes or rolls back logic. */
typedef struct {
    risc_components_document_v1 doc;
    risc_scene_navigation_v1 navigation_path;
    unsigned page_index,focus_index;
    bool finger,dragged;
    int x0,y0;
    bool components,page_view,page_clean,reading_view,preview_view;
    uint32_t preview_node;
    risc_scene_reading_document_v1 reading_document;
    risc_scene_reading_links_v1 reading_links;
    risc_scene_telemetry_v1 telemetry;
    risc_scene_page_document_v1 page_document;
    int scroll,scroll_limit,drag_scroll;
    int wheel_node,wheel_part,wheel_value,wheel_offset;
    uint64_t toast_until;
} scene_model;
static scene_model logical_model,frame_model;
static uint8_t *page_live,*page_frozen;
static size_t page_capacity;
static risc_components_document_v1 page_document_scratch;
static int32_t update_document(void *,uint64_t,const risc_components_document_v1 *);
static scene_model *model=&logical_model;
#define document (model->doc)
#define path (model->navigation_path)
#define page (model->page_index)
#define focus_part (model->focus_index)
#define contact (model->finger)
#define moved (model->dragged)
#define down_x (model->x0)
#define down_y (model->y0)
static bool rasterizing,layout_only;
static unsigned raster_row,clip_top,clip_bottom;
static risc_touch_snapshot_v1 touch_state;
static void rebuild_hits(void);
static int paper_abs(int);
static void cancel_contacts(void);
static bool component_activate(const hit *h);
static bool component_move(int x,int y,bool release);
static void component_down(int x,int y);
static void component_focus(int direction);
static void component_draw(void);
static bool component_valid(const risc_components_document_v1 *d);
#define RAW_QUEUE_SIZE 64u
static risc_touch_event_v1 raw_queue[RAW_QUEUE_SIZE];
static unsigned raw_head,raw_count;
static uint64_t capture_sequence;
static bool captured_contacts[256];
static bool dispatched_contacts[256];
static unsigned dispatched_count;
static hit_map visible,upload;
static risc_scene_event_v1 queued;
#define KEY_QUEUE_SIZE 32u
static risc_scene_event_v1 key_queue[KEY_QUEUE_SIZE];
static unsigned key_head,key_count;
static bool key_barrier;
static uint64_t session,serial,event_serial,subscription,last_sequence;
static uint32_t epoch;
static unsigned width,height;
static bool started,active,dirty,pending,closing,retained,nav_claimed,have_event;
static canvas_provider shared_canvas;
static const risc_runtime_api_v1 *shared_owner;
static bool canvas_call,scene_opening;
static bool paused,pausing;
static bool neutral,keyboard_waiting;
static bool lifecycle_enabled,activity_pending,input_unsynchronized,top_pending,handoff_waiting;
static uint32_t lifecycle_features,navigation_buttons;
static uint8_t contact_id;
static uint32_t down_revision,down_epoch;
static uint64_t down_at;
#include "keyboard.inc"

static bool terminated(const char *s,size_t n){return memchr(s,0,n)!=NULL;}
static int route_index(const risc_components_document_v1 *d,uint32_t id){
    for(unsigned i=0;i<d->route_count;i++)if(d->routes[i].id==id)return (int)i;
    return -1;
}
static bool pointer_enabled,pointer_pending,pointer_active;
typedef struct { uint32_t revision,route,epoch,node; int x,y,w,h; } pointer_identity;
static pointer_identity pointer_frame_identity,pointer_presented_identity;
typedef struct {uint32_t revision,route,epoch;} scene_identity;
static scene_identity confirm_frame_identity,confirm_presented_identity;
static bool pointer_boundary(void);
static void pointer_reset(bool);
static void pointer_sync(void);
static bool hold_enabled,hold_active,hold_pending,hold_nav,hold_confirm,hold_fault,hold_fault_delivered,hold_dispatch,hold_busy,hold_enter;
static uint64_t hold_generation,hold_started,hold_now,hold_last;
static uint32_t hold_nav_buttons;
static risc_scene_event_v1 hold_identity;
static risc_scene_hold_event_v1 hold_event;
static int node_index(const risc_components_document_v1 *d,uint32_t id){
    for(unsigned i=0;i<d->node_count;i++)if(d->nodes[i].id==id)return (int)i;
    return -1;
}
static bool valid_document(const risc_components_document_v1 *d,bool components){
    if(!d||d->api_version!=1||d->struct_size!=sizeof(*d)||!d->revision||!d->root||
       !d->route_count||d->route_count>RISC_SCENE_MAX_ROUTES||d->node_count>RISC_COMPONENTS_MAX_NODES||
       d->reserved[0]||d->reserved[1])return false;
    for(unsigned i=0;i<d->route_count;i++){
        const risc_scene_route_v1 *r=&d->routes[i];
        if(!r->id||!terminated(r->title,sizeof(r->title)))return false;
        for(unsigned j=0;j<i;j++)if(d->routes[j].id==r->id)return false;
    }
    if(route_index(d,d->root)<0)return false;
    for(unsigned i=0;i<d->node_count;i++){
        const risc_scene_node_v1 *n=&d->nodes[i];
        if(!n->id||route_index(d,n->route)<0||n->kind<RISC_SCENE_TEXT_NODE||n->kind>(components?(pointer_enabled?RISC_COMPONENT_POINTER:hold_enabled?RISC_COMPONENT_HOLD_KEY:RISC_COMPONENT_KEY):RISC_SCENE_KEYBOARD_NODE)||
           n->flags&~(15u|(n->kind==RISC_SCENE_KEYBOARD_NODE?RISC_SCENE_KEYBOARD_EXTENDED:0u))||!terminated(n->label,sizeof(n->label))||!terminated(n->text,sizeof(n->text)))return false;
        for(unsigned j=0;j<i;j++)if(d->nodes[j].id==n->id)return false;
        if(n->kind==RISC_SCENE_KEYBOARD_NODE){
            if(n->flags&RISC_SCENE_KEYBOARD_EXTENDED){
                unsigned limit=n->target&65535u,length=n->target>>16;
                if(limit>RISC_SCENE_KEYBOARD_LONG_LIMIT||limit<RISC_SCENE_TEXT||length>limit||strlen(n->text)!=(length<RISC_SCENE_TEXT?length:RISC_SCENE_TEXT-1u))return false;
            }else if(n->target>=RISC_SCENE_TEXT)return false;
            if(!n->action||n->minimum!=0||n->maximum!=3||n->step!=1||n->value<0||n->value>3)return false;
            for(const unsigned char *p=(const unsigned char*)n->text;*p;p++)if(*p<32||*p>126)return false;
            for(unsigned j=0;j<i;j++)if(d->nodes[j].route==n->route&&d->nodes[j].kind==RISC_SCENE_KEYBOARD_NODE)return false;
        }else if(n->kind>=RISC_SCENE_TIME_OF_DAY&&n->kind<=RISC_SCENE_BOOLEAN){
            if(!n->action||n->target||n->minimum>n->maximum||n->value<n->minimum||
               n->value>n->maximum||n->step<=0)return false;
            if(n->kind==RISC_SCENE_TIME_OF_DAY&&(n->minimum!=0||n->maximum!=1439||n->step!=1))return false;
            if(n->kind==RISC_SCENE_BOOLEAN&&(n->minimum!=0||n->maximum!=1||n->step!=1))return false;
        }else if(n->kind==RISC_SCENE_ACTION){if(!n->action||n->target)return false;}
        else if(n->kind==RISC_SCENE_LINK){if(n->action||route_index(d,n->target)<0)return false;}
        else if(n->kind==RISC_SCENE_TEXT_NODE&&(n->action||n->target))return false;
    }
    return !components||component_valid(d);
}
static bool valid_path(const risc_components_document_v1 *d,const risc_scene_navigation_v1 *p){
    if(!p||p->api_version!=1||p->struct_size!=sizeof(*p)||p->reserved||!p->depth||
       p->depth>RISC_SCENE_MAX_DEPTH||p->routes[0]!=d->root)return false;
    for(unsigned i=0;i<RISC_SCENE_MAX_DEPTH;i++){
        if(i>=p->depth){if(p->routes[i]||p->focus[i])return false;continue;}
        if(route_index(d,p->routes[i])<0)return false;
        if(p->focus[i]){int k=node_index(d,p->focus[i]);if(k<0||d->nodes[k].route!=p->routes[i])return false;}
    }
    return true;
}
static int32_t fail_retained(void){retained=true;shared_canvas.frames.retained=true;have_event=false;key_count=0;return RISC_SCENE_RETAINED;}
/* A dependency can revoke the native invocation while reporting success.
 * Recheck at every external callback boundary before any further provider I/O. */
static bool alive(void){
    if(retained||shared_canvas.frames.retained||hold_fault_delivered){(void)fail_retained();return false;}
    const risc_runtime_api_v1 *current=risc_runtime_get_api(1);
    if(!current||(shared_owner&&current!=shared_owner)){(void)fail_retained();return false;}
    if(!shared_owner&&(active||scene_opening||canvas_call||shared_canvas.frames.session))shared_owner=current;
    return true;
}
static int32_t check(uint64_t s){
    if(hold_busy&&!hold_enter)return fail_retained();
    hold_enter=false;
    if(!alive())return RISC_SCENE_RETAINED;
    if(hold_fault_delivered)return fail_retained();
    if(hold_fault&&!hold_dispatch)return RISC_SCENE_BUSY;
    return started&&active&&s&&s==session?RISC_SCENE_OK:RISC_SCENE_STALE;
}
static uint32_t current_route(void){return path.routes[path.depth-1];}
static bool view_current(void){return visible.route==current_route()&&visible.epoch==epoch&&
    (visible.revision==document.revision||visible.keyboard);}
#include "hold.inc"
/* Word wrapping belongs to presentation, never to application labels. */
static unsigned line_length(const char *s,unsigned columns){
    unsigned n=0,space=0;if(!columns)return 0;
    while(n<columns&&s[n]){if(s[n]==' ')space=n;++n;}
    return s[n]&&space?space:n;
}
static unsigned wrapped_lines(const char *s,unsigned columns){
    unsigned lines=0;if(!columns)return 1;
    while(*s){unsigned n=line_length(s,columns);if(!n)break;++lines;s+=n;while(*s==' ')++s;}
    return lines?lines:1;
}
static unsigned top_height(void);
static unsigned bottom_height(void);
static unsigned row_height(const risc_scene_node_v1 *n){
    if(n->kind==RISC_SCENE_KEYBOARD_NODE)return height-top_height()-bottom_height();
    unsigned scale=profile->font_scale,w=width-2u*profile->padding,needed=0;
    unsigned columns=(w>12?w-12:1)/(6u*scale),line=8u*scale;
    if(n->kind==RISC_SCENE_ACTION||n->kind==RISC_SCENE_LINK)
        needed=wrapped_lines(n->label,columns)*line+12u;
    else if(n->kind==RISC_SCENE_TEXT_NODE)
        needed=(wrapped_lines(n->label,w/(6u*scale))+wrapped_lines(n->text,w/(6u*scale)))*line+8u;
    else if(n->kind==RISC_SCENE_TIME_OF_DAY||n->kind==RISC_SCENE_INTEGER)
        needed=2u*profile->row_height;
    return needed>profile->row_height?needed:profile->row_height;
}
static unsigned top_height(void){return profile->font_scale*7u+profile->padding*2u+8u;}
static unsigned bottom_height(void){return profile->font_scale*7u+profile->padding*2u+8u;}
static unsigned build_pages(unsigned *list,unsigned *starts,unsigned *count){
    *count=0;for(unsigned i=0;i<document.node_count;i++)if(document.nodes[i].route==current_route()&&!(document.nodes[i].flags&RISC_SCENE_HIDDEN))list[(*count)++]=i;
    unsigned pages=1,used=0,available=height-top_height()-bottom_height();starts[0]=0;
    for(unsigned i=0;i<*count;i++){
        unsigned h=row_height(&document.nodes[list[i]]);
        if(used&&used+h>available){starts[pages++]=i;used=0;}
        used+=h;
    }
    starts[pages]=*count;return pages;
}
static const risc_scene_node_v1 *current_keyboard(void){
    if(model->components){
        for(unsigned i=0;i<document.node_count;i++)if(document.nodes[i].route==current_route()&&document.nodes[i].kind==RISC_SCENE_KEYBOARD_NODE)return &document.nodes[i];
        return NULL;
    }
    unsigned list[RISC_COMPONENTS_MAX_NODES],starts[RISC_COMPONENTS_MAX_NODES+1],count;
    unsigned pages=build_pages(list,starts,&count);
    if(page>=pages)return NULL;
    for(unsigned i=starts[page];i<starts[page+1];i++)
        if(document.nodes[list[i]].kind==RISC_SCENE_KEYBOARD_NODE)return &document.nodes[list[i]];
    return NULL;
}
/* Keyboard readiness is a logical-owner acknowledgement, never a visual one. */
static bool keyboard_ready(void){return !key_barrier&&view_current();}
static void restore_page(void){
    if(model->components){page=0;return;}
    unsigned list[RISC_COMPONENTS_MAX_NODES],starts[RISC_COMPONENTS_MAX_NODES+1],count;
    unsigned pages=build_pages(list,starts,&count);page=0;
    for(unsigned p=0;p<pages;p++)for(unsigned i=starts[p];i<starts[p+1];i++)
        if(document.nodes[list[i]].id==path.focus[path.depth-1])page=p;
}
static void invalidate_view(void){
    confirm_presented_identity=(scene_identity){0};
    if(pointer_enabled){pointer_reset(true);pointer_presented_identity=(pointer_identity){0};}
    if(epoch==UINT32_MAX){(void)hold_local_fault();return;}
    hold_cancel(RISC_HOLD_REASON_TOPOLOGY);
    dirty=true;if(contact)neutral=false;cancel_contacts();contact=false;have_event=false;top_pending=false;handoff_waiting=false;key_head=key_count=0;key_barrier=false;
    ++epoch;
}
static int32_t navigate_impl(uint32_t op,uint32_t route){
    if(op==RISC_SCENE_PUSH){
        if(!route||route_index(&document,route)<0)return RISC_SCENE_INVALID;
        if(path.depth==RISC_SCENE_MAX_DEPTH)return RISC_SCENE_BUSY;
        path.routes[path.depth]=route;path.focus[path.depth]=0;++path.depth;
    }else if(op==RISC_SCENE_POP){
        if(route||path.depth==1)return RISC_SCENE_INVALID;
        --path.depth;path.routes[path.depth]=path.focus[path.depth]=0;
    }else if(op==RISC_SCENE_ROOT){
        if(route&&route!=document.root)return RISC_SCENE_INVALID;
        for(unsigned i=1;i<RISC_SCENE_MAX_DEPTH;i++)path.routes[i]=path.focus[i]=0;
        path.depth=1;
    }else return RISC_SCENE_INVALID;
    focus_part=0;keyboard_waiting=false;invalidate_view();restore_page();rebuild_hits();return retained?RISC_SCENE_RETAINED:RISC_SCENE_OK;
}
static void emit(uint32_t kind,uint32_t node,uint32_t action,int32_t value){
    if(have_event||closing||retained)return;
    if(event_serial==UINT64_MAX){(void)hold_local_fault();return;}
    queued=(risc_scene_event_v1){sizeof(queued),kind,document.revision,node,action,value,++event_serial};have_event=true;
    if(kind==RISC_SCENE_SUSPEND_EVENT){key_count=0;keyboard_waiting=false;key_barrier=true;}
    if(lifecycle_enabled&&(kind==RISC_SCENE_SUSPEND_EVENT||kind==RISC_SCENE_CONTROLS_EVENT)){
        contact=false;top_pending=false;neutral=false;handoff_waiting=true;
    }
}
static void keyboard_emit(const risc_scene_node_v1 *n,unsigned key){
    if(!keyboard_ready()||closing||retained)return;
    if(key_count==KEY_QUEUE_SIZE||event_serial==UINT64_MAX){(void)fail_retained();return;}
    path.focus[path.depth-1]=n->id;
    for(unsigned i=0;;i++){keyboard_key bounds;if(!keyboard_focus_bounds(n,i,&bounds))break;if(bounds.key==key){focus_part=i;break;}}
    key_queue[(key_head+key_count++)%KEY_QUEUE_SIZE]=(risc_scene_event_v1){
        sizeof(queued),RISC_SCENE_VALUE_EVENT,document.revision,n->id,n->action,(int32_t)key,++event_serial};
    /* Later contacts cannot cross a layer, visibility or completion boundary. The owner
     * must acknowledge this event before a fresh contact can be accepted. */
    if(keyboard_boundary(key))key_barrier=true;
    contact=false;
}
static void back(void){
    if(model->components&&(document.flags&3u)){emit(RISC_SCENE_ACTION_EVENT,0,document.cancel_action,0);return;}
    const risc_scene_node_v1 *keyboard=current_keyboard();
    if(keyboard){keyboard_emit(keyboard,RISC_SCENE_KEY_CANCEL);return;}
    int r=route_index(&document,current_route());
    if(r>=0&&document.routes[r].back_action)emit(RISC_SCENE_ACTION_EVENT,0,document.routes[r].back_action,0);
    else if(path.depth>1)(void)navigate_impl(RISC_SCENE_POP,0);
    else emit(RISC_SCENE_SUSPEND_EVENT,0,0,0);
}
static int32_t changed_value(const risc_scene_node_v1 *n,int direction,int step){
    if(n->kind==RISC_SCENE_TIME_OF_DAY||n->kind==RISC_COMPONENT_TIME_PICKER){
        // TIME_OF_DAY is validated to 0..1439; its only input steps are 1/60.
        int32_t v=n->value+direction*step;v%=1440;if(v<0)v+=1440;return v;
    }
    int64_t v=(int64_t)n->value+(int64_t)direction*step;
    if(v<n->minimum)v=n->minimum;
    if(v>n->maximum)v=n->maximum;
    return (int32_t)v;
}
static void turn_page(int direction){
    if(model->page_view){emit(RISC_SCENE_ACTION_EVENT,direction<0?1:3,direction<0?model->page_document.previous_action:model->page_document.next_action,0);return;}
    if(model->components){model->scroll+=direction*(int)height/2;dirty=true;rebuild_hits();return;}
    unsigned list[RISC_COMPONENTS_MAX_NODES],starts[RISC_COMPONENTS_MAX_NODES+1],count;
    unsigned pages=build_pages(list,starts,&count);
    if((direction<0&&!page)||(direction>0&&page+1>=pages))return;
    page=(unsigned)((int)page+direction);
    if(starts[page]<count)path.focus[path.depth-1]=document.nodes[list[starts[page]]].id;
    invalidate_view();rebuild_hits();
}
static void activate(const hit *h){
    if(hold_node(h->node))return;
    if(!view_current()||have_event||(current_keyboard()&&!keyboard_ready()))return;
    if(h->kind==HIT_BACK){back();return;}
    if(h->kind==HIT_HOME){emit(RISC_SCENE_SUSPEND_EVENT,0,0,0);return;}
    if(h->kind==HIT_PREVIOUS){turn_page(-1);return;}
    if(h->kind==HIT_NEXT){turn_page(1);return;}
    if(h->kind==HIT_POINTER)return; /* Never degrade a pointer to a click action. */
    unsigned prior_focus=path.focus[path.depth-1],prior_part=focus_part;
    if(model->components&&component_activate(h)){
        if(prior_focus!=path.focus[path.depth-1]||prior_part!=focus_part)dirty=true;
        return;
    }
    int i=node_index(&document,h->node);if(i<0)return;
    const risc_scene_node_v1 *n=&document.nodes[i];
    if(n->route!=current_route()||(n->flags&RISC_SCENE_HIDDEN))return;
    if((n->flags&RISC_SCENE_DISABLED)&&!(n->kind==RISC_SCENE_KEYBOARD_NODE&&
       (n->flags&RISC_SCENE_KEYBOARD_PASSWORD)&&h->value==RISC_SCENE_KEY_VISIBILITY))return;
    path.focus[path.depth-1]=n->id;
    if(prior_focus!=path.focus[path.depth-1]||prior_part!=focus_part)dirty=true;
    if(n->kind==RISC_SCENE_KEYBOARD_NODE){keyboard_emit(n,(unsigned)h->value);return;}
    if(h->kind==HIT_LINK)(void)navigate_impl(RISC_SCENE_PUSH,n->target);
    else if(h->kind==HIT_VALUE)emit(RISC_SCENE_VALUE_EVENT,n->id,n->action,h->value);
    else emit(RISC_SCENE_ACTION_EVENT,n->id,n->action,0);
}
static void tap(int x,int y){
    if(!view_current())return;
    for(unsigned i=0;i<visible.count;i++){
        const hit *h=&visible.items[model->components?visible.count-1-i:i];
        if(x>=h->x&&y>=h->y&&x<h->x+h->w&&y<h->y+h->h){activate(h);return;}
    }
}
static bool valid_snapshot(const risc_touch_snapshot_v1 *s){
    if(!s->width||!s->height||s->width>8192||s->height>8192||s->contact_count>RISC_TOUCH_MAX_CONTACTS)return false;
    for(unsigned i=0;i<s->contact_count;i++){
        if(s->contacts[i].x>=s->width||s->contacts[i].y>=s->height)return false;
        for(unsigned j=0;j<i;j++)if(s->contacts[i].id==s->contacts[j].id)return false;
    }
    return true;
}
static bool synchronize_touch(void){
    risc_touch_snapshot_v1 s={0};bool ok=touch->snapshot(touch->context,&s);
    if(!alive()||!ok||!valid_snapshot(&s))return false;
    touch_state=s;last_sequence=capture_sequence=s.sequence;raw_head=raw_count=0;
    memset(captured_contacts,0,sizeof(captured_contacts));
    for(unsigned i=0;i<s.contact_count;i++)captured_contacts[s.contacts[i].id]=true;
    memcpy(dispatched_contacts,captured_contacts,sizeof(dispatched_contacts));dispatched_count=s.contact_count;
    cancel_contacts();contact=false;top_pending=false;
    neutral=!s.contact_count&&!s.buttons;if(pointer_enabled)pointer_sync();return true;
}
static bool touch_point(uint16_t raw_x,uint16_t raw_y,int *x,int *y){
    uint32_t w=touch_state.width,h=touch_state.height,rx=raw_x,ry=raw_y;
    if(rx>=w||ry>=h)return false;
    uint32_t tx=rx,ty=ry,tw=w,th=h;
    switch(session_touch_rotation){
    case 90:tx=h-1-ry;ty=rx;tw=h;th=w;break;
    case 180:tx=w-1-rx;ty=h-1-ry;break;
    case 270:tx=ry;ty=w-1-rx;tw=h;th=w;break;
    default:break;
    }
    // Snapshot dimensions <=8192 and display dimensions <=2048: products fit
    // 24 bits. Avoid expensive 64-bit compiler division helpers in this path.
    uint16_t cx=(uint16_t)(tx*full_width/tw),cy=(uint16_t)(ty*full_height/th);
    if(!portable_safe_viewport_touch(&content_view,&cx,&cy))return false;
    *x=cx;*y=cy;return true;
}
static bool keyboard_contact_key(void){
    const risc_scene_node_v1 *n=current_keyboard();if(!contact||!n)return false;
    for(unsigned i=0;i<visible.count;i++){
        const hit *h=&visible.items[i];
        if(h->kind==HIT_VALUE&&h->node==n->id&&down_x>=h->x&&down_y>=h->y&&down_x<h->x+h->w&&down_y<h->y+h->h)return true;
    }
    return false;
}
/* Keyboard contacts retain their DOWN order. Multiple fingers may overlap,
 * but a later release cannot overtake an earlier press. Other scene gestures
 * keep their single-contact cancellation policy. No visual epoch participates. */
typedef struct { uint8_t id; bool ready,accepted; uint64_t at; uint32_t epoch; hit bounds; int x,y; } key_contact;
/* Released presses may await an earlier finger. Their hardware IDs can be
 * reused immediately, and their count is not the active-contact limit. */
static key_contact contacts[KEY_QUEUE_SIZE];
static unsigned contacts_count;
static void cancel_contacts(void){contacts_count=0;}
static void finish_contacts(void){
    /* An empty keyboard queue does not own an ordinary header/scene contact. */
    if(!contacts_count)return;
    while(contacts_count&&contacts[0].ready&&!key_count&&!keyboard_waiting&&!have_event){
        key_contact first=contacts[0];
        for(unsigned i=1;i<contacts_count;i++)contacts[i-1]=contacts[i];
        --contacts_count;
        int n=node_index(&document,first.bounds.node);
        if(first.accepted&&first.epoch==epoch&&n>=0&&
           document.nodes[n].kind==RISC_SCENE_KEYBOARD_NODE)
            keyboard_emit(&document.nodes[n],(unsigned)first.bounds.value);
    }
    if(!contacts_count)contact=false;
}
static bool key_contact_event(const risc_touch_event_v1 *e,int x,int y){
    const risc_scene_node_v1 *keyboard=current_keyboard();
    if(!keyboard)return false;
    unsigned at=contacts_count;
    for(unsigned i=0;i<contacts_count;i++)if(!contacts[i].ready&&contacts[i].id==e->id){at=i;break;}
    if(e->kind==RISC_TOUCH_EVENT_DOWN){
        if(at<contacts_count){cancel_contacts();contact=false;neutral=false;return true;}
        if(!keyboard_ready()||(!neutral&&!contacts_count)||have_event||handoff_waiting)return true;
        const hit *h=NULL;
        for(unsigned i=0;i<visible.count;i++){
            const hit *candidate=&visible.items[i];
            if(x>=candidate->x&&y>=candidate->y&&x<candidate->x+candidate->w&&y<candidate->y+candidate->h){h=candidate;break;}
        }
        if(!h||h->kind!=HIT_VALUE||h->node!=keyboard->id)return false;
        if(contacts_count==KEY_QUEUE_SIZE){(void)fail_retained();return true;}
        contacts[contacts_count++]=(key_contact){e->id,false,true,e->timestamp_ms,epoch,*h,x,y};
        contact=true;moved=false;down_x=x;down_y=y;dirty=true;return true;
    }
    if(at==contacts_count)return false;
    key_contact *k=&contacts[at];
    if(x<k->bounds.x||y<k->bounds.y||x>=k->bounds.x+k->bounds.w||y>=k->bounds.y+k->bounds.h)k->accepted=false;
    if(e->kind==RISC_TOUCH_EVENT_MOVE){
        int slop=(int)(width/24u);if(slop<8)slop=8;
        if(x-k->x>slop||k->x-x>slop||y-k->y>slop||k->y-y>slop)k->accepted=false;
    }
    if(e->kind==RISC_TOUCH_EVENT_UP){
        k->ready=true;k->accepted=k->accepted&&e->timestamp_ms>=k->at&&e->timestamp_ms-k->at<=1500;
        dirty=true;neutral=true;finish_contacts();
    }
    return true;
}
static void track_contact(bool *ids,unsigned *count,const risc_touch_event_v1 *e){
    if(e->kind==RISC_TOUCH_EVENT_DOWN&&!ids[e->id]){ids[e->id]=true;++*count;}
    else if(e->kind==RISC_TOUCH_EVENT_UP&&ids[e->id]){ids[e->id]=false;--*count;}
}
static bool ambiguous_report(const risc_touch_event_v1 *first){
    /* GT911 emits existing-contact MOVE before a new finger's DOWN. Inspect
     * that report before exposing an action, without erasing completed older
     * reports or consuming another edge. Millisecond ties are conservative. */
    bool ids[256];memcpy(ids,dispatched_contacts,sizeof(ids));unsigned count=dispatched_count;
    bool ambiguous=count>1;track_contact(ids,&count,first);ambiguous|=count>1;
    for(unsigned i=0;i<raw_count;i++){
        const risc_touch_event_v1 *e=&raw_queue[(raw_head+i)%RAW_QUEUE_SIZE];
        if(e->timestamp_ms!=first->timestamp_ms)break;
        track_contact(ids,&count,e);ambiguous|=count>1;
    }
    return ambiguous;
}
static void process_touch_event(const risc_touch_event_v1 *e){
    if(e->sequence<=last_sequence)return;
    last_sequence=e->sequence;
    if(lifecycle_enabled)activity_pending=true;
    bool ambiguous=!current_keyboard()&&ambiguous_report(e);
    track_contact(dispatched_contacts,&dispatched_count,e);
    if(ambiguous){hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);contact=false;top_pending=false;neutral=false;return;}
    int x=0,y=0;
    if(e->kind>=RISC_TOUCH_EVENT_DOWN&&e->kind<=RISC_TOUCH_EVENT_UP&&!touch_point(e->x,e->y,&x,&y)){
        if(keyboard_contact_key())dirty=true;
        hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);contact=false;neutral=false;return;
    }
    if(key_contact_event(e,x,y))return;
    if(hold_active&&hold_nav&&e->kind==RISC_TOUCH_EVENT_DOWN){hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);return;}
    if(hold_active&&!hold_nav&&e->id==contact_id&&(e->kind==RISC_TOUCH_EVENT_MOVE||e->kind==RISC_TOUCH_EVENT_UP)){
        (void)hold_touch_end(x,y,e->timestamp_ms,e->kind==RISC_TOUCH_EVENT_UP);return;
    }
    if(e->kind==RISC_TOUCH_EVENT_DOWN){
        if(contact){hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);if(keyboard_contact_key())dirty=true;contact=false;neutral=false;return;}
        if(!neutral||!view_current()||(lifecycle_enabled&&(have_event||handoff_waiting))||(current_keyboard()&&!keyboard_ready()))return;
        contact=true;contact_id=e->id;down_x=x;down_y=y;down_at=e->timestamp_ms;
        moved=false;down_revision=document.revision;down_epoch=epoch;
        if(keyboard_contact_key())dirty=true;
        if(hold_touch_down(x,y,e->timestamp_ms))return;
        if(model->components)component_down(x,y);
        top_pending=lifecycle_enabled&&(lifecycle_features&RISC_SCENE_FEATURE_SHARED_CONTROLS)&&
            !current_keyboard()&&y<(int)(height*72u/800u);
    }else if(e->kind==RISC_TOUCH_EVENT_MOVE&&contact&&e->id==contact_id){
        if(top_pending){
            int dx=x-down_x,dy=y-down_y;if(dx<0)dx=-dx;
            if(dx>(int)(width/12u)||dy<0||down_revision!=document.revision||
               down_epoch!=epoch||!view_current()||current_keyboard())top_pending=false;
            else if(dy>=(int)(height*24u/800u)&&dy>dx*2){
                emit(RISC_SCENE_CONTROLS_EVENT,0,0,0);return;
            }
        }
        int slop=(int)(width/24u);if(slop<8)slop=8;
        if(x-down_x>slop||down_x-x>slop||y-down_y>slop||down_y-y>slop)moved=true;
        if(current_keyboard())for(unsigned i=0;i<visible.count;i++){
            const hit *h=&visible.items[i];
            if(down_x>=h->x&&down_y>=h->y&&down_x<h->x+h->w&&down_y<h->y+h->h&&
               !(x>=h->x&&y>=h->y&&x<h->x+h->w&&y<h->y+h->h))moved=true;
        }
        if(model->components&&!model->page_view&&!current_keyboard())(void)component_move(x,y,false);
        if(moved&&keyboard_contact_key())dirty=true;
    }else if(e->kind==RISC_TOUCH_EVENT_UP&&contact&&e->id==contact_id){
        if(model->components&&!current_keyboard()){
            int slop=(int)(width/24u);if(slop<8)slop=8;
            if(x-down_x>slop||down_x-x>slop||y-down_y>slop||down_y-y>slop)moved=true;
        }
        if(keyboard_contact_key())dirty=true;
        bool accepted=!moved&&(down_revision==document.revision||current_keyboard())&&down_epoch==epoch&&
            e->timestamp_ms>=down_at&&e->timestamp_ms-down_at<=1500;
        contact=false;top_pending=false;neutral=true;
        if(accepted&&current_keyboard()){
            const hit *first=NULL,*last=NULL;
            for(unsigned i=0;i<visible.count;i++){
                const hit *h=&visible.items[i];
                if(down_x>=h->x&&down_y>=h->y&&down_x<h->x+h->w&&down_y<h->y+h->h)first=h;
                if(x>=h->x&&y>=h->y&&x<h->x+h->w&&y<h->y+h->h)last=h;
            }
            accepted=first&&first==last;
        }
        if(model->page_view&&moved){
            int dx=x-down_x,dy=y-down_y;
            if(model->reading_view&&(model->reading_document.flags&RISC_SCENE_READING_SCROLL)&&
               !(model->reading_document.flags&RISC_SCENE_READING_CHROME)&&down_revision==document.revision&&down_epoch==epoch&&paper_abs(dy)>2*paper_abs(dx)){
                int distance=-dy;if(distance>1024)distance=1024;if(distance< -1024)distance=-1024;
                emit(RISC_SCENE_VALUE_EVENT,8,model->reading_document.scroll_action,1024+distance);return;
            }
            if(down_revision==document.revision&&down_epoch==epoch&&paper_abs(dx)>(int)width/5&&paper_abs(dx)>2*paper_abs(dy))turn_page(dx<0?1:-1);
        }else if(model->components&&moved&&!current_keyboard()){
            if(x-down_x>(int)width/4 && x-down_x>2*(y>down_y?y-down_y:down_y-y))back();
            else (void)component_move(x,y,true);
        }else if(accepted)tap(x,y);
    }else if(e->kind==RISC_TOUCH_EVENT_BUTTON_DOWN){hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);if(keyboard_contact_key())dirty=true;contact=false;neutral=false;}
}
/* Capture complete physical edges independently of logical acknowledgements
 * and raster work. The bounded transport FIFO fails explicitly on overflow;
 * queue size is not used as a substitute for a serviced capture cadence. */
static int32_t capture_touch(void){
    bool resync=!touch->poll(touch->context,2);unsigned drained=0;
    if(!alive())return RISC_SCENE_RETAINED;
    for(;drained<RAW_QUEUE_SIZE;drained++){
        risc_touch_event_v1 e={0};int32_t r=touch->next(touch->context,subscription,&e);
        if(!alive())return RISC_SCENE_RETAINED;
        if(r==0)break;
        if(r==-2)return fail_retained();
        if(r!=1){resync=true;continue;}
        if(e.sequence<=capture_sequence)continue;
        if(capture_sequence==UINT64_MAX||e.sequence!=capture_sequence+1)resync=true;
        capture_sequence=e.sequence;
        if(e.kind==RISC_TOUCH_EVENT_DOWN)captured_contacts[e.id]=true;
        else if(e.kind==RISC_TOUCH_EVENT_UP)captured_contacts[e.id]=false;
        if(!resync){
            if(raw_count==RAW_QUEUE_SIZE)return hold_local_fault();
            raw_queue[(raw_head+raw_count++)%RAW_QUEUE_SIZE]=e;
        }
    }
    risc_touch_snapshot_v1 snapshot={0};
    bool ok=touch->snapshot(touch->context,&snapshot);
    if(!alive()||!ok||!valid_snapshot(&snapshot))return fail_retained();
    if(snapshot.width!=touch_state.width||snapshot.height!=touch_state.height||snapshot.buttons)resync=true;
    for(unsigned i=0;i<snapshot.contact_count;i++)if(!captured_contacts[snapshot.contacts[i].id])resync=true;
    if(hold_enabled){
        bool seen[256]={0};
        for(unsigned i=0;i<snapshot.contact_count;i++)seen[snapshot.contacts[i].id]=true;
        for(unsigned i=0;i<256;i++)if(seen[i]!=captured_contacts[i])resync=true;
        if(snapshot.sequence!=capture_sequence)resync=true;
    }
    if(drained==RAW_QUEUE_SIZE&&snapshot.sequence>capture_sequence)return hold_local_fault();
    if(lifecycle_enabled){
        if(snapshot.sequence>last_sequence||snapshot.contact_count!=touch_state.contact_count||snapshot.buttons!=touch_state.buttons)activity_pending=true;
        input_unsynchronized=input_unsynchronized||resync;
    }
    touch_state=snapshot;
    if(resync){
        if(pointer_enabled)pointer_reset(true);
        hold_cancel(RISC_HOLD_REASON_AMBIGUOUS);
        dirty=true;cancel_contacts();contact=false;top_pending=false;neutral=false;
        raw_head=raw_count=key_count=0;if(have_event)handoff_waiting=false;have_event=false;
        last_sequence=capture_sequence=snapshot.sequence;
        memset(captured_contacts,0,sizeof(captured_contacts));
        for(unsigned i=0;i<snapshot.contact_count;i++)captured_contacts[snapshot.contacts[i].id]=true;
        memcpy(dispatched_contacts,captured_contacts,sizeof(dispatched_contacts));dispatched_count=snapshot.contact_count;
        if(pointer_enabled)pointer_sync();
    }else if(!raw_count&&!contacts_count&&!contact&&!snapshot.contact_count&&!snapshot.buttons)neutral=true;
    return RISC_SCENE_OK;
}
#include "pointer.inc"
static int32_t poll_touch(void){
    int32_t r=capture_touch();if(r<0||hold_pending||hold_fault||pointer_pending)return r;
    if(pointer_enabled&&!pointer_prepare())return RISC_SCENE_RETAINED;
    if(pointer_pending||hold_pending)return RISC_SCENE_OK;
    finish_contacts();
    while(raw_count&&!have_event&&!key_count&&!keyboard_waiting&&!hold_pending&&(!pointer_pending||pointer_can_coalesce())){
        risc_touch_event_v1 event=raw_queue[raw_head];
        raw_head=(raw_head+1)%RAW_QUEUE_SIZE;--raw_count;
        if(!pointer_enabled||!pointer_event(&event))process_touch_event(&event);
        if(retained)return RISC_SCENE_RETAINED;
        if(event.kind==RISC_TOUCH_EVENT_UP&&!dispatched_count&&!contact&&!handoff_waiting)neutral=true;
    }
    if(!raw_count&&!contacts_count&&!contact&&!touch_state.contact_count&&!touch_state.buttons)neutral=true;
    return RISC_SCENE_OK;
}
static void move_focus(int direction){
    if(model->components){component_focus(direction);return;}
    unsigned list[RISC_COMPONENTS_MAX_NODES],count=0;int pos=-1;
    for(unsigned i=0;i<document.node_count;i++){
        const risc_scene_node_v1 *n=&document.nodes[i];
        if(n->route!=current_route()||n->kind==RISC_SCENE_TEXT_NODE||n->flags&(RISC_SCENE_DISABLED|RISC_SCENE_HIDDEN))continue;
        if(n->id==path.focus[path.depth-1])pos=(int)count;
        list[count++]=i;
    }
    if(!count)return;
    if(pos<0)pos=direction>0?0:(int)count-1;
    else {pos+=direction;if(pos<0)pos=(int)count-1;if(pos>=(int)count)pos=0;}
    path.focus[path.depth-1]=document.nodes[list[pos]].id;focus_part=0;invalidate_view();restore_page();rebuild_hits();
}
static void keyboard_move(const risc_scene_node_v1 *n,uint32_t pressed){
    keyboard_key from,key;unsigned count=0;
    while(keyboard_focus_bounds(n,count,&key))++count;
    if(!count)return;
    if(focus_part>=count)focus_part=0;
    unsigned next=focus_part;
    if(pressed&RISC_NAV_LEFT)next=(focus_part+count-1)%count;
    else if(pressed&RISC_NAV_RIGHT)next=(focus_part+1)%count;
    else {
        (void)keyboard_focus_bounds(n,focus_part,&from);
        unsigned rows=n->flags&RISC_SCENE_KEYBOARD_PASSWORD?5u:4u;
        unsigned row=(from.row+(pressed&RISC_NAV_UP?rows-1:1u))%rows;int distance=INT_MAX;
        for(unsigned i=0;keyboard_focus_bounds(n,i,&key);i++)if(key.row==row){
            int delta=key.center-from.center;if(delta<0)delta=-delta;
            if(delta<distance){distance=delta;next=i;}
        }
    }
    path.focus[path.depth-1]=n->id;focus_part=next;invalidate_view();rebuild_hits();
}
static int32_t poll_navigation(void){
    if(!navigation||have_event||key_count||keyboard_waiting||(hold_pending&&hold_event.phase!=RISC_HOLD_PRESS))return RISC_SCENE_OK;
    risc_input_navigation_frame_v1 f={0};bool ok=navigation->poll(navigation->context,&f);
    if(!alive()||!ok)return fail_retained();
    hold_nav_buttons=f.buttons;
    if(pointer_enabled&&(pointer_active||pointer_pending)&&(f.pressed||f.released||f.buttons))pointer_reset(true);
    if(lifecycle_enabled){
        if(f.pressed||f.released||f.buttons!=navigation_buttons)activity_pending=true;
        navigation_buttons=f.buttons;
        if(handoff_waiting)return RISC_SCENE_OK;
    }
    if(hold_navigation(&f)){if(f.pressed&RISC_NAV_HOME)emit(RISC_SCENE_SUSPEND_EVENT,0,0,0);return RISC_SCENE_OK;}
    if(f.pressed&RISC_NAV_HOME){emit(RISC_SCENE_SUSPEND_EVENT,0,0,0);return RISC_SCENE_OK;}
    if(!view_current()||have_event)return RISC_SCENE_OK;
    const risc_scene_node_v1 *keyboard=current_keyboard();
    if(keyboard){
        if(!keyboard_ready())return RISC_SCENE_OK;
        if(f.pressed&RISC_NAV_BACK)keyboard_emit(keyboard,RISC_SCENE_KEY_CANCEL);
        else if(keyboard->flags&RISC_SCENE_DISABLED){
            if((keyboard->flags&RISC_SCENE_KEYBOARD_PASSWORD)&&
               (f.pressed&(RISC_NAV_PAGE_BACK|RISC_NAV_PAGE_FORWARD)))keyboard_emit(keyboard,RISC_SCENE_KEY_VISIBILITY);
            else if(f.pressed&RISC_NAV_CONFIRM)keyboard_emit(keyboard,RISC_SCENE_KEY_DONE);
        }else if(f.pressed&(RISC_NAV_LEFT|RISC_NAV_RIGHT|RISC_NAV_UP|RISC_NAV_DOWN))keyboard_move(keyboard,f.pressed);
        else if(f.pressed&(RISC_NAV_PAGE_BACK|RISC_NAV_PAGE_FORWARD))keyboard_emit(keyboard,RISC_SCENE_KEY_LAYER);
        else if(f.pressed&RISC_NAV_CONFIRM){
            keyboard_key key;if(keyboard_focus_bounds(keyboard,focus_part,&key))keyboard_emit(keyboard,key.key);
        }
        return RISC_SCENE_OK;
    }
    if(model->page_view&&(f.pressed&(RISC_NAV_LEFT|RISC_NAV_RIGHT))){turn_page(f.pressed&RISC_NAV_LEFT?-1:1);return RISC_SCENE_OK;}
    if(f.pressed&RISC_NAV_BACK)back();
    else if(f.pressed&RISC_NAV_UP)move_focus(-1);
    else if(f.pressed&RISC_NAV_DOWN)move_focus(1);
    else if(f.pressed&RISC_NAV_PAGE_BACK)turn_page(-1);
    else if(f.pressed&RISC_NAV_PAGE_FORWARD)turn_page(1);
    else {
        if(model->components){
            const hit *first=NULL,*chosen=NULL;
            for(unsigned j=0;j<visible.count;j++)if(visible.items[j].node==path.focus[path.depth-1]){if(!first)first=&visible.items[j];if(visible.items[j].kind==HIT_SECONDARY)chosen=&visible.items[j];}
            if(f.pressed&(RISC_NAV_LEFT|RISC_NAV_RIGHT)){
                if(first){unsigned start=(unsigned)(first-visible.items),count=0;while(start+count<visible.count&&visible.items[start+count].node==first->node)++count;
                    if(count){focus_part=(focus_part+count+(f.pressed&RISC_NAV_LEFT?-1:1))%count;dirty=true;}}
            }else if(f.pressed&RISC_NAV_CONFIRM){
                if(first){unsigned start=(unsigned)(first-visible.items);if(start+focus_part<visible.count&&visible.items[start+focus_part].node==first->node)chosen=&visible.items[start+focus_part];activate(chosen?chosen:first);}else move_focus(1);
            }
            return RISC_SCENE_OK;
        }
        int k=node_index(&document,path.focus[path.depth-1]);
        if(k<0){if(f.pressed)move_focus(1);return RISC_SCENE_OK;}
        const risc_scene_node_v1 *n=&document.nodes[k];
        if(n->flags&(RISC_SCENE_DISABLED|RISC_SCENE_HIDDEN))return RISC_SCENE_OK;
        if(n->kind>=RISC_SCENE_TIME_OF_DAY&&n->kind<=RISC_SCENE_BOOLEAN){
            if(f.pressed&(RISC_NAV_LEFT|RISC_NAV_RIGHT)){
                int direction=f.pressed&RISC_NAV_LEFT?-1:1;
                int step=n->kind==RISC_SCENE_TIME_OF_DAY?(focus_part?1:60):n->step;
                emit(RISC_SCENE_VALUE_EVENT,n->id,n->action,changed_value(n,direction,step));
            }else if(f.pressed&RISC_NAV_CONFIRM){
                if(n->kind==RISC_SCENE_TIME_OF_DAY){focus_part^=1;dirty=true;}
                else emit(RISC_SCENE_VALUE_EVENT,n->id,n->action,n->kind==RISC_SCENE_BOOLEAN?!n->value:changed_value(n,1,n->step));
            }
        }else if(f.pressed&RISC_NAV_CONFIRM){hit h={0};h.node=n->id;h.kind=n->kind==RISC_SCENE_LINK?HIT_LINK:HIT_ACTION;activate(&h);}
    }
    return RISC_SCENE_OK;
}

/* Bounded rasterization directly into a provider-owned surface. */
static uint8_t luminance(uint16_t c){return (uint8_t)((((c>>11)&31)*299u*255u/31u+((c>>5)&63)*587u*255u/63u+(c&31)*114u*255u/31u)/1000u);}
static void physical_pixel(unsigned x,unsigned y,uint16_t color){
    unsigned px=(unsigned)x,py=(unsigned)y;
    switch(session_display_rotation){
    case 90:px=surface.width-1-(unsigned)y;py=(unsigned)x;break;
    case 180:px=surface.width-1-(unsigned)x;py=surface.height-1-(unsigned)y;break;
    case 270:px=(unsigned)y;py=surface.height-1-(unsigned)x;break;
    default:break;
    }
    uint8_t *row=(uint8_t*)surface.pixels+(size_t)py*surface.stride_bytes;
    if(surface.pixel_format==RISC_DISPLAY_FORMAT_RGB565){row[px*2]=(uint8_t)color;row[px*2+1]=(uint8_t)(color>>8);return;}
    unsigned bits=surface.pixel_format==RISC_DISPLAY_FORMAT_MONO1?1u:surface.pixel_format==RISC_DISPLAY_FORMAT_GRAY2?2u:surface.pixel_format==RISC_DISPLAY_FORMAT_GRAY4?4u:8u;
    unsigned maximum=(1u<<bits)-1u,level=(255u-luminance(color))*maximum/255u;
    unsigned offset=px*bits,shift=8u-bits-(offset&7u),mask=maximum<<shift;
    row[offset>>3]=(uint8_t)((row[offset>>3]&~mask)|(level<<shift));
}
static void pixel(int x,int y,uint16_t color){
    if(layout_only||x<0||y<0||(unsigned)x>=width||(unsigned)y>=height||
       (unsigned)y<clip_top||(unsigned)y>=clip_bottom)return;
    physical_pixel((unsigned)x+content_view.x,(unsigned)y+content_view.y,color);
}
static void fill(int x,int y,int w,int h,uint16_t c){
    if(layout_only)return;
    int x1=x<0?0:x,y1=y<0?0:y,x2=x+w,y2=y+h;
    if(y1<(int)clip_top)y1=(int)clip_top;
    if(y2>(int)clip_bottom)y2=(int)clip_bottom;
    if(x2>(int)width)x2=(int)width;
    if(y2>(int)height)y2=(int)height;
    for(int yy=y1;yy<y2;yy++)for(int xx=x1;xx<x2;xx++)pixel(xx,yy,c);
}
static void text(int x,int y,int w,const char *s,unsigned scale,uint16_t color){
    if(layout_only||!scale||y>=(int)clip_bottom||y+(int)(7u*scale)<=(int)clip_top)return;
    int maximum=w/(int)(6u*scale);if(maximum>72)maximum=72;
    for(int k=0;k<maximum&&s[k];k++){
        unsigned char c=(unsigned char)s[k];
        for(unsigned col=0;col<5;col++){
            unsigned bits=c>=32&&c<=126?glyphs[c-32][col]:glyphs['?'-32][col];
            for(unsigned row=0;row<7;row++)if(bits&(1u<<row))fill(x+k*(int)(6*scale)+(int)(col*scale),y+(int)(row*scale),(int)scale,(int)scale,color);
        }
    }
}
static void wrapped_text(int x,int y,int w,const char *s,unsigned scale,uint16_t color){
    if(layout_only)return;
    unsigned columns=w>0?(unsigned)w/(6u*scale):0;if(!columns)return;
    while(*s){
        unsigned n=line_length(s,columns);if(!n)break;
        char line[RISC_SCENE_TEXT+1];if(n>=sizeof(line))n=sizeof(line)-1;
        memcpy(line,s,n);line[n]=0;text(x,y,w,line,scale,color);
        y+=(int)(8u*scale);s+=n;while(*s==' ')++s;
    }
}
static void add_hit(int x,int y,int w,int h,uint32_t kind,uint32_t node,uint32_t target,int32_t value){
    if(upload.count<MAX_HITS)upload.items[upload.count++]=(hit){x,y,w,h,kind,node,target,value};
}
static void button(int x,int y,int w,int h,const char *label,uint32_t kind,const risc_scene_node_v1 *n,int32_t value){
    uint16_t fg=(uint16_t)profile->foreground_rgb565,bg=(uint16_t)profile->background_rgb565,accent=(uint16_t)profile->accent_rgb565;
    bool disabled=n&&(n->flags&(RISC_SCENE_DISABLED|RISC_SCENE_HIDDEN));unsigned scale=profile->font_scale;
    fill(x,y,w,h,accent);fill(x+1,y+1,w-2,h-2,bg);
    if(n&&n->id==path.focus[path.depth-1])fill(x+2,y+2,3,h-4,accent);
    unsigned lines=wrapped_lines(label,w>12?(unsigned)(w-12)/(6u*scale):0);
    int text_height=(int)((lines-1)*8u*scale+7u*scale);
    wrapped_text(x+6,y+(h-text_height)/2,w-12,label,scale,disabled?0x7bef:fg);
    if(!disabled)add_hit(x,y,w,h,kind,n?n->id:0,n?n->target:0,value);
}
#include "keyboard_paper.inc"
static void draw_keyboard(const risc_scene_node_v1 *n,int y,int h);
static void draw_node(const risc_scene_node_v1 *n,int y,int h){
    if(n->kind==RISC_SCENE_KEYBOARD_NODE){draw_keyboard(n,y,h);return;}
    int pad=(int)profile->padding,x=pad,w=(int)width-2*pad;
    unsigned scale=profile->font_scale;uint16_t fg=(uint16_t)profile->foreground_rgb565;
    if(n->kind==RISC_SCENE_ACTION||n->kind==RISC_SCENE_LINK){button(x,y+2,w,h-4,n->label,n->kind==RISC_SCENE_LINK?HIT_LINK:HIT_ACTION,n,0);return;}
    if(n->kind==RISC_SCENE_TEXT_NODE){
        unsigned lines=wrapped_lines(n->label,(unsigned)w/(6u*scale));
        wrapped_text(x,y+4,w,n->label,scale,fg);
        wrapped_text(x,y+(int)(lines*8u*scale)+7,w,n->text,scale,fg);return;
    }
    text(x,y+4,n->kind==RISC_SCENE_BOOLEAN?w/2-6:w,n->label,scale,fg);
    if(n->kind==RISC_SCENE_BOOLEAN){button(x+w/2,y+2,w/2,h-4,n->value?"ON":"OFF",HIT_VALUE,n,!n->value);return;}
    char value[24];
    if(n->kind==RISC_SCENE_TIME_OF_DAY)snprintf(value,sizeof(value),"%02u:%02u",(unsigned)n->value/60u,(unsigned)n->value%60u);
    else snprintf(value,sizeof(value),"%ld",(long)n->value);
    unsigned vs=scale+1;int vy=y+(int)(8*scale)+7;
    text(x,vy,w,value,vs,fg);
    int by=y+h-(int)(7*scale)-12,bh=(int)(7*scale)+10;
    if(n->kind==RISC_SCENE_TIME_OF_DAY){
        const char *labels[]={"-H","+H","-M","+M"};
        for(unsigned i=0;i<4;i++)button(x+(int)i*w/4,by,w/4-3,bh,labels[i],HIT_VALUE,n,changed_value(n,(i&1)?1:-1,i<2?60:1));
        if(n->id==path.focus[path.depth-1])fill(x+(focus_part?3:0)*(int)(6*vs),vy+(int)(7*vs)+1,(int)(11*vs),2,(uint16_t)profile->accent_rgb565);
    }else {
        button(x,by,w/2-3,bh,"-",HIT_VALUE,n,changed_value(n,-1,n->step));
        button(x+w/2,by,w/2-3,bh,"+",HIT_VALUE,n,changed_value(n,1,n->step));
    }
}
static bool valid_surface(void){
    if(!surface.frame||!surface.pixels||surface.width!=info.width||surface.height!=info.height)return false;
    uint32_t bits=surface.pixel_format==1?1:surface.pixel_format==2?2:surface.pixel_format==3?4:surface.pixel_format==4?8:surface.pixel_format==5?16:0;
    if(!bits)return false;
    uint64_t row=((uint64_t)surface.width*bits+7)/8;
    return surface.stride_bytes>=row&&(uint64_t)surface.stride_bytes*surface.height<=surface.size_bytes;
}

#if SCENE_HOST_TELEMETRY
#include "telemetry.inc"
#else
#include "telemetry_disabled.inc"
#endif
#include "components.inc"
#include "keyboard_compact.inc"
#include "page.inc"
#include "reading.inc"
#if SCENE_HOST_TELEMETRY
#include "telemetry_draw.inc"
#endif

static unsigned header_button_width(void){return profile->font_scale*30u+8u;}
static void draw_scene(void){
    if(model->page_view){if(model->reading_view)reading_draw();else page_draw();return;}
    if(model->components){component_draw();return;}
    fill(0,0,(int)width,(int)height,(uint16_t)profile->background_rgb565);
    upload=(hit_map){.revision=document.revision,.route=current_route(),.epoch=epoch,.keyboard=current_keyboard()!=NULL};
    int top=(int)top_height(),bottom=(int)bottom_height(),pad=(int)profile->padding;
    int header_button=(int)header_button_width();
    const risc_scene_node_v1 *keyboard=current_keyboard();
    bool paper_keys=keyboard&&height>=width*3u/2u;
    if(keyboard&&!paper_keys)compact_keyboard_header();
    if(!keyboard){
    button(pad,3,header_button,top-6,"BACK",HIT_BACK,NULL,0);
    button((int)width-pad-header_button,3,header_button,top-6,"HOME",HIT_HOME,NULL,0);
    int r=route_index(&document,current_route());
    if(r>=0)text(pad+header_button+6,(top-(int)(7*profile->font_scale))/2,
                 (int)width-2*(pad+header_button+6),document.routes[r].title,profile->font_scale,(uint16_t)profile->foreground_rgb565);
    }
    unsigned list[RISC_COMPONENTS_MAX_NODES],starts[RISC_COMPONENTS_MAX_NODES+1],count;
    unsigned pages=build_pages(list,starts,&count);if(page>=pages)page=pages-1;
    int y=top;
    for(unsigned i=starts[page];i<starts[page+1];i++){
        const risc_scene_node_v1 *n=&document.nodes[list[i]];int h=(int)row_height(n);
        if(y+h>(int)height-bottom)h=(int)height-bottom-y;
        if(h>0){if(paper_keys&&n==keyboard)paper_keyboard(n);else draw_node(n,y,h);}
        y+=h;
    }
    if(pages>1){
        int y0=(int)height-bottom+2,w=((int)width-2*pad)/3;
        if(page)button(pad,y0,w-2,bottom-4,"PREV",HIT_PREVIOUS,NULL,0);
        char label[24];snprintf(label,sizeof(label),"%u/%u",page+1,pages);
        text(pad+w+3,y0+(bottom-(int)(7*profile->font_scale))/2,w-6,label,profile->font_scale,(uint16_t)profile->foreground_rgb565);
        if(page+1<pages)button(pad+2*w,y0,w-2,bottom-4,"NEXT",HIT_NEXT,NULL,0);
    }
}
static void rebuild_hits(void){
    layout_only=true;draw_scene();visible=upload;layout_only=false;
}
/* Clear only the reserved border in the same bounded bands as content.
 * Zero-inset profiles retain their original pixel path and batch count. */
static void paint_band(unsigned first,unsigned last){
    if(last>full_height)last=full_height;
    if(content_view.x||content_view.y||width!=full_width||height!=full_height){
        for(unsigned y=first;y<last;y++){
            bool outside=y<content_view.y||y>=content_view.y+height;
            for(unsigned x=0;x<full_width;x++)
                if(outside||x<content_view.x||x>=content_view.x+width)
                    physical_pixel(x,y,(uint16_t)profile->background_rgb565);
        }
    }
    clip_top=first>content_view.y?first-content_view.y:0;
    clip_bottom=last>content_view.y?last-content_view.y:0;
    if(clip_top>height)clip_top=height;
    if(clip_bottom>height)clip_bottom=height;
    if(clip_top<clip_bottom)draw_scene();
}
static int32_t paint(void){
    bool ok;
    if(!rasterizing){
        uint32_t format=profile->preferred_format;
        if(!(info.supported_formats&RISC_DISPLAY_FORMAT_BIT(format)))format=info.preferred_format;
        surface=(risc_display_surface_v1){0};
        ok=display->acquire(display->context,format,&surface);
        if(!alive())return RISC_SCENE_RETAINED;
        if(!ok)return RISC_SCENE_AGAIN;
        if(!valid_surface()||surface.pixel_format!=format)return fail_retained();
        frame_model=logical_model;
        confirm_frame_identity=(scene_identity){document.revision,current_route(),epoch};
        if(pointer_enabled)pointer_frame_identity=pointer_current_identity();
        if(frame_model.page_view||frame_model.preview_view)memcpy(page_frozen,page_live,page_capacity);
        logical_model.page_clean=false;raster_row=0;rasterizing=true;dirty=false;
    }
    /* Input capture has its own cadence, including while the immutable frame
     * is being drawn. Never wait for an eight/32-row raster batch to sample a
     * short release between repeated keys. Provider calls run only after the
     * logical model is restored. The caller captures immediately after this
     * bounded batch, before yielding; neither operation changes the frame. */
    const unsigned rows=surface.pixel_format==RISC_DISPLAY_FORMAT_RGB565?32u:8u;
    if(!current_keyboard()){
        model=&frame_model;unsigned end=raster_row+rows;if(end>full_height)end=full_height;
        paint_band(raster_row,end);raster_row=end;model=&logical_model;
    }else{
        uint64_t began=clock_api->monotonic_ms(clock_api->context);
        if(!alive()||began==UINT64_MAX)return fail_retained();
        for(unsigned row=0;row<rows&&raster_row<full_height;row++){
            model=&frame_model;paint_band(raster_row,raster_row+1);++raster_row;model=&logical_model;
            uint64_t now=clock_api->monotonic_ms(clock_api->context);
            if(!alive()||now==UINT64_MAX||now<began)return fail_retained();
            /* Resume this same frame after input, regardless of text revisions. */
            if(now-began>=2u)break;
        }
    }
    if(raster_row<full_height)return RISC_SCENE_AGAIN;
    risc_display_present_options_v1 options={RISC_DISPLAY_PRESENT_DEFAULT,RISC_DISPLAY_QUEUE_FIFO,0};
    if(frame_model.page_view&&frame_model.page_clean){
        options.intent=RISC_DISPLAY_PRESENT_CLEAN;
    }else if(upload.keyboard||frame_model.components){
        options.intent=RISC_DISPLAY_PRESENT_LOW_LATENCY;
        if(info.flags&RISC_DISPLAY_INFO_MAILBOX)options.queue_policy=RISC_DISPLAY_QUEUE_MAILBOX;
    }
    present_token=0;
    ok=display->submit(display->context,surface.frame,NULL,0,&options,&present_token);
    if(!alive()||!ok)return fail_retained();
    /* Successful submit transfers the frame to the display provider. The
     * present token is the only remaining custody; this frame is not released
     * by the presenter, including after completion or supersession. */
    surface=(risc_display_surface_v1){0};
    if(!present_token)return fail_retained();
    rasterizing=false;pending=true;return RISC_SCENE_OK;
}
static int32_t complete_frame(void){
    if(!pending)return RISC_SCENE_OK;
    risc_display_present_status_v1 s={0};
    bool ok=display->present_status(display->context,present_token,&s);
    if(!alive()||!ok)return fail_retained();
    if(s.state==RISC_DISPLAY_PRESENT_QUEUED||s.state==RISC_DISPLAY_PRESENT_ACTIVE)return RISC_SCENE_AGAIN;
    if(s.state!=RISC_DISPLAY_PRESENT_COMPLETE&&s.state!=RISC_DISPLAY_PRESENT_SUPERSEDED)return fail_retained();
    /* Completion retires display custody only. Logical hit maps, contacts,
     * navigation and document revisions are independent of presentation. */
    if(s.state==RISC_DISPLAY_PRESENT_SUPERSEDED)dirty=true;
    else {confirm_presented_identity=confirm_frame_identity;if(pointer_enabled)pointer_presented_identity=pointer_frame_identity;}
    pending=false;present_token=0;
    return RISC_SCENE_OK;
}
static int32_t detach_owned(bool preserve){
    bool continuity=preserve&&lifecycle_enabled&&(lifecycle_features&RISC_SCENE_FEATURE_POLICY_INPUT_CONTINUITY);
    pausing=true;
    if(!continuity){have_event=false;key_count=raw_count=0;cancel_contacts();contact=false;top_pending=false;neutral=false;handoff_waiting=true;}
    if(rasterizing){
        display->release(display->context,surface.frame);
        if(!alive())return fail_retained();
        if(preserve){dirty=true;logical_model.page_clean|=frame_model.page_clean;}
        surface=(risc_display_surface_v1){0};rasterizing=false;
    }
    int32_t r=complete_frame();if(r!=RISC_SCENE_OK)return r;
    if(subscription&&!continuity){bool ok=touch->unsubscribe(touch->context,subscription);if(!alive()||!ok)return fail_retained();subscription=0;}
    if(nav_claimed&&!continuity){
        bool ok=navigation->foreground(navigation->context,NULL,0);if(!alive()||!ok)return fail_retained();
        ok=navigation->reset(navigation->context);if(!alive()||!ok)return fail_retained();
        nav_claimed=false;
    }
    return RISC_SCENE_OK;
}
static int32_t scene_pause(void *c,uint64_t s){
    (void)c;int32_t r=check(s);if(r)return r;if(closing)return RISC_SCENE_BUSY;
    if(hold_boundary(RISC_HOLD_REASON_BOUNDARY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;
    if(paused)return RISC_SCENE_OK;
    r=detach_owned(true);if(r)return r;
    paused=true;pausing=false;return RISC_SCENE_OK;
}
static int32_t scene_resume(void *c,uint64_t s,uint32_t flags){
    (void)c;int32_t r=check(s);if(r)return r;
    if(flags&~(RISC_SCENE_RESUME_REDRAW|RISC_SCENE_RESUME_CLEAN|RISC_SCENE_RESUME_FOCUS_CHANGED) ||
       ((flags&RISC_SCENE_RESUME_CLEAN)&&(!(flags&RISC_SCENE_RESUME_REDRAW)||!model->page_view)))return RISC_SCENE_INVALID;
    if(closing||pausing||!paused)return RISC_SCENE_BUSY;
    bool continuity=lifecycle_enabled&&(lifecycle_features&RISC_SCENE_FEATURE_POLICY_INPUT_CONTINUITY);
    bool neutralize=!continuity||(flags&RISC_SCENE_RESUME_FOCUS_CHANGED);
    if(!continuity){subscription=touch->subscribe(touch->context);if(!alive()||!subscription)return fail_retained();}
    else if(!subscription)return fail_retained();
    if(neutralize&&!synchronize_touch())return fail_retained();
    if(navigation&&(neutralize||!nav_claimed)){
        const risc_input_foreground_v1 claims[]={{"input.touch.raw",1}};nav_claimed=true;
        bool ok=navigation->foreground(navigation->context,claims,1);if(!alive()||!ok)return fail_retained();
        if(neutralize){ok=navigation->reset(navigation->context);if(!alive()||!ok)return fail_retained();}
    }
    if(neutralize){
        activity_pending=false;input_unsynchronized=true;navigation_buttons=0;
        have_event=false;handoff_waiting=false;key_head=key_count=0;key_barrier=keyboard_waiting=false;
    }
    paused=false;
    /* Zero-flag checkpoint resume preserves the settled physical visual. */
    if(flags&RISC_SCENE_RESUME_REDRAW){
        confirm_presented_identity=(scene_identity){0};
        if(pointer_enabled)pointer_presented_identity=(pointer_identity){0};
        dirty=true;if(flags&RISC_SCENE_RESUME_CLEAN)model->page_clean=true;
    }
    return RISC_SCENE_OK;
}
static int32_t close_owned(void){
    closing=true;int32_t r=detach_owned(false);if(r)return r;
    free(page_live);free(page_frozen);page_live=page_frozen=NULL;page_capacity=0;model->page_view=false;model->reading_view=false;model->preview_view=false;
    active=false;closing=paused=pausing=false;session=0;dirty=false;lifecycle_enabled=false;activity_pending=false;input_unsynchronized=false;navigation_buttons=0;lifecycle_features=0;handoff_waiting=false;visible=(hit_map){0};upload=(hit_map){0};
    memset(&document,0,sizeof(document));memset(&path,0,sizeof(path));
    /* A revealed password was copied into the immutable raster model. Detach
     * has returned custody, so neither owned document may outlive the session. */
    memset(&frame_model,0,sizeof(frame_model));return RISC_SCENE_OK;
}
static int32_t open_document(void *c,const risc_components_document_v1 *d,const risc_scene_navigation_v1 *p,uint64_t *out){
    (void)c;if(!alive())return RISC_SCENE_RETAINED;
    if(!started||!out||!valid_document(d,model->components)||(p&&!valid_path(d,p)))return RISC_SCENE_INVALID;
    if(active||canvas_call||shared_canvas.frames.session)return RISC_SCENE_BUSY;
    if(serial==UINT64_MAX)return RISC_SCENE_UNAVAILABLE;
    info=(risc_display_info_v1){.api_version=1,.struct_size=sizeof(info)};
    bool ok=display->get_info(display->context,&info);
    if(!alive())return RISC_SCENE_RETAINED;
    if(!ok||info.api_version!=1||info.struct_size<sizeof(info)||
       info.width<160||info.height<160||info.width>2048||info.height>2048||
       info.preferred_format<1||info.preferred_format>5||
       !(info.supported_formats&RISC_DISPLAY_FORMAT_BIT(info.preferred_format)))return RISC_SCENE_UNAVAILABLE;
#if SCENE_HOST_WATCH_240
    if(info.width!=240||info.height!=240||info.preferred_format!=RISC_DISPLAY_FORMAT_RGB565||profile->preferred_format!=RISC_DISPLAY_FORMAT_RGB565)return RISC_SCENE_UNAVAILABLE;
#endif
    session_display_rotation=profile->display_rotation;session_touch_rotation=profile->touch_rotation;
    width=info.width;height=info.height;
    if(session_display_rotation==90||session_display_rotation==270){width=info.height;height=info.width;}
    if((d->flags&RISC_COMPONENTS_LANDSCAPE)&&height>width){
        unsigned swap=width;width=height;height=swap;
        session_display_rotation=(session_display_rotation+90)%360;
        session_touch_rotation=(session_touch_rotation+270)%360;
    }
    full_width=width;full_height=height;
    unsigned left=info.safe_insets.left,top=info.safe_insets.top,right=info.safe_insets.right,bottom=info.safe_insets.bottom;
    switch(session_display_rotation){
    case 90:{unsigned l=left;left=top;top=right;right=bottom;bottom=l;break;}
    case 180:{unsigned l=left,t=top;left=right;top=bottom;right=l;bottom=t;break;}
    case 270:{unsigned l=left,t=top,r=right;left=bottom;top=l;right=t;bottom=r;break;}
    default:break;
    }
    if(!portable_safe_viewport_open(&content_view,full_width,full_height,left,top,right,bottom))return RISC_SCENE_UNAVAILABLE;
    width=content_view.width;height=content_view.height;
    if(width<=2u*profile->padding+6u*profile->font_scale||height<=top_height()+bottom_height()+profile->row_height)return RISC_SCENE_UNAVAILABLE;
    model->scroll=0;model->wheel_node=-1;model->toast_until=0;
    confirm_frame_identity=confirm_presented_identity=(scene_identity){0};
    document=*d;path=(risc_scene_navigation_v1){.api_version=1,.struct_size=sizeof(path),.depth=1,.routes={d->root}};
    if(p)path=*p;
    key_head=key_count=0;key_barrier=false;active=true;session=++serial;epoch=1;event_serial=0;closing=paused=pausing=false;dirty=true;pending=false;have_event=false;visible=(hit_map){0};focus_part=0;keyboard_waiting=false;
    lifecycle_enabled=false;activity_pending=false;input_unsynchronized=false;top_pending=false;
    handoff_waiting=false;lifecycle_features=0;navigation_buttons=0;
    restore_page();subscription=touch->subscribe(touch->context);
    if(!alive())return RISC_SCENE_RETAINED;
    if(!subscription||!synchronize_touch()){
        if(retained)return RISC_SCENE_RETAINED;
        int32_t r=close_owned();return r==RISC_SCENE_OK?RISC_SCENE_UNAVAILABLE:r;
    }
    if(navigation){
        const risc_input_foreground_v1 claims[]={{"input.touch.raw",1}};nav_claimed=true;
        ok=navigation->foreground(navigation->context,claims,1);
        if(!alive())return RISC_SCENE_RETAINED;
        if(ok){ok=navigation->reset(navigation->context);if(!alive())return RISC_SCENE_RETAINED;}
        if(!ok){
            int32_t r=close_owned();return r==RISC_SCENE_OK?RISC_SCENE_UNAVAILABLE:r;
        }
    }
    rebuild_hits();*out=session;return RISC_SCENE_OK;
}
static int32_t update_document(void *c,uint64_t s,const risc_components_document_v1 *d){
    (void)c;int32_t r=check(s);if(r)return r;if(closing||paused||pausing)return RISC_SCENE_BUSY;
    if(hold_boundary(RISC_HOLD_REASON_TOPOLOGY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;
    if(!valid_document(d,model->components)||d->root!=document.root)return RISC_SCENE_INVALID;
    risc_scene_navigation_v1 next_path=path;
    if(model->components)for(unsigned i=0;i<next_path.depth;i++)if(node_index(d,next_path.focus[i])<0)next_path.focus[i]=0;
    if(!valid_path(d,&next_path))return RISC_SCENE_INVALID;
    if((d->flags^document.flags)&RISC_COMPONENTS_LANDSCAPE)return RISC_SCENE_INVALID;
    if(d->revision<=document.revision)return RISC_SCENE_STALE;
    path=next_path;
    const risc_scene_node_v1 *old=current_keyboard();
    bool attachment_changed=false,hide_password=false;
    if(old){
        int next=node_index(d,old->id);
        unsigned privacy=RISC_SCENE_KEYBOARD_PASSWORD|RISC_SCENE_KEYBOARD_REVEALED;
        hide_password=(old->flags&privacy)==privacy&&
            (next<0||d->nodes[next].kind!=old->kind||(d->nodes[next].flags&privacy)!=privacy);
        attachment_changed=next>=0&&((old->flags^d->nodes[next].flags)&RISC_SCENE_DISABLED);
        if(next<0||d->nodes[next].kind!=old->kind||d->nodes[next].value!=old->value||d->nodes[next].flags!=old->flags)focus_part=0;
    }
    /* The only relaxed revision fence is an otherwise byte-identical keyboard
     * document whose text changed. Arbitrary scene updates never inherit hits. */
    bool same=false;
    if(old){
        int at=node_index(&document,old->id),next=node_index(d,old->id);
        same=at==next&&document.route_count==d->route_count&&document.node_count==d->node_count&&
            !memcmp(document.routes,d->routes,sizeof(document.routes));
        for(unsigned i=0;same&&i<RISC_COMPONENTS_MAX_NODES;i++){
            risc_scene_node_v1 previous=document.nodes[i];
            if((int)i==at){
                memcpy(previous.text,d->nodes[i].text,sizeof(previous.text));
                if((previous.flags&RISC_SCENE_KEYBOARD_EXTENDED)&&
                   (previous.target&65535u)==(d->nodes[i].target&65535u))previous.target=d->nodes[i].target;
            }
            same=!memcmp(&previous,&d->nodes[i],sizeof(previous));
        }
    }
    if(model->components){
        if(document.screen_key!=d->screen_key){model->scroll=0;path.focus[path.depth-1]=0;}
        if(d->toast_token!=document.toast_token){uint64_t now=clock_api->monotonic_ms(clock_api->context);if(!alive())return RISC_SCENE_RETAINED;model->toast_until=now+4000;}
    }
    if(hide_password){
        /* Hide must not newly submit an older revealed raster. Only an owned,
         * unsubmitted frame can be cancelled; submitted display tokens retain
         * their existing completion/custody path. */
        if(rasterizing){
            display->release(display->context,surface.frame);
            if(!alive())return fail_retained();
            surface=(risc_display_surface_v1){0};rasterizing=false;
        }
        memset(&frame_model,0,sizeof(frame_model));
    }
    document=*d;keyboard_waiting=false;
    if(same){
        dirty=true;key_barrier=false;
        for(unsigned i=0;i<key_count;i++){
            int value=key_queue[(key_head+i)%KEY_QUEUE_SIZE].value;
            if(keyboard_boundary((unsigned)value))key_barrier=true;
        }
    }
    else invalidate_view();
    restore_page();rebuild_hits();
    /* Physical keyboard attachment changes input ownership. Fence inherited
     * held/queued contacts here, never when a display frame completes. */
    if(attachment_changed){
        if(!synchronize_touch())return fail_retained();
        if(navigation){bool ok=navigation->reset(navigation->context);if(!alive()||!ok)return fail_retained();}
    }
    return retained?RISC_SCENE_RETAINED:RISC_SCENE_OK;
}
static int32_t scene_next(void *c,uint64_t s,risc_scene_event_v1 *event){
    (void)c;int32_t r=check(s);if(r)return r;
    if(!event||event->struct_size!=sizeof(*event))return RISC_SCENE_INVALID;
    if(hold_enabled&&!hold_dispatch)return RISC_SCENE_INVALID;
    if(closing||paused||pausing)return RISC_SCENE_BUSY;
    if(risc_runtime_exit_requested_v1(risc_runtime_get_api(1))){
        if(hold_boundary(RISC_HOLD_REASON_BOUNDARY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;
        // Native requests cannot sit behind touch/keyboard/render queues.
        cancel_contacts();raw_count=key_count=0;have_event=false;
        *event=(risc_scene_event_v1){.struct_size=sizeof(*event),.kind=RISC_SCENE_SUSPEND_EVENT,
            .sequence=++event_serial,.document_revision=document.revision};
        return RISC_SCENE_OK;
    }
    input_unsynchronized=false;
    if(model->components&&model->toast_until){uint64_t now=clock_api->monotonic_ms(clock_api->context);if(!alive())return RISC_SCENE_RETAINED;if(now>=model->toast_until){model->toast_until=0;dirty=true;rebuild_hits();}}
    r=poll_touch();if(r<0||hold_fault)return r;
    if(pointer_pending){r=poll_navigation();if(r<0)return r;return RISC_SCENE_BUSY;}
    if(hold_pending){if(hold_event.phase==RISC_HOLD_PRESS){r=poll_navigation();if(r<0)return r;}return RISC_SCENE_OK;}
    r=poll_navigation();if(r<0||hold_pending||hold_fault)return r;
    if(retained)return RISC_SCENE_RETAINED;
    if(key_count&&!keyboard_waiting){
        *event=key_queue[key_head];key_head=(key_head+1)%KEY_QUEUE_SIZE;--key_count;
        /* Queued keys retain their captured topology, but acknowledge the
         * latest text-only revision so the owner can apply them in order. */
        event->document_revision=document.revision;keyboard_waiting=true;return RISC_SCENE_OK;
    }
    if(have_event){
        int i=node_index(&document,queued.node);
        if(i>=0&&document.nodes[i].kind==RISC_SCENE_KEYBOARD_NODE)keyboard_waiting=true;
        *event=queued;have_event=false;return RISC_SCENE_OK;
    }
    r=complete_frame();if(r<0)return r;
    if((dirty||rasterizing)&&!pending){r=paint();if(r<0)return r;
        r=capture_touch();if(r<0)return r;}
    return RISC_SCENE_IDLE;
}
static int32_t scene_navigate(void *c,uint64_t s,uint32_t op,uint32_t route){
    (void)c;int32_t r=check(s);if(r)return r;if(closing||paused||pausing)return RISC_SCENE_BUSY;if(hold_boundary(RISC_HOLD_REASON_TOPOLOGY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;return navigate_impl(op,route);
}
static int32_t scene_snapshot(void *c,uint64_t s,risc_scene_navigation_v1 *p,uint32_t *flags){
    (void)c;int32_t r=check(s);if(r)return r;
    if(!p||p->struct_size!=sizeof(*p)||!flags)return RISC_SCENE_INVALID;
    *p=path;*flags=(pending||dirty||rasterizing?RISC_SCENE_PRESENTING:0u)|(closing||paused||pausing?RISC_SCENE_CLOSING:0u);
    if(lifecycle_enabled){
        if(activity_pending)*flags|=RISC_SCENE_ACTIVITY;
        if(contact||!neutral||input_unsynchronized||touch_state.contact_count||touch_state.buttons||
           navigation_buttons||have_event||key_count||raw_count||contacts_count||keyboard_waiting||handoff_waiting)*flags|=RISC_SCENE_INPUT_BUSY;
        activity_pending=false;
    }
    return RISC_SCENE_OK;
}
static int32_t scene_close(void *c,uint64_t s){(void)c;int32_t r=check(s);if(r)return r;if(hold_boundary(RISC_HOLD_REASON_BOUNDARY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;r=close_owned();if(!r){shared_owner=NULL;hold_enabled=false;pointer_enabled=false;pointer_pending=false;pointer_reset(false);}return r;}
static int32_t scene_configure(void *c,uint64_t s,uint32_t features){
    (void)c;int32_t r=check(s);if(r)return r;if(closing||paused||pausing)return RISC_SCENE_BUSY;
    if(features&~(RISC_SCENE_FEATURE_SHARED_CONTROLS|RISC_SCENE_FEATURE_POLICY_INPUT_CONTINUITY))return RISC_SCENE_INVALID;
    if(lifecycle_enabled&&
       (((features^lifecycle_features)==RISC_SCENE_FEATURE_POLICY_INPUT_CONTINUITY)||
        (features==lifecycle_features&&(features&RISC_SCENE_FEATURE_POLICY_INPUT_CONTINUITY)))){
        lifecycle_features=features;return RISC_SCENE_OK;
    }
    if(hold_boundary(RISC_HOLD_REASON_BOUNDARY))return retained?RISC_SCENE_RETAINED:RISC_SCENE_BUSY;
    if(!synchronize_touch())return fail_retained();
    if(navigation){bool ok=navigation->reset(navigation->context);if(!alive()||!ok)return fail_retained();}
    if(!lifecycle_enabled)activity_pending=false;
    lifecycle_enabled=true;lifecycle_features=features;
    input_unsynchronized=true;navigation_buttons=0;have_event=false;handoff_waiting=false;
    key_head=key_count=0;key_barrier=keyboard_waiting=false;
    return RISC_SCENE_OK;
}
/* Legacy callers are copied into the larger internal document. No old ABI
 * struct is reinterpreted or read beyond its declared size. */
static risc_components_document_v1 legacy_copy;
static bool copy_legacy(const risc_scene_document_v1 *d){
    if(!d||d->struct_size!=sizeof(*d)||d->node_count>RISC_SCENE_MAX_NODES)return false;
    memset(&legacy_copy,0,sizeof(legacy_copy));
    memcpy(&legacy_copy,d,offsetof(risc_scene_document_v1,nodes));
    memcpy(legacy_copy.nodes,d->nodes,sizeof(d->nodes));legacy_copy.struct_size=sizeof(legacy_copy);return true;
}
static int32_t scene_open(void *c,const risc_scene_document_v1 *d,const risc_scene_navigation_v1 *p,uint64_t *out){
    if(!alive())return RISC_SCENE_RETAINED;
    if(!copy_legacy(d)||!valid_document(&legacy_copy,false)||(p&&!valid_path(&legacy_copy,p)))return RISC_SCENE_INVALID;
    if(active||scene_opening||canvas_call||shared_canvas.frames.session)return RISC_SCENE_BUSY;
    model->components=false;scene_opening=true;int32_t rc=open_document(c,&legacy_copy,p,out);scene_opening=false;if(!active&&!subscription&&!nav_claimed&&!retained)shared_owner=NULL;return rc;
}
static int32_t scene_update(void *c,uint64_t s,const risc_scene_document_v1 *d){
    if(model->components||!copy_legacy(d))return RISC_SCENE_INVALID;
    return update_document(c,s,&legacy_copy);
}
static int32_t components_open(void *c,const risc_components_document_v1 *d,const risc_scene_navigation_v1 *p,uint64_t *out){
    if(!alive())return RISC_SCENE_RETAINED;
    if(!valid_document(d,true)||(p&&!valid_path(d,p)))return RISC_SCENE_INVALID;
    if(active||scene_opening||canvas_call||shared_canvas.frames.session)return RISC_SCENE_BUSY;
    model->telemetry.count=0;model->components=true;model->page_view=false;model->reading_view=false;model->preview_view=false;model->page_clean=false;scene_opening=true;int32_t rc=open_document(c,d,p,out);scene_opening=false;if(!active&&!subscription&&!nav_claimed&&!retained)shared_owner=NULL;return rc;
}
static int32_t components_update(void *c,uint64_t s,const risc_components_document_v1 *d){
    if(!model->components)return RISC_SCENE_INVALID;
    int32_t rc=update_document(c,s,d);if(!rc){model->telemetry.count=0;model->page_view=false;model->reading_view=false;model->preview_view=false;model->page_clean=false;dirty=true;rebuild_hits();}return rc;
}
#include "scene_canvas.inc"
#include "hold_api.inc"
#include "pointer_api.inc"
static const risc_scene_pointer_api_v1 api={.base={
.base={.scene={{{{ { { {
    {{1,sizeof(api),NULL,scene_open,scene_update,scene_next,scene_navigate,scene_snapshot,scene_close},scene_configure},
    RISC_COMPONENTS_TAG,1,components_open,components_update},RISC_SCENE_PAGE_TAG,1,page_geometry,page_present},
    RISC_SCENE_PAGE_REFRESH_TAG,1,page_present_with_refresh},RISC_SCENE_CHECKPOINT_TAG,1,scene_pause,scene_resume},RISC_SCENE_READING_TAG,1,reading_geometry,reading_present,preview_geometry,preview_present},RISC_SCENE_READING_LINKS_TAG,1,reading_present_linked}
#if SCENE_HOST_TELEMETRY
,RISC_SCENE_TELEMETRY_TAG,2,telemetry_present
#else
,0,0,NULL
#endif
},.canvas_tag=RISC_SCENE_CANVAS_TAG,.canvas_version=1,.canvas=&shared_canvas_api},.hold_tag=RISC_SCENE_HOLD_TAG,.hold_version=1,.open=hold_open,.update=hold_update,.next=hold_next},.pointer_tag=RISC_SCENE_POINTER_TAG,.pointer_version=1,.open=pointer_open,.update=pointer_update,.next=pointer_next};
static bool start(const risc_provider_dependency_v1 *deps,size_t count){
    if(started||active||retained||count<4||count>5||!deps)return false;
    display=NULL;touch=NULL;navigation=NULL;profile=NULL;clock_api=NULL;
    for(size_t i=0;i<count;i++){
        if(!deps[i].capability_id||deps[i].api_version!=1||!deps[i].api)return false;
        for(size_t j=0;j<i;j++)if(!strcmp(deps[j].capability_id,deps[i].capability_id))return false;
        if(!strcmp(deps[i].capability_id,RISC_DISPLAY_OUTPUT_CAPABILITY))display=deps[i].api;
        else if(!strcmp(deps[i].capability_id,"input.touch.raw"))touch=deps[i].api;
        else if(!strcmp(deps[i].capability_id,"input.navigation"))navigation=deps[i].api;
        else if(!strcmp(deps[i].capability_id,"platform.clock"))clock_api=deps[i].api;
        else if(!strcmp(deps[i].capability_id,RISC_SCENE_PROFILE_CAPABILITY))profile=deps[i].api;
        else return false;
    }
    if(!display||display->api_version!=1||display->struct_size<sizeof(*display)||!display->get_info||!display->acquire||!display->release||!display->submit||!display->present_status||
       !touch||touch->api_version!=1||touch->struct_size<sizeof(*touch)||!touch->subscribe||!touch->unsubscribe||!touch->poll||!touch->next||!touch->snapshot||
       !clock_api||clock_api->api_version!=1||clock_api->struct_size<sizeof(*clock_api)||!clock_api->monotonic_ms||
       !profile||profile->api_version!=1||profile->struct_size!=sizeof(*profile)||profile->preferred_format<1||profile->preferred_format>5||
       profile->font_scale<1||profile->font_scale>4||profile->row_height<36||profile->row_height<profile->font_scale*12u+18u||profile->row_height>160||profile->padding>32||profile->reserved||
       profile->foreground_rgb565>65535||profile->background_rgb565>65535||profile->accent_rgb565>65535||
       (profile->display_rotation!=0&&profile->display_rotation!=90&&profile->display_rotation!=180&&profile->display_rotation!=270)||
       (profile->touch_rotation!=0&&profile->touch_rotation!=90&&profile->touch_rotation!=180&&profile->touch_rotation!=270))return false;
    if(navigation&&(navigation->api_version!=1||navigation->struct_size<sizeof(*navigation)||!navigation->poll||!navigation->foreground||!navigation->reset))return false;
    canvas_provider_init(&shared_canvas,display,touch,profile->display_rotation/90);
    shared_canvas.preferred_format=profile->preferred_format;shared_canvas.navigation=navigation;shared_canvas.touch_rotation=profile->touch_rotation/90;
    shared_canvas.frames.alive=shared_canvas_alive;shared_canvas.frames.cooperate=shared_canvas_cooperate;
    shared_owner=NULL;canvas_call=scene_opening=false;started=true;return true;
}
static bool quiesce(void){return !retained&&!active&&!pending&&!rasterizing&&!subscription&&!nav_claimed&&!scene_opening&&!canvas_call&&shared_canvas_clean();}
static void stop(void){if(!quiesce())return;started=false;shared_owner=NULL;shared_canvas.frames.display=NULL;shared_canvas.touch=NULL;shared_canvas.navigation=NULL;display=NULL;touch=NULL;navigation=NULL;clock_api=NULL;profile=NULL;}
static const risc_driver_v2 driver={2,sizeof(driver),"scene-host",RISC_SCENE_CAPABILITY,1,&api,start,stop,quiesce};
__attribute__((visibility("default"))) const risc_driver_v2 *t5_driver_get(uint32_t abi){return abi==2?&driver:NULL;}

