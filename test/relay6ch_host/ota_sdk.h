#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <functional>
#include <map>
#include <string>
#include <vector>

using esp_err_t = int;
using httpd_handle_t = void*;
using esp_timer_handle_t = void*;
using esp_ota_handle_t = unsigned;
constexpr int ESP_OK=0, ESP_FAIL=-1, HTTP_GET=1, HTTP_POST=2, HTTPD_RESP_USE_STRLEN=-1;
constexpr int ESP_PARTITION_TYPE_DATA=1, ESP_PARTITION_SUBTYPE_APP_FACTORY=0;
constexpr unsigned OTA_WITH_SEQUENTIAL_WRITES=0xfffffffe;
enum esp_partition_subtype_t { KeySubtype=0x40 };
enum esp_ota_img_states_t { ESP_OTA_IMG_PENDING_VERIFY, ESP_OTA_IMG_VALID };
struct esp_partition_t { const char* label; unsigned subtype, size; };
struct esp_app_desc_t { char project_name[32],version[32]; };
struct ifreq { char ifr_name[16]; };
struct esp_timer_create_args_t { void (*callback)(void*); const char* name; };
struct httpd_req_t {
    size_t content_len{},position{};
    std::vector<uint8_t> body;
    std::map<std::string,std::string> headers;
    std::string status,response;
};
struct httpd_config_t {
    int server_port{},stack_size{},task_priority{},max_open_sockets{},max_uri_handlers{},
        max_req_hdr_len{},max_uri_len{},recv_wait_timeout{},send_wait_timeout{};
    ifreq* if_name{}; bool lru_purge_enable{};
};
struct httpd_uri_t { const char* uri; int method; esp_err_t (*handler)(httpd_req_t*); };
#define HTTPD_DEFAULT_CONFIG() httpd_config_t{}
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
#define pdMS_TO_TICKS(n) (n)
namespace fake {
inline esp_partition_t factory{"factory",0,0x300000}, a{"ota_0",16,0x200000}, b{"ota_1",17,0x200000}, key{"ota_key",64,4096};
inline const esp_partition_t *running=&factory,*boot=&factory,*writing=nullptr;
inline esp_ota_img_states_t state=ESP_OTA_IMG_VALID;
inline esp_app_desc_t descriptor{"riscrte_relay6ch","2.2.0"};
inline int64_t now=1;
inline unsigned accepted=0,aborts=0,writes=0,restarts=0;
inline bool badImage=false,wrongProduct=false;
inline std::array<uint8_t,32> secret{};
inline std::vector<uint8_t> flashed;
inline std::function<void()> delayed;
inline std::array<esp_err_t (*)(httpd_req_t*),3> handlers{};
inline void (*deadline)(void*)=nullptr;
}
inline void vTaskDelay(unsigned ticks){fake::now+=ticks*1000;if(fake::delayed)fake::delayed();}
inline int64_t esp_timer_get_time(){return fake::now;}
inline esp_err_t esp_timer_create(const esp_timer_create_args_t* args,void** h){fake::deadline=args->callback;*h=&fake::now;return ESP_OK;}
inline esp_err_t esp_timer_start_once(void*,int64_t){return ESP_OK;}
inline void esp_timer_stop(void*){}
inline void esp_timer_delete(void*){fake::deadline=nullptr;}
inline void esp_restart(){++fake::restarts;}
inline void esp_fill_random(void* p,size_t size){static uint8_t next=0;while(size--)static_cast<uint8_t*>(p)[size]=++next;}
inline const esp_partition_t* esp_ota_get_running_partition(){return fake::running;}
inline const esp_partition_t* esp_ota_get_next_update_partition(const esp_partition_t* p){return p==&fake::a?&fake::b:&fake::a;}
inline esp_err_t esp_ota_get_state_partition(const esp_partition_t*,esp_ota_img_states_t* state){*state=fake::state;return ESP_OK;}
inline const esp_app_desc_t* esp_app_get_description(){return &fake::descriptor;}
inline esp_err_t esp_ota_get_partition_description(const esp_partition_t*,esp_app_desc_t* d){
    *d=fake::descriptor;if(fake::wrongProduct)strcpy(d->project_name,"different_product");return ESP_OK;
}
inline esp_err_t esp_ota_mark_app_valid_cancel_rollback(){++fake::accepted;fake::state=ESP_OTA_IMG_VALID;return ESP_OK;}
inline esp_err_t esp_ota_mark_app_invalid_rollback_and_reboot(){fake::boot=&fake::factory;return ESP_OK;}
inline const esp_partition_t* esp_partition_find_first(int,esp_partition_subtype_t,const char*){return &fake::key;}
inline esp_err_t esp_partition_read(const esp_partition_t*,unsigned,void* out,size_t){
    memcpy(out,"R6OTA001",8);memcpy(static_cast<char*>(out)+8,fake::secret.data(),32);return ESP_OK;
}
inline esp_err_t esp_partition_get_sha256(const esp_partition_t*,uint8_t* digest){memset(digest,42,32);return ESP_OK;}
inline esp_err_t esp_ota_begin(const esp_partition_t* p,unsigned,esp_ota_handle_t* h){
    fake::writing=p;fake::flashed.clear();*h=1;++fake::writes;return ESP_OK;
}
inline esp_err_t esp_ota_write(unsigned,const uint8_t* p,size_t n){fake::flashed.insert(fake::flashed.end(),p,p+n);return ESP_OK;}
inline esp_err_t esp_ota_abort(unsigned){++fake::aborts;return ESP_OK;}
inline esp_err_t esp_ota_end(unsigned){return fake::badImage?ESP_FAIL:ESP_OK;}
inline esp_err_t esp_ota_set_boot_partition(const esp_partition_t* p){fake::boot=p;return ESP_OK;}
inline void* esp_netif_get_handle_from_ifkey(const char*){return &fake::a;}
inline esp_err_t esp_netif_get_netif_impl_name(void*,char* out){strcpy(out,"st1");return ESP_OK;}
inline esp_err_t httpd_start(void** p,const httpd_config_t* cfg){
    if(!cfg->if_name||strcmp(cfg->if_name->ifr_name,"st1")||cfg->server_port!=3233)return ESP_FAIL;
    *p=&fake::now;return ESP_OK;
}
inline esp_err_t httpd_register_uri_handler(void*,const httpd_uri_t* u){
    if(strcmp(u->uri,"/api/ota"))return ESP_FAIL;fake::handlers.at(u->method)=u->handler;return ESP_OK;
}
inline void httpd_stop(void*){}
inline void httpd_resp_set_status(httpd_req_t* req,const char* status){req->status=status;}
inline void httpd_resp_set_type(httpd_req_t*,const char*){}
inline void httpd_resp_set_hdr(httpd_req_t*,const char*,const char*){}
inline void httpd_resp_send(httpd_req_t* req,const char* body,int){req->response=body;}
inline size_t httpd_req_get_hdr_value_len(httpd_req_t* req,const char* name){return req->headers[name].size();}
inline esp_err_t httpd_req_get_hdr_value_str(httpd_req_t* req,const char* name,char* out,size_t cap){
    if(req->headers[name].size()>=cap)return ESP_FAIL;strcpy(out,req->headers[name].c_str());return ESP_OK;
}
inline int httpd_req_recv(httpd_req_t* req,char* out,size_t n){
    n=std::min({n,req->body.size()-req->position,size_t(1536)});if(!n)return -1;
    memcpy(out,req->body.data()+req->position,n);req->position+=n;return int(n);
}
