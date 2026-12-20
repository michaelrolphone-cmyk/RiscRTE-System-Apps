#pragma once
#include "CameraFrame.h"
#include "Policy.h"
#include "Hardware.h"
#include "Journal.h"
#include "Transport.h"
#include "Station.h"
#include "Portal.h"
#include "RiscInfraNodeV1.h"
#include <RiscPlatformClockV1.h>
#include <RiscEntropyV1.h>
#include <RiscPlatformRecoveryV1.h>
namespace Infra {
enum class Phase:uint32_t {Cold,Recover,Connect,Nonce,Ready,Send,Receive,Save,Backoff,Drain,Stopped,AuthBlocked,CapacityBlocked,StorageBlocked,Retained,ProtocolBlocked,SetupStart,SetupPortal,SetupSave,SetupFinish,SetupLeave,SetupJoin,SetupRetry};
enum class Action:uint32_t {None,Enroll,Open,Sync,PoolGet,PoolPut,OfferGet,OfferPut,Assignment,Plan,Claim,Prepare,Renew,Result,Stop,Observe,Maintain,Probe,Desired,Review,ProviderGet,DesiredReport,Inventory,ReceiptLookup,RotationPrepare,RotationActivate,RotationConfirm,Snapshot,Control,Progress,Heartbeat,BindingRenew,BindingResult,BindingStop,RejectPrepare,RelayConfig,RelayPoll,RelayPost,RelayDeadletter,RelayAck,RelayHealth,RelayIdentity,RelayEnrollmentReview,RelayEnrollmentComplete,RelayLoad,RelayReceipt,RelayVerify,RelayEnrollmentVerified,RelayLease,RelayCheckpoint,RelayChallenge,RelayChallengeStatus,HardwareIntent,HardwareOutcome,CameraInventory,CameraBegin,CameraFinalize};
class Node {
 public:
 void (*upgradeSetup)(JsonObject,JsonObjectConst,JsonObject)=nullptr;
 // A product can move physical execution to an independently fenced provider.
 // Defaults keep all existing infrastructure products and their setup unchanged.
 bool externalHardware=false,allowBiomeSetup=false,biomeTargetLocked=false;
 void (*setupCommitted)(JsonObjectConst)=nullptr;
 Hardware hardware{};
 bool hardwareReady()const{return !externalHardware&&hardware.ready&&hardware.execute&&hardware.ready(hardware.context);}
 bool legacyProvider(JsonObjectConst pin)const{return !externalHardware||!hardwareCapability(pin["capability_id"]|"");}
 unsigned legacyProviderCount()const{unsigned count=0;for(auto p:config["service"]["providers"].as<JsonArrayConst>())if(legacyProvider(p))++count;return count;}
 JsonObjectConst legacyProviderAt(unsigned index)const{for(auto p:config["service"]["providers"].as<JsonArrayConst>()){if(!legacyProvider(p))continue;if(!index)return p.as<JsonObjectConst>();--index;}return JsonObjectConst();}
 bool workReady()const{return roleReady(32000)||hardwareReady();}
 int hardwareStep();
 risc_platform_recovery_v1 recovery{};risc_recovery_snapshot_v1 recoveryHealth{};unsigned networkFailures=0;uint64_t networkFailedSince=0,phaseSince=0;Phase supervisedPhase=Phase::Cold;
 // Participant failures have their own circuit. They must not silence the
 // independently authenticated relay or overwrite unresolved request custody.
 bool serviceBlocked=false;unsigned serviceFailures=0;uint64_t serviceRetryAt=0;char serviceError[64]{};
 const risc_still_camera_v1* camera=nullptr;
 bool cameraReady=false;
 uint64_t cameraProbeAt=0,cameraOfferAt=0;
 static constexpr uint32_t CameraMax=8192;
 bool cameraSpec(JsonVariantConst spec)const{return spec["capability"]["capability_id"]=="camera.capture";}
 bool cameraJob()const{return cameraSpec(journal.state["job"]["spec"]);}
 bool canReceiveWork()const{return workReady()||cameraReady;}
 JsonObjectConst provider(const char* cap)const{
  if(!strcmp(cap,"camera.capture"))return config["service"]["camera"]["provider"];
  return find(config["service"]["providers"],"capability_id",cap);
 }
 InfraCameraFrame frame{};
 char frameHash[65]{}, frameArtifact[128]{};
 const InfraCameraApi* frameApi()const{return camera&&camera->struct_size>=sizeof(InfraCameraApi)?reinterpret_cast<const InfraCameraApi*>(camera):nullptr;}
 void releaseFrame(){if(frame.bytes)frameApi()->release(&frame);}
 static bool dimensions(JsonObjectConst input){return keys(input,{})||(keys(input,{"width","height"})&&integer(input["width"],1,65535)&&integer(input["height"],1,65535));}
 int cameraInventory();int capture();int frameResult(JsonObjectConst data);
 Journal journal;Transport net;Portal portal;uint64_t setupDeadline=0;bool setupFailed=false,setupRecovery=false;infra_station_v1 station{};risc_platform_clock_api_v1 clock{};risc_entropy_v1 entropy{};
 Allocator configMemory{196608},exchangeMemory{262144},responseMemory{393216};JsonDocument config{&configMemory},request{&exchangeMemory},response{&responseMemory};
 risc_infra_memory_v1 memory{};risc_infra_status_v1 status{};Cadence cadence[8]{};char cursors[8][513]{};
 Phase phase=Phase::Cold,afterSave=Phase::Ready;Action action=Action::None;bool durable=false,loaded=false,rebootRecovery=true,drain=false,initialized=false;
 bool snapshotNeeded=true,snapshotComplete=false;unsigned snapshotStage=0;char snapshotAfter[129]{},controlHash[65]{};uint64_t controlSequence=0;
 uint64_t waitUntil=0,nextSync=0,nextInventory=0,inventoryRetryAt=0,leaseUntil=0,serial=0,saveSequence=0,sessionGeneration=0,cursor=0;
 unsigned inventoryBatch=0;unsigned failures=0,bindingIndex=0,fairness=0,inventoryIndex=0;bool poolStage=true,inventoryNeeded=true,externalJob=false,poolsEstablished=false,lastCapacity=false,receiptChecked=false;uint64_t inventoryRevision=0;
 char sessionId[128]{},boot[65]{},poolId[160]{},offerId[200]{},assignmentId[128]{},planId[128]{};
 struct Diagnostic{uint64_t at;uint32_t phase,pending;char reason[112];};static_assert(sizeof(Diagnostic)==128,"diagnostic ring slot");Diagnostic diagnostics[128]{};uint32_t diagnosticNext=0;
 bool relayReady=false,relayBlocked=false,relayYield=false,relayUpgradePending=false;unsigned relayIndex=0,relayFair=0;char relaySlot[65]{};uint64_t relayPollAt[RelayAttachmentsMax]{},relayHealthAt=0,relayRetryAt=0,sentinelRetryAt=0;char relayError[64]{};
 bool relayIdentityReady=false,relayVerificationPrepared=false;unsigned enrollmentIndex=0;uint64_t enrollmentPollAt=0;
 uint64_t relayFence=0,relayLeaseUntil=0,relayLeaseRetryAt=0;char relayCheckpointHash[65]{};
 bool sharedRelay()const{return config["relay"]["shared"].is<JsonObjectConst>();}
 bool relayMode()const{return (hasMode(configuration(),"relay")||hasMode(configuration(),"explorer")||hasMode(configuration(),"continuity"))&&(!automaticRole()||hasMode(configuration(),"relay")||sharedRelay()||roleBusy());}
 uint64_t roleLeaseUntil=0,roleNotBefore=0;bool roleGrantDirty=false;
 bool mixedAllocation()const{return (config["allocation"]["max_assignments"]|5)>1;}
 bool roleConfiguration(JsonObjectConst,JsonObject)const;void roleOffer(JsonObject,const char*)const;
 bool automaticRole()const{return config["allocation"]["automatic"]==true;}
 bool roleReady(uint64_t budget=0)const{return !automaticRole()||(roleLeaseUntil>now()+budget&&now()>=roleNotBefore&&journal.state["allocation"]["state"]=="applied"&&journal.state["allocation"]["target"]["state"]=="assigned");}
 bool roleProfiles(JsonArray)const;void roleRequest(JsonObject);bool roleGrant(JsonObjectConst);int roleStep();
 bool roleBusy()const{return journal.state["pending"].size()||!journal.state["job"].isNull()||!journal.state["relay"]["pending"].isNull()||journal.state["relay"]["deliveries"].size()||journal.state["relay"]["enrollments"].size()||journal.state["relay"]["verification"].size()||text(journal.state["relay"]["sentinel"]["id"],128)||!journal.state["relay"]["sentinel"]["result"].isNull();}
 char* encoded=nullptr;bool bindingDisabled[8]{};
 uint64_t now()const{return clock.monotonic_ms(clock.context);}
 JsonObjectConst configuration()const{return journal.state["configuration"].is<JsonObjectConst>()?journal.state["configuration"].as<JsonObjectConst>():config["configuration"].as<JsonObjectConst>();}
 JsonArrayConst bindings()const{return configuration()["bindings"].as<JsonArrayConst>();}
 JsonObjectConst bindingAt(unsigned i)const{return bindings()[i].as<JsonObjectConst>();}
 JsonObjectConst endpoint(unsigned i)const{return find(config["endpoints"],"endpoint_policy_id",bindingAt(i)["endpoint_policy_id"]|"");}
 const char* credential(const char* ref)const{if(action==Action::RelayVerify&&journal.state["relay"]["verification"]["secrets"][ref].is<const char*>())return journal.state["relay"]["verification"]["secrets"][ref];return journal.state["relay"]["secrets"][ref].is<const char*>()?(journal.state["relay"]["secrets"][ref]|""):(journal.state["credentials"][ref]|"");}
 // This path only owns networking. It cannot erase or bypass legacy identity,
 // bootstrap authority, or unresolved requests just because native config exists.
 bool networkOnly()const{return allowBiomeSetup&&biomeSetup(journal.state["biomerte"])&&!text(journal.state["participant_id"],128)&&!text(journal.state["bootstrap"],1024)&&!credential(config["service"]["credential_ref"]|"")[0]&&!roleBusy();}
 void reason(Phase p,const char* why){if(phase!=p||strcmp(status.reason,why)){auto& d=diagnostics[diagnosticNext++%128];d={};d.at=now();d.phase=static_cast<unsigned>(p);d.pending=journal.state["pending"].size();copy(d.reason,sizeof(d.reason),why);status.diagnostic_events=diagnosticNext;}phase=p;copy(status.reason,sizeof(status.reason),why);}
 int retained(){reason(Phase::Retained,"retained_fault");return INFRA_RETAINED;}
 int block(Phase p,const char* why){
  if(loaded&&boot[0]&&!relayAction()&&(p==Phase::AuthBlocked||p==Phase::ProtocolBlocked)){
   serviceBlocked=true;copy(serviceError,sizeof(serviceError),why);relayHealthAt=0;relayYield=false;
   reason(Phase::Ready,why);return 1;
  }
  reason(p,why);return INFRA_BLOCKED;
 }
 int serviceRetry(const char* why){
  if(action==Action::Maintain){reason(Phase::Ready,"maintenance_retry_on_binding_cadence");return 1;}
  // HTTP status precedes body parsing: gateways need not return our JSON.
  // Unknown effects stay in pending and are reconciled by original identity.
  const unsigned shift=serviceFailures<4?serviceFailures:4;
  const uint64_t delay=5000ULL<<shift;
  if(serviceFailures<UINT32_MAX)++serviceFailures;
  serviceRetryAt=now()+(delay>60000?60000:delay);
  copy(serviceError,sizeof(serviceError),why);relayYield=false;
  reason(Phase::Ready,why);return 1;
 }
 void id(char* out,size_t size){snprintf(out,size,"infra:%.32s:%llu",boot,static_cast<unsigned long long>(++serial));}
 bool initialize(){if(initialized)return true;encoded=static_cast<char*>(std::malloc(16385));initialized=encoded&&net.initialize();return initialized;}
 int bootstrap(){
  if(phase!=Phase::Cold)return phase==Phase::Retained?-2:0;
  if(!initialize())return block(Phase::CapacityBlocked,"allocation_failed");
  uint32_t bytes=0;uint64_t revision=0;auto& b=journal.backend->base;
  auto r=b.stat(b.context,"node-policy.json",&bytes,&revision);if(r==RISC_APP_DATA_RETAINED)return retained();if(r==RISC_APP_DATA_BUSY)return 1;
  if(r||bytes>PolicyMax||!bytes)return block(Phase::StorageBlocked,"policy_missing_or_oversize");
  r=b.read(b.context,"node-policy.json",revision,encoded,16384,&bytes,&revision);if(r==RISC_APP_DATA_RETAINED)return retained();if(r==RISC_APP_DATA_BUSY||r==RISC_APP_DATA_STALE)return 1;
  if(r||!parse(config,encoded,bytes)||!policy(config))return block(Phase::StorageBlocked,"policy_invalid");
  r=journal.load();if(r==-2)return retained();if(r>0)return 1;if(r<0){char why[112];snprintf(why,sizeof(why),"%s rc=%d size=%u",journal.loadError,int(journal.loadBackendStatus),unsigned(journal.loadBytes));return block(Phase::StorageBlocked,why);}
  if(!journal.state["setup_policy"].isNull()){
   if(upgradeSetup)upgradeSetup(journal.state["setup_policy"].as<JsonObject>(),config.as<JsonObjectConst>(),journal.state["relay"].as<JsonObject>());
   config.set(journal.state["setup_policy"]);if(!policy(config))return block(Phase::StorageBlocked,"saved_setup_policy_invalid");}
  if(!Infra::configuration(configuration(),config["endpoints"],config["service"]["contact_interval_ms"]))return block(Phase::StorageBlocked,"configuration_invalid");
  for(auto kv:journal.state["credentials"].as<JsonObjectConst>())if(!text(kv.value(),1024))return block(Phase::StorageBlocked,"credential_invalid");
  if(allowBiomeSetup&&setupCommitted&&biomeSetup(journal.state["biomerte"]))setupCommitted(journal.state["biomerte"].as<JsonObjectConst>());
  if(!journal.state["credentials"][config["wifi"]["credential_ref"]|""].is<const char*>()||(!networkOnly()&&!credential(config["service"]["credential_ref"])[0])){reason(Phase::SetupStart,"phone_setup_required");return 1;}
  if(!networkOnly()&&!text(journal.state["participant_id"],128)&&(!text(journal.state["bootstrap"],1024)||!text(journal.state["enrollment_id"],128)||!digest(journal.state["credential_sha256"])))return block(Phase::AuthBlocked,"enrollment_provisioning_required");
  configureCadence();loaded=true;reason(journal.state["setup_pending"]==true?Phase::SetupJoin:Phase::Connect,"network_connecting");return 1;
 }
 void configureCadence(){unsigned i=0;for(auto b:bindings()){cadence[i]={};cadence[i].interval=b["cadence_ms"];cadence[i].timeout=b["timeout_ms"];cadence[i].required=b["required"];bindingDisabled[i]=!bindingAllowed(configuration(),b);cursors[i][0]=0;++i;}}
 bool capacity()const{
  auto l=config["low_water"];
  return memory.internal_free>=l["internal_free"].as<uint64_t>()&&memory.internal_largest>=l["internal_largest"].as<uint64_t>()&&memory.dma_free>=l["dma_free"].as<uint64_t>()&&memory.dma_largest>=l["dma_largest"].as<uint64_t>()&&memory.psram_free>=l["psram_free"].as<uint64_t>()&&memory.psram_largest>=l["psram_largest"].as<uint64_t>()&&memory.stack_headroom>=l["stack_headroom"].as<uint32_t>();
 }
 bool bootReady()const{
  // A timer, socket connection or early lifecycle phase is not installation
  // health. Preserve rollback eligibility until this boot has reconciled.
  if(serviceBlocked||serviceRetryAt||journal.state["protocol_rejections"]["quarantined"]==true||phase!=Phase::Ready||!loaded||rebootRecovery||snapshotNeeded||inventoryNeeded||!poolsEstablished||!sessionId[0]||!status.last_sync_ms||drain||!capacity()||journal.retained||journal.blocked||journal.reload||journal.writeToken||journal.state["pending"].size())return false;
  unsigned i=0;for(auto b:bindings()){
   if(bindingAllowed(configuration(),b)&&b["required"]==true&&(bindingDisabled[i]||!cadence[i].lastCompleted))return false;
   ++i;
  }
  return true;
 }
 JsonObject make(Action a,const char* family,const char* operation){request.clear();action=a;request["protocol_version"]="1.0";request["family"]=family;request["operation"]=operation;char op[128];id(op,sizeof(op));request["operation_id"]=op;return request["arguments"].to<JsonObject>();}
 void session(JsonObject a){a["participant_id"]=journal.state["participant_id"];a["session_id"]=sessionId;a["generation"]=sessionGeneration;}
 void attempt(JsonObject a){a["attempt_id"]=journal.state["job"]["attempt_id"];a["generation"]=journal.state["job"]["generation"];}
 int persist(Phase next){afterSave=next;saveSequence=journal.seq+1;reason(Phase::Save,"durable_snapshot_pending");return 1;}
 int send(bool critical){
  if(request.overflowed()||measureJson(request)>16384)return block(Phase::CapacityBlocked,"request_exceeds_bound");
  durable=critical;
  if(critical){auto pending=journal.state["pending"].as<JsonArray>();if(pending.size()>=PendingMax)return block(Phase::CapacityBlocked,"pending_full");auto p=pending.add<JsonObject>();p["action"]=static_cast<unsigned>(action);p["boot_id"]=boot;p["request"].set(request);if(measureJson(p)>pendingRecordLimit(p)||journal.state.overflowed()||measureJson(journal.state)>StateMax-33){pending.remove(pending.size()-1);return block(Phase::CapacityBlocked,"durable_record_exceeds_bound");}return persist(Phase::Send);}
  reason(Phase::Send,"request_ready");return 1;
 }
 bool durableAction(unsigned a)const{switch(static_cast<Action>(a)){case Action::Enroll:case Action::Claim:case Action::Prepare:case Action::Result:case Action::Stop:case Action::Observe:case Action::DesiredReport:case Action::RotationPrepare:case Action::RotationActivate:case Action::RotationConfirm:case Action::BindingResult:case Action::BindingStop:case Action::RejectPrepare:case Action::HardwareIntent:case Action::HardwareOutcome:return true;default:return false;}}
 int resume(){auto p=journal.state["pending"][0];if(!p["request"].is<JsonObject>()||!durableAction(p["action"].as<unsigned>()))return block(Phase::StorageBlocked,"pending_record_invalid");if(!receiptChecked&&p["action"]!=static_cast<unsigned>(Action::Enroll)){auto a=make(Action::ReceiptLookup,"inspect","operation_get");a["lookup_operation_id"]=p["request"]["operation_id"];return send(false);}receiptChecked=false;request.set(p["request"]);action=static_cast<Action>(p["action"].as<unsigned>());durable=true;reason(Phase::Send,"replay_same_operation_identity");return 1;}
 int finish(Phase next=Phase::Ready){if(durable){journal.state["pending"].as<JsonArray>().remove(0);durable=false;return persist(next);}phase=next;return 1;}
 int backoff(const char* why){if(!strcmp(why,"transport_open_failed")||!strcmp(why,"network_failure")||!strcmp(why,"outcome_unknown_same_identity")||!strcmp(why,"wifi_reconnect_backoff"))networkFailed();uint32_t random=0;auto e=entropy.fill(entropy.context,&random,sizeof(random));if(e==RISC_ENTROPY_RETAINED)return retained();/* Retry jitter is not a security nonce. Entropy failure must not stop recovery. */if(e!=0)random=uint32_t(now());waitUntil=now()+1000+retryDelay(failures++,random);reason(Phase::Backoff,why);return 1;}
 void transportReason(){char line[112];snprintf(line,sizeof(line),"%s action=%u phase=%u err=%d sent=%u recv=%u ms=%llu",net.outcome==RISC_HTTP_TIMEOUT?"http_timeout":"http_error",unsigned(action),unsigned(net.info.phase),net.outcome,unsigned(net.info.sent_bytes),unsigned(net.info.received_bytes),static_cast<unsigned long long>(now()-net.started));reason(phase,line);}
 bool relayAction()const{return action>=Action::RelayConfig&&action<=Action::RelayChallengeStatus;}
 bool enrollmentQueue(JsonObjectConst);int enrollmentStep();int enrollmentReceived(JsonObjectConst);int enrollmentApply(JsonObject,bool approved=true);
 JsonObject relayPending(){auto r=journal.state["relay"];return relaySlot[0]?r["deliveries"][relaySlot].as<JsonObject>():r["pending"].as<JsonObject>();}
 int enrollmentVerify();int enrollmentVerified();int sentinelStep();int relayPost(JsonObjectConst);int relayStep();int relayTransmit();int relayReceived();int relayFailure(const char*);
 int rejectSavedRequest();
 int transmit(){
  if(relayAction())return relayTransmit();
  bool external=action==Action::Maintain||action==Action::Probe;
  if(external&&(!roleReady(cadence[bindingIndex].timeout+2000)||!bindingAllowed(configuration(),bindingAt(bindingIndex)))){phase=Phase::Ready;return externalJob?stopJob("mode_changed_before_dispatch"):1;}
  if(external&&externalJob&&(drain||now()+cadence[bindingIndex].timeout+1000>=leaseUntil))return stopJob("grant_or_cancellation_before_dispatch");
  if(external&&net.wall(now())*1000>=bindingAt(bindingIndex)["expires_at_ms"].as<uint64_t>()){bindingDisabled[bindingIndex]=true;phase=Phase::Ready;return externalJob?stopJob("binding_expired_before_dispatch"):1;}
  auto e=external?endpoint(bindingIndex):config["service"].as<JsonObjectConst>();
  const char* bearer=credential(e["credential_ref"]|"");const char* site=credential(e["site_credential_ref"]|"");
  if((e["credential_ref"]|"")[0]&&!bearer[0])return block(Phase::AuthBlocked,"credential_reference_unresolved");
  char authorization[1032]{},siteAuthorization[1032]{};snprintf(authorization,sizeof(authorization),"Bearer %s",bearer);snprintf(siteAuthorization,sizeof(siteAuthorization),"Bearer %s",site);
  risc_http_header_v2 h[8]{};unsigned count=0;h[count++]={"Accept","application/json"};if(!external)h[count++]={"X-Infrastructure-Profile","esp32s3-infrastructure/1"};if(bearer[0])h[count++]={"Authorization",authorization};if(site[0])h[count++]={"OAI-Sites-Authorization",siteAuthorization};
  unsigned method=action==Action::Probe?RISC_HTTP_GET:RISC_HTTP_POST;size_t bytes=0;
  if(method==RISC_HTTP_POST){h[count++]={"Content-Type","application/json"};bytes=serializeJson(request,encoded,16385);}
  if(action==Action::Enroll)h[count++]={"X-Enrollment-Id",journal.state["enrollment_id"]|""};
  if(action==Action::Probe){auto cp=journal.state["checkpoints"][bindingAt(bindingIndex)["binding_id"]|""];if(text(cp["etag"],512))h[count++]={"If-None-Match",cp["etag"]};if(text(cp["last_modified"],128))h[count++]={"If-Modified-Since",cp["last_modified"]};}
  auto r=net.begin(e["url"]|"",method,h,count,encoded,bytes,external?bindingAt(bindingIndex)["response_max_bytes"].as<unsigned>():32768,external?cadence[bindingIndex].timeout:ServiceRequestTimeoutMs,config["service"]["time_server"],now());
  volatile char* secret=authorization;for(size_t i=0;i<sizeof(authorization);++i)secret[i]=0;secret=siteAuthorization;for(size_t i=0;i<sizeof(siteAuthorization);++i)secret[i]=0;
  if(r==-2)return retained();if(r<0)return backoff("transport_open_failed");if(r)return 1;status.requested++;reason(Phase::Receive,"request_in_flight");return 1;
 }
 int stopJob(const char* why){releaseFrame();if(!externalHardware&&hardware.cancel&&!hardware.cancel(hardware.context))return 1;if(text(journal.state["job"]["binding_id"],128)){auto a=make(Action::BindingStop,"execution","binding_report");a["binding_id"]=journal.state["job"]["binding_id"];a["generation"]=journal.state["job"]["generation"];a["kind"]="stopped";a["evidence"]["quiescent"]=true;a["evidence"]["process_identity"]=boot;a["evidence"]["reason"]=why;return send(true);}if(!text(journal.state["job"]["attempt_id"],128)){journal.state["job"]=nullptr;return persist(Phase::Ready);}auto a=make(Action::Stop,"execution","stop_report");attempt(a);a["evidence"]["quiescent"]=true;a["evidence"]["process_identity"]=boot;a["evidence"]["reason"]=why;return send(true);}
 void networkFailed(){if(!networkFailures)networkFailedSince=now();if(networkFailures<UINT32_MAX)++networkFailures;}
 void networkSucceeded(){networkFailures=0;networkFailedSince=0;}
 void supervise(){
  if(!recovery.feed)return;const auto at=now();
  if(phase!=supervisedPhase){supervisedPhase=phase;phaseSince=at;}
  // A returned, quiescent blocked state is not a stalled executor. Keep its
  // diagnostic/custody available instead of rebooting into the same rejection.
  // An asynchronous operation that stops progressing still loses its feed.
  const bool blocked=phase==Phase::AuthBlocked||phase==Phase::CapacityBlocked||phase==Phase::StorageBlocked||phase==Phase::ProtocolBlocked;
  const bool waiting=phase==Phase::Ready||phase==Phase::Backoff||phase==Phase::SetupPortal||phase==Phase::Stopped||blocked;
  if(waiting||at-phaseSince<30000)recovery.feed(recovery.context);
  if(recovery.snapshot){recoveryHealth.struct_size=sizeof(recoveryHealth);recovery.snapshot(recovery.context,&recoveryHealth);}
  if(networkFailures>=6&&at-networkFailedSince>=120000&&phase!=Phase::Save&&phase!=Phase::Stopped&&!blocked&&recovery.restart)recovery.restart(recovery.context);
 }
 int advance(){
  supervise();
  if(phase==Phase::Retained||journal.retained||net.retained)return retained();
  if(phase==Phase::Cold)return bootstrap();
  if(phase>=Phase::SetupStart)return setupStep();
  if(phase==Phase::Save){int r;if(journal.writeToken)r=journal.collect();else if(journal.reload){r=journal.load();}else r=journal.save();if(r==-2)return retained();if(r<0)return block(Phase::StorageBlocked,"state_commit_failed");if(r)return 1;if(journal.seq!=saveSequence||journal.loadedCrc!=journal.desiredCrc){roleLeaseUntil=0;nextSync=0;reason(boot[0]?Phase::Recover:Phase::Nonce,"commit_unknown_reloaded");return 1;}phase=afterSave;return 1;}
  if(phase==Phase::Send)return transmit();
  if(phase==Phase::Receive){
   // The host samples capacity once per scheduler turn. Closing TLS can return
   // tens of kilobytes. Admit the reply on the next sample, after teardown.
   if(net.done&&!net.token)return received();
   const int r=net.advance(now());return r==-2?retained():1;
  }
  if(phase==Phase::Backoff){if(now()<waitUntil)return 1;phase=Phase::Connect;return 1;}
  if(phase==Phase::Connect){if(drain){phase=Phase::Drain;return 1;}auto r=station.connect(station.context,config["wifi"]["ssid"],credential(config["wifi"]["credential_ref"]));if(r==-2)return retained();if(r<0){r=station.close(station.context);if(r==-2)return retained();if(r)return 1;return backoff("wifi_reconnect_backoff");}if(r)return 1;phase=boot[0]?Phase::Recover:Phase::Nonce;return 1;}
  if(phase==Phase::Nonce){uint8_t nonce[32];auto r=entropy.fill(entropy.context,nonce,sizeof(nonce));if(r==RISC_ENTROPY_RETAINED)return retained();if(r==RISC_ENTROPY_UNAVAILABLE||r==RISC_ENTROPY_BUSY)return 1;if(r)return block(Phase::ProtocolBlocked,"entropy_failed");for(unsigned i=0;i<32;++i)snprintf(boot+i*2,3,"%02x",nonce[i]);copy(status.boot_id,sizeof(status.boot_id),boot);phase=Phase::Recover;return 1;}
  if(phase==Phase::Recover&&networkOnly()){rebootRecovery=false;snapshotNeeded=inventoryNeeded=false;reason(Phase::Ready,"biomerte_network_ready");}
  if(phase==Phase::Recover&&journal.state["protocol_rejections"]["quarantined"]==true)phase=Phase::Ready;
  if(phase==Phase::Recover){if(journal.state["job"]["phase"]=="awaiting_acceptance")return jobStep();if(journal.state["pending"].size())return resume();auto job=journal.state["job"];if(!job.isNull()&&text(job["attempt_id"],128))return stopJob("reboot_or_reconnect_requires_reconciliation");if(snapshotNeeded&&text(journal.state["participant_id"],128))return snapshotStep();rebootRecovery=false;phase=Phase::Ready;}
  if(phase==Phase::Drain){if(net.token){auto r=net.close();if(r==-2)return retained();if(r)return 1;}if(journal.state["pending"].size()){phase=Phase::Recover;return 1;}if(!journal.state["job"].isNull())return stopJob("owner_shutdown");auto r=station.close(station.context);if(r==-2)return retained();if(r)return 1;phase=Phase::Stopped;return 0;}
  if(phase==Phase::Stopped)return 0;
  if(phase!=Phase::Ready)return -1;
  if(drain){phase=Phase::Drain;return 1;}
  if(networkOnly()){
   // Native-only boards still reconnect through the same station lifecycle.
   // No participant/session/role requests are created without legacy authority.
   const int r=station.poll?station.poll(station.context):0;
   if(r==-2)return retained();
   if(r){reason(Phase::Connect,"biomerte_wifi_reconnect");return 1;}
   reason(Phase::Ready,"biomerte_network_ready");return 1;
  }
  if(serviceBlocked||now()<serviceRetryAt){
   // Relay requests have separate saved custody. A successful relay request
   // must not close the participant circuit or clear its diagnostic.
   if(int r=relayStep())return r;
   if(hasMode(configuration(),"reconciler")||hasMode(configuration(),"continuity"))
    for(unsigned k=0;k<bindings().size();++k){unsigned i=(fairness+k)%bindings().size();auto b=bindingAt(i);if(roleReady(cadence[i].timeout+2000)&&!bindingDisabled[i]&&cadence[i].required&&cadence[i].ready(now())&&bindingAllowed(configuration(),b)){bindingIndex=i;fairness=(i+1)%bindings().size();return bindingStep(false);}}
   return 1;
  }
  serviceRetryAt=0;
  // A terminal participant rejection must not suspend the independent relay.
  // Keep all remaining custody intact; only the rejected request is retired.
  if(journal.state["protocol_rejections"]["quarantined"]==true){
   if(int r=relayStep())return r;
   for(unsigned k=0;k<bindings().size();++k){unsigned i=(fairness+k)%bindings().size();auto b=bindingAt(i);if(roleReady(cadence[i].timeout+2000)&&!bindingDisabled[i]&&cadence[i].required&&cadence[i].ready(now())&&(b["capability"]=="scheduler.drive"||b["capability"]=="service.reconcile")){bindingIndex=i;fairness=(i+1)%bindings().size();return bindingStep(false);}}
   return 1;
  }
  if(journal.state["pending"].size()){if(journal.state["job"]["phase"]=="awaiting_acceptance")return jobStep();return resume();}
  if(!text(journal.state["participant_id"],128)){auto a=make(Action::Enroll,"participant","enroll");a["bootstrap_credential"]=journal.state["bootstrap"];a["identity_binding"]["credential_sha256"]=journal.state["credential_sha256"];a["identity_binding"]["installation_id"]=journal.state["installation_id"];a["display_name"]="ESP32-S3 infrastructure";a["class"]="embedded";a["adapter_kind"]="esp32s3-infrastructure/1";return send(true);}
  if(snapshotNeeded&&(snapshotStage<2||sessionId[0]))return snapshotStep();
  if(!sessionId[0]){auto a=make(Action::Open,"participant","open_session");a["participant_id"]=journal.state["participant_id"];a["boot_id"]=boot;a["adapter_protocols"].to<JsonArray>().add("1.0");a["adapter_version"]="infra.node/1";a["contact_interval_ms"]=config["service"]["contact_interval_ms"];a["journal_summary"]["unresolved"].to<JsonArray>();a["embedded_profile"]="esp32s3-infrastructure/1";a["response_bytes"]=32768;roleRequest(a);return send(false);}
  if(int r=roleStep())return r;
  if(!journal.state["rotation"].isNull()&&journal.state["job"].isNull())return rotationStep();
  if(!automaticRole()&&text(journal.state["configuration_desired_id"],128)&&net.wall(now())*1000>=journal.state["configuration_expires_at"].as<uint64_t>()&&bindings().size()){journal.state["configuration"]["bindings"].to<JsonArray>();journal.state["configuration"]["enabled_providers"].to<JsonArray>();configureCadence();inventoryNeeded=true;return persist(Phase::Ready);}
  auto job=journal.state["job"];
  if(!job.isNull()&&job["phase"]=="running"&&now()>=leaseUntil)return stopJob("grant_expired");
  if(now()>=nextSync)return sync();
  // A claimed physical job has a finite lease. Dispatch its ready transitions
  // ahead of maintenance polling. A timed local batch yields while it runs.
  const bool physicalJob=!job.isNull()&&hardwareCapability(job["spec"]["capability"]["capability_id"]|"");
  if(physicalJob){
   if(job["phase"]!="hardware_wait")return jobStep();
   int r=jobStep();if(phase!=Phase::Ready||job["phase"]!="hardware_wait")return r;
  }
  const bool ready=capacity();if(ready!=lastCapacity){lastCapacity=ready;inventoryNeeded=true;}if(!ready)copy(status.reason,sizeof(status.reason),"low_water_optional_admission_blocked");
  if(!relayYield){int r=relayStep();if(r)return r;}relayYield=false;
  for(unsigned k=0;k<bindings().size();++k){unsigned i=(fairness+k)%bindings().size();if(roleReady(cadence[i].timeout+2000)&&!bindingDisabled[i]&&cadence[i].required&&cadence[i].ready(now())){bindingIndex=i;fairness=(i+1)%bindings().size();return bindingStep(job["phase"]=="running"&&job["spec"]["inputs"]["binding_id"]==bindingAt(i)["binding_id"]);}}
  if(!job.isNull()&&!physicalJob&&(cameraJob()||job["phase"]!="running"||now()+15000>=leaseUntil))return jobStep();
  if(!job.isNull()&&job["phase"]=="running"){for(unsigned i=0;i<bindings().size();++i)if(bindingAt(i)["binding_id"]==job["spec"]["inputs"]["binding_id"]&&cadence[i].ready(now()))return jobStep();}
  if((inventoryNeeded||now()>=nextInventory)&&now()>=inventoryRetryAt)return inventoryStep();
  if(ready&&poolsEstablished&&!inventoryNeeded&&job.isNull()&&camera&&now()>=cameraOfferAt){int r=cameraInventory();if(r)return r;}
  for(unsigned priority=0;priority<2;++priority)for(unsigned k=0;k<bindings().size();++k){unsigned i=(fairness+k)%bindings().size();auto b=bindingAt(i);if(!roleReady(cadence[i].timeout+2000)||bindingDisabled[i]||b["required"].as<bool>()!=(priority==0)||!cadence[i].ready(now())||(priority&&(!capacity()||now()+cadence[i].timeout+5000>=nextSync)))continue;bindingIndex=i;fairness=(i+1)%bindings().size();return bindingStep(false);}
  return 1;
 }
 int sync(){auto a=make(Action::Sync,"participant","sync");a["session_id"]=sessionId;a["generation"]=sessionGeneration;char c[24];snprintf(c,sizeof(c),"%llu",static_cast<unsigned long long>(cursor));a["cursor"]=c;a["items"].to<JsonArray>();a["requested_work"]=!inventoryNeeded&&capacity()&&canReceiveWork()&&journal.state["job"].isNull()?1:0;roleRequest(a);return send(false);}
 int setupStep();bool acceptSetup();
 bool bindingMatches(unsigned)const;bool localPlan(JsonObjectConst)const;int snapshotStep();int control(JsonObjectConst);int inventoryStep();int jobStep();int bindingStep(bool job);int received();int result(JsonObjectConst data);int probeResult();int applySync(JsonObjectConst data);int rotationStep();
 void dispose(){if(phase!=Phase::Stopped&&phase!=Phase::Cold)return;releaseFrame();portal.dispose();net.dispose();journal.dispose();config.clear();request.clear();response.clear();if(encoded){volatile char* p=encoded;for(unsigned i=0;i<16385;++i)p[i]=0;std::free(encoded);encoded=nullptr;}}
};
}


#include "Allocation.h"
