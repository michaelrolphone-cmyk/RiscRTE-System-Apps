/* Physical endpoint only. All higher layers use the selected production code. */
#include "RiscProviderV2.h"
extern const void *stopwatch_home_hardware(unsigned);
extern bool stopwatch_home_provider_event(unsigned,unsigned);
static bool start(const risc_provider_dependency_v1 *d,size_t n){
 (void)d;return !n&&stopwatch_home_provider_event(PROVIDER_INDEX,1);
}
static void stop(void){(void)stopwatch_home_provider_event(PROVIDER_INDEX,2);}
static bool quiet(void){return stopwatch_home_provider_event(PROVIDER_INDEX,3);}
static risc_driver_v2 driver={2,sizeof(driver),PROVIDER_ID,PROVIDER_CAP,1,0,start,stop,quiet};
__attribute__((visibility("default"))) const risc_driver_v2 *t5_driver_get(uint32_t v){
 if(v!=2)return 0;
 driver.capability=stopwatch_home_hardware(PROVIDER_INDEX);return &driver;
}
