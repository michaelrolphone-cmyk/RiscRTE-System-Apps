/* Exercise the real patched SH2/SHTP sources with a nonresponsive HAL.
 * Only discovery is skipped by supplying the already-established control channel.
 * Public product/calibration APIs and the real transport retry loop do the work.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "sh2.c"

static uint32_t clock_us;
static unsigned opens,closes,reads,writes;
static int write_mode=1;
static bool startup_wait, startup_int, startup_written;
#ifdef TEST_REAR_EARLY_STARTUP
static bool startup_advertisement;
static unsigned startup_frames;
static bool feature_sent;
static uint8_t advertisement[] = {
    0, 0, 0, 0, 0,
    TAG_GUID, 4, GUID_EXECUTABLE, 0, 0, 0,
    TAG_APP_NAME, 11, 'e','x','e','c','u','t','a','b','l','e',0,
    TAG_NORMAL_CHANNEL, 1, 1,
    TAG_CHANNEL_NAME, 7, 'd','e','v','i','c','e',0,
    TAG_GUID, 4, GUID_SENSORHUB, 0, 0, 0,
    TAG_APP_NAME, 10, 's','e','n','s','o','r','h','u','b',0,
    TAG_NORMAL_CHANNEL, 1, 2,
    TAG_CHANNEL_NAME, 8, 'c','o','n','t','r','o','l',0,
};
static const uint8_t reset_notice[] = {5, 0, 1, 0, EXECUTABLE_DEVICE_RESP_RESET_COMPLETE};
#endif
int rearBnoSpiCanServiceTxRetry(const sh2_Hal_t *hal){
    (void)hal;
    return !startup_wait;
}
static int hal_open(sh2_Hal_t *self){(void)self;++opens;return 0;}
static void hal_close(sh2_Hal_t *self){(void)self;++closes;}
static int hal_read(sh2_Hal_t *self,uint8_t *buffer,unsigned len,uint32_t *timestamp){
    (void)self;(void)buffer;(void)len;++reads;
    clock_us+=1000U;*timestamp=clock_us;
#ifdef TEST_REAR_EARLY_STARTUP
    if(startup_advertisement && startup_frames < 2){
        const uint8_t *frame=startup_frames==0 ? advertisement : reset_notice;
        const unsigned size=startup_frames==0 ? sizeof(advertisement) : sizeof(reset_notice);
        assert(len>=size);
        memcpy(buffer,frame,size);
        ++startup_frames;
        return (int)size;
    }
#endif
    if(startup_wait)startup_int=false; // Reading would take the remaining startup window.
    return 0;
}
static int hal_write(sh2_Hal_t *self,uint8_t *buffer,unsigned len){
    (void)self;(void)buffer;++writes;
#ifdef TEST_REAR_EARLY_STARTUP
    if(startup_advertisement){
        clock_us+=1000U;
        if(startup_frames!=1 || feature_sent) return 0;
        assert(len==21 && buffer[2]==2 && buffer[3]==0);
        assert(buffer[4]==0xFD && buffer[5]==SH2_ROTATION_VECTOR);
        assert(buffer[9]==0x50 && buffer[10]==0xC3); // 50,000 microseconds
        feature_sent=true;
        return (int)len;
    }
#endif
    if(startup_wait){
        clock_us+=1000U;
        if(startup_int){
            startup_written=true;
            return (int)len;
        }
        if(writes==1)startup_int=true; // INT falls after the first write check.
        return 0;
    }
    return write_mode>0?(int)len:write_mode;
}
static uint32_t hal_time(sh2_Hal_t *self){(void)self;return clock_us;}
static sh2_Hal_t hal={hal_open,hal_close,hal_read,hal_write,hal_time};

static void open_discovered(void){
    assert(sh2_open(&hal,0,0)==SH2_OK);
    /* Channel0 already exists in SHTP; this avoids mocking advertisements. */
    _sh2.controlChan=0;
}
static void no_reply(void){
    write_mode=1;open_discovered();
    sh2_ProductIds_t ids;memset(&ids,0,sizeof(ids));
    uint32_t start=clock_us;
    assert(sh2_getProdIds(&ids)==SH2_ERR_TIMEOUT);
    assert((uint32_t)(clock_us-start)>=2000000U);
    assert((uint32_t)(clock_us-start)<=2001000U);
    assert(writes>0&&reads>0);
    start=clock_us;assert(sh2_setCalConfig(SH2_CAL_ACCEL)==SH2_ERR_TIMEOUT);
    assert((uint32_t)(clock_us-start)>=2000000U);
    start=clock_us;assert(sh2_saveDcdNow()==SH2_ERR_TIMEOUT);
    assert((uint32_t)(clock_us-start)>=2000000U);
    sh2_close();
    puts("PASS real SH2 product/calibration/save missing replies reach the deadline");
}
static void write_stall(void){
    write_mode=0;open_discovered();
    sh2_ProductIds_t ids;memset(&ids,0,sizeof(ids));
    uint32_t start=clock_us;
    assert(sh2_getProdIds(&ids)==SH2_ERR_TIMEOUT);
    assert((uint32_t)(clock_us-start)>=2000000U);
    assert((uint32_t)(clock_us-start)<=2001000U);
    sh2_close();
    puts("PASS real SHTP repeated zero-byte HAL writes reach the deadline");
}
static void negative_write(void){
    write_mode=-99;open_discovered();
    sh2_ProductIds_t ids;memset(&ids,0,sizeof(ids));
    uint32_t start=clock_us;
    assert(sh2_getProdIds(&ids)==-99);
    assert(clock_us==start);
    sh2_close();
    puts("PASS real SHTP negative HAL error ends the operation immediately");
}
static void lifecycle(void){
    sh2_close();sh2_close();
    unsigned before=closes;
    for(unsigned i=0;i<12;++i){write_mode=1;open_discovered();sh2_close();sh2_close();}
    assert(closes==before+12);
    puts("PASS null close and repeated sessions release the actual SHTP slots");
}
static void startup_tx_gets_interrupt(void){
    open_discovered();
    const unsigned reads_before=reads;
    sh2_SensorConfig_t config={0};
    config.reportInterval_us=50000;
    writes=0;startup_wait=true;
    assert(sh2_setSensorConfig(SH2_ROTATION_VECTOR,&config)==SH2_OK);
    assert(startup_written && writes==2 && reads==reads_before);
    startup_wait=false;sh2_close();
    puts("PASS startup transmit preserves the pending SPI interrupt");
}
#ifdef TEST_REAR_EARLY_STARTUP
static void startup_config_shares_irq_with_reset(void){
    advertisement[0]=sizeof(advertisement);
    startup_advertisement=true;

    assert(sh2_open(&hal,0,0)==SH2_OK && _sh2.resetComplete);
    sh2_SensorConfig_t config={0};
    config.reportInterval_us=50000;
    assert(sh2_setSensorConfig(SH2_ROTATION_VECTOR,&config)==SH2_ERR_TIMEOUT);
    assert(!feature_sent);
    sh2_close();

    startup_frames=0;
    int32_t startup_status=-9999;
    assert(sh2_openRearSpi(&hal,0,0,&startup_status)==SH2_OK);
    assert(feature_sent && startup_status==SH2_OK);
    assert(startup_frames==2 && _sh2.resetComplete);
    sh2_close();
    startup_advertisement=false;
    puts("PASS first feature command uses startup INT before the reset frame is consumed");
}
#endif
int main(int argc,char **argv){
    if(argc>1&&strcmp(argv[1],"no-reply")==0){no_reply();return 0;}
    if(argc>1&&strcmp(argv[1],"write-stall")==0){write_stall();return 0;}
    no_reply();write_stall();negative_write();lifecycle();startup_tx_gets_interrupt();
#ifdef TEST_REAR_EARLY_STARTUP
    startup_config_shares_irq_with_reset();
#endif
    clock_us=UINT32_MAX-1000000U;no_reply();
    puts("PASS real SH2 deadline remains bounded across the 32-bit microsecond wrap");
    return 0;
}
