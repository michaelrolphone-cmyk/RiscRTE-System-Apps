/* Product-selection regressions against the unchanged owning controller.
 * Golden records are independent fixed bytes, not encoded by the code tested.
 * Storage and clocks here are doubles; actual Runtime coverage is separate. */
#define main owning_controller_test_main
#include STOPWATCH_SCENE_FIXTURE
#undef main

static const uint8_t legacy_raw[20] = {
    0x53,0x57,0x30,0x31,0,0,0,0,0x78,0xe0,0x01,0,0,0,0,0,0x65,0xe9,0x93,0x8e
};
static const uint8_t legacy_utc[20] = {
    0x53,0x57,0x55,0x31,0,0,0,0,0x40,0xf5,0x06,0,0,0,0,0,0xf0,0x6b,0xf0,0xc8
};

static void seed_both(void) {
    setup();
    memcpy(data[0],legacy_raw,sizeof(legacy_raw));
    memcpy(data[1],legacy_utc,sizeof(legacy_utc));
    exists[0]=exists[1]=true;
}
static void unchanged(void) {
    assert(!memcmp(data[0],legacy_raw,sizeof(legacy_raw)));
    assert(!memcmp(data[1],legacy_utc,sizeof(legacy_utc)));
}
static void passed(const char *name) { printf("PASS %s\n",name); }

int main(void) {
    seed_both();select_initial_domain();restore();
    assert(utc_domain&&loaded&&clock_state.elapsed_ms==456000&&writes==0);
    action(6,DOMAIN);
    assert(!utc_domain&&loaded&&clock_state.elapsed_ms==123000&&writes==0);
    action(6,DOMAIN);
    assert(utc_domain&&clock_state.elapsed_ms==456000&&writes==0);unchanged();
    passed("both golden domains survive selection without writes");

    seed_both();exists[1]=false;select_initial_domain();restore();
    assert(!utc_domain&&loaded&&clock_state.elapsed_ms==123000&&!exists[1]&&writes==0);
    assert(!memcmp(data[0],legacy_raw,20));
    passed("legacy raw-only record remains raw with a UTC clock available");

    seed_both();utc=NULL;select_initial_domain();restore();
    assert(!utc_domain);toggle();mono+=1000;epoch++;tick();toggle();
    assert(!clock_state.running&&clock_state.elapsed_ms==124000&&writes==2);
    assert(!memcmp(data[1],legacy_utc,20)&&!memcmp(data[0],"SW01",4));
    passed("raw actions cannot rewrite the UTC record");

    seed_both();select_initial_domain();restore();toggle();mono+=1000;epoch++;tick();toggle();
    assert(!clock_state.running&&clock_state.elapsed_ms==457000&&writes==2);
    assert(!memcmp(data[0],legacy_raw,20)&&!memcmp(data[1],"SWU1",4));
    passed("UTC actions cannot rewrite the raw record");

    seed_both();memcpy(data[1],legacy_raw,20);select_initial_domain();restore();
    assert(utc_domain&&!loaded&&writes==0);toggle();assert(writes==0);
    assert(!memcmp(data[0],legacy_raw,20)&&!memcmp(data[1],legacy_raw,20));
    seed_both();utc=NULL;memcpy(data[0],legacy_utc,20);select_initial_domain();restore();
    assert(!utc_domain&&!loaded&&writes==0);toggle();assert(writes==0);
    assert(!memcmp(data[0],legacy_utc,20)&&!memcmp(data[1],legacy_utc,20));
    passed("domain magic is never reinterpreted in either direction");

    seed_both();data[1][19]^=1;select_initial_domain();restore();
    assert(utc_domain&&!loaded&&writes==0);toggle();assert(writes==0);
    assert(!memcmp(data[0],legacy_raw,20)&&data[1][19]==(legacy_utc[19]^1));
    passed("corrupt preferred record stays visible and is not replaced or hidden");

    seed_both();get_fail=true;select_initial_domain();restore();
    assert(utc_domain&&!loaded&&writes==0);toggle();assert(writes==0);unchanged();
    passed("read failure does not establish absence or initialize data");

    seed_both();select_initial_domain();restore();put_fail=true;toggle();
    assert(uncertain&&pending_pause&&!clock_state.running&&writes==1);unchanged();
    action(6,DOMAIN);reset();assert(utc_domain&&writes==1);unchanged();
    resident.enabled=true;
    risc_scene_event_v1 leave={.struct_size=sizeof(leave),.kind=RISC_SCENE_SUSPEND_EVENT,
        .document_revision=document.revision,.sequence=sequence+1};
    assert(!handle(&leave)&&uncertain&&closes==0);
    leave.kind=RISC_SCENE_CONTROLS_EVENT;leave.sequence=sequence+1;
    assert(!handle(&leave)&&uncertain&&closes==0&&writes==1);unchanged();
    passed("ambiguous save fences domain reset exit and resident controls");

    seed_both();select_initial_domain();restore();toggle();
    uint8_t running_record[20];memcpy(running_record,data[1],20);
    for(unsigned i=0;i<10;i++){mono+=1000;epoch++;tick();}
    assert(clock_state.running&&clock_state.elapsed_ms==466000&&writes==1);
    assert(!memcmp(data[0],legacy_raw,20)&&!memcmp(data[1],running_record,20));
    passed("live ticks never introduce periodic storage writes");

    seed_both();app_main();
    /* The owning acquisition fixture asserts storage instance 2 on every call. */
    assert(polls==1&&closes==1&&releases==4&&writes==0);unchanged();
    passed("actual controller invocation acquires KV2 and leaves both records intact");
    return 0;
}
