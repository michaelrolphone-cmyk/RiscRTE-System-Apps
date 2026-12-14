#include "RiscProviderV2.h"
#include "AlarmServiceV2.h"
static int32_t status(void*c,alarm_status_v1*out){(void)c;*out=(alarm_status_v1){.api_version=1,.struct_size=sizeof(*out),.state=ALARM_STATE_READY};return ALARM_OK;}
static int32_t step(void*c){(void)c;return ALARM_OK;}
static int32_t ack(void*c,const alarm_token_v1*t){(void)c;(void)t;return ALARM_INVALID;}
static int32_t prepare(void*c,alarm_sleep_v1*t){(void)c;(void)t;return ALARM_INVALID;}
static const alarm_service_descriptor_v2 api={.base={2,sizeof(api),0,status,step,step,ack,prepare,step},.tag=ALARM_SERVICE_DESCRIPTOR_TAG,.descriptor_version=1,.output_modes=ALARM_MODE_VISUAL};
static bool start(const risc_provider_dependency_v1*d,size_t n){(void)d;return n==0;}
static void stop(void){}
static bool quiet(void){return true;}
static const risc_driver_v2 driver={2,sizeof(driver),"alarm","alarm.service",2,&api,start,stop,quiet};
__attribute__((visibility("default"))) const risc_driver_v2*t5_driver_get(uint32_t v){return v==2?&driver:0;}
