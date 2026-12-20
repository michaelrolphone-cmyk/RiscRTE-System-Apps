#include "ota_sdk.h"
#include "OtaAdmission.h"
#include "RelayOta.h"
#include <cassert>

static const uint8_t mac[] = {0x30,0xed,0xa0,0xd9,0x5f,0x24};

static JsonDocument readStatus() {
    httpd_req_t req;
    fake::handlers.at(HTTP_GET)(&req);
    assert(req.status=="200 OK");
    JsonDocument result;
    assert(!deserializeJson(result, req.response));
    assert(result["device"]=="relay6ch.30eda0d95f24");
    assert(result["enrolled"]==true && result["protocol"]==1);
    return result;
}

static httpd_req_t request() {
    auto status=readStatus();
    httpd_req_t req;
    req.body.resize(5300);
    for (size_t i=0;i<req.body.size();++i) req.body[i]=uint8_t(i);
    req.content_len=req.body.size();
    uint8_t hash[32];
    char hex[65];
    Infra::rawHash(req.body.data(),req.body.size(),hash);
    Infra::hexEncode(hash,sizeof(hash),hex);
    req.headers["X-OTA-SHA256"]=hex;
    req.headers["X-OTA-Nonce"]=status["nonce"].as<const char*>();
    const auto message="relay6ch-ota-v1\n"+status["device"].as<std::string>()+"\n"+
        req.headers["X-OTA-Nonce"]+"\n"+std::to_string(req.content_len)+"\n"+hex+"\n";
    Infra::rawHmac(fake::secret.data(),reinterpret_cast<const uint8_t*>(message.data()),message.size(),hash);
    Infra::hexEncode(hash,sizeof(hash),hex);
    req.headers["X-OTA-HMAC"]=hex;
    return req;
}

static void send(httpd_req_t& req) { fake::handlers.at(HTTP_POST)(&req); }

int main(int argc,char** argv) {
    assert(argc==2);
    const bool factory=!strcmp(argv[1],"factory");
    const bool rollback=!strcmp(argv[1],"rollback");
    fake::running=factory?&fake::factory:&fake::a;
    fake::boot=fake::running;
    fake::state=ESP_OTA_IMG_PENDING_VERIFY;
    for(size_t i=0;i<fake::secret.size();++i)fake::secret[i]=uint8_t(i);
    RelayOta::armBootTrial();
    RelayOta::start(mac);
    RelayOta::tick(true,true,false,true);
    assert(RelayOta::available());
    assert(readStatus()["trial"]==(factory?"factory":"pending"));
    if(!factory){
        assert(RelayOta::pendingTrial()&&fake::deadline);
        auto premature=request();send(premature);
        assert(premature.status=="409 Conflict"&&fake::writes==0);
        if(rollback){
            RelayOta::tick(false,false,false,true);
            fake::deadline(nullptr);
            assert(fake::boot==&fake::factory&&fake::restarts==1&&fake::accepted==0);
            return 0;
        }
        fake::now+=3000001;
        RelayOta::tick(true,true,false,true);
        assert(!RelayOta::pendingTrial()&&fake::accepted==1&&!fake::deadline);
        assert(readStatus()["trial"]=="accepted");
    }
    auto unauthorized=request();
    unauthorized.headers["X-OTA-HMAC"][0]^=1;
    send(unauthorized);
    assert(unauthorized.status=="403 Forbidden"&&!fake::writes);
    auto oversize=request();
    oversize.content_len=fake::a.size+1;
    send(oversize);
    assert(oversize.status=="413 Content Too Large"&&!fake::writes);

    // A physical command arrives while the HTTP worker is asking for custody.
    fake::delayed=[] {RelayOta::tick(true,true,true,false);};
    auto busy=request();send(busy);
    assert(busy.status=="409 Conflict"&&!fake::writes&&!RelayOta::held());
    assert(readStatus()["last_update"]=="physical_work");
    send(busy);
    assert(busy.status=="403 Forbidden"); // signed challenge was consumed

    fake::delayed=[] {RelayOta::tick(true,true,false,false);};
    auto drainTimeout=request();send(drainTimeout);
    assert(drainTimeout.status=="409 Conflict"&&!fake::writes&&!RelayOta::draining());
    assert(readStatus()["last_update"]=="drain_timeout");
    fake::delayed=[] {RelayOta::tick(true,true,false,true);};

    auto interrupted=request();
    interrupted.body.resize(2600);
    send(interrupted);
    assert(interrupted.status=="422 Unprocessable Content"&&fake::aborts==1);
    assert(!RelayOta::held()&&fake::boot==fake::running);
    assert(readStatus()["last_update"]=="body_receive_failed"&&readStatus()["flash_bytes_written"]==2600);
    auto corrupt=request();
    corrupt.body.back()^=1;
    send(corrupt);
    assert(fake::aborts==2&&fake::boot==fake::running);
    assert(readStatus()["last_update"]=="digest_mismatch");
    fake::badImage=true;
    auto invalid=request();send(invalid);
    assert(invalid.status=="422 Unprocessable Content"&&!RelayOta::held()&&fake::boot==fake::running);
    fake::badImage=false;
    fake::wrongProduct=true;
    auto wrong=request();send(wrong);
    assert(wrong.status=="422 Unprocessable Content"&&fake::boot==fake::running);
    fake::wrongProduct=false;

    auto good=request();send(good);
    assert(good.status=="202 Accepted"&&fake::flashed==good.body);
    assert(fake::writing==(factory?&fake::a:&fake::b));
    assert(fake::boot==fake::writing&&fake::restarts==1&&RelayOta::held());
    // No new physical admissions after image selection until reboot.
    RelayOta::tick(true,true,true,true);
    assert(RelayOta::held());
}
