#include "Node.h"
#include "Digest.h"
#include "HardwareStep.h"
#include "RelayWire.h"
#include "../../lib/RemoteFiles/vendor/tinydtls_sha2/sha2.h"
namespace Infra {
static const char* const poolNames[]={"tls","job","pending","bindings","internal","psram"};
static const char* const poolUnits[]={"transactions","jobs","records","bindings","bytes","bytes"};
static void hashBytes(const char* data,size_t size,char out[65]){dtls_sha256_data(reinterpret_cast<const uint8_t*>(data),size,out);}
static uint64_t grantDeadline(Node& n,JsonObjectConst g){const uint64_t wall=n.net.wall(n.now())*1000,expiry=g["expires_at"].as<uint64_t>();if(!wall||expiry<=wall)return n.now();uint64_t remaining=expiry-wall;const uint64_t ttl=g["lease_ms"]|120000ULL;if(remaining>ttl)remaining=ttl;return leaseDeadline(n.now(),static_cast<unsigned>(remaining),n.now()-n.net.started,2000);}
int Node::rotationStep(){
 auto r=journal.state["rotation"].as<JsonObject>();if(!keys(r,{"phase","new_credential_ref","credential_sha256"})||!text(r["new_credential_ref"],128)||!digest(r["credential_sha256"]))return block(Phase::AuthBlocked,"rotation_record_invalid");
 const char* token=credential(r["new_credential_ref"]);char hash[65];hashBytes(token,strlen(token),hash);if(!token[0]||r["credential_sha256"]!=hash||r["new_credential_ref"]==config["service"]["credential_ref"])return block(Phase::AuthBlocked,"rotation_secret_digest_mismatch");
 const char* operation;Action act;if(r["phase"]=="staged"){operation="rotation_prepare";act=Action::RotationPrepare;}else if(r["phase"]=="prepared"){operation="rotation_activate";act=Action::RotationActivate;}else if(r["phase"]=="activated"){operation="rotation_confirm";act=Action::RotationConfirm;}else return block(Phase::AuthBlocked,"rotation_phase_invalid");
 auto a=make(act,"participant",operation);a["participant_id"]=journal.state["participant_id"];a["credential_sha256"]=r["credential_sha256"];if(act==Action::RotationPrepare){a["session_id"]=sessionId;a["generation"]=sessionGeneration;}return send(true);
}
int Node::cameraInventory(){
 const auto pin=config["service"]["camera"]["provider"].as<JsonObjectConst>();
 if(pin.isNull()){cameraOfferAt=now()+600000;return 0;}
 if(!cameraReady && now()>=cameraProbeAt){
  cameraReady=camera->jpeg(nullptr,CameraMax)>0;
  if(!cameraReady)cameraProbeAt=now()+600000;
 }
 if(!cameraReady){cameraOfferAt=cameraProbeAt;return 0;}
 auto a=make(Action::CameraInventory,"participant","inventory");
 session(a);a["pools"].to<JsonArray>();
 auto item=a["offers"].to<JsonArray>().add<JsonObject>();
 item["provider_digest"]=pin["definition_digest"];item["package_digest"]=pin["package_digest"];
 auto o=item["offer"].to<JsonObject>();char id[200];
 snprintf(id,sizeof(id),"%s:%s@%u:camera",journal.state["participant_id"]|"",pin["provider_id"]|"",pin["revision"].as<unsigned>());
 o["offer_id"]=id;o["provider_id"]=pin["provider_id"];o["provider_revision"]=pin["revision"];
 o["local_instance_id"]="camera";o["offer_generation"]=sessionGeneration;
 o["installed_state"]="active";o["observed_health"]="healthy";
 o["probe_evidence"]["bootstrap"]="jpeg_frame_verified";o["valid_until"]=net.wall(now())*1000+120000;
 for(const char* name:poolNames){char key[160];snprintf(key,sizeof(key),"%s:%s",journal.state["participant_id"]|"",name);o["pool_bindings"][name]=key;}
 cameraOfferAt=now()+60000;return send(false);
}
int Node::capture(){
 if(!cameraReady||!camera||!capacity())return stopJob("camera_unavailable");
 if(config["service"]["camera"]["contract"]["api_version"]==2){
  auto api=frameApi();
  auto input=journal.state["job"]["spec"]["inputs"].as<JsonObjectConst>();
  if(!api||!dimensions(input))return stopJob("unsupported_camera_request");
  if(!frame.bytes){
   if(!api->capture(input["width"]|0,input["height"]|0,&frame))return stopJob("camera_resolution_or_capture_failed");
   hashBytes(reinterpret_cast<const char*>(frame.bytes),frame.length,frameHash);
  }
  auto a=make(Action::CameraBegin,"artifact","upload_begin");
  a["sha256"]=frameHash;a["size_bytes"]=frame.length;a["media_type"]="image/jpeg";
  a["scope"]["participant_ids"].to<JsonArray>().add(journal.state["participant_id"]);
  return send(false);
 }
 auto* frame=static_cast<uint8_t*>(std::malloc(CameraMax));
 if(!frame)return stopJob("camera_memory_unavailable");
 const int32_t bytes=camera->jpeg(frame,CameraMax);
 if(bytes<=0||bytes>int32_t(CameraMax)){
  std::free(frame);cameraReady=false;cameraOfferAt=cameraProbeAt=now()+60000;
  return stopJob("camera_capture_failed");
 }
 response.clear();response["media_type"]="image/jpeg";response["width"]=160;response["height"]=120;
 response["bytes"]=bytes;auto chunks=response["base64_chunks"].to<JsonArray>();
 // Non-final chunks are multiples of three bytes so encoded chunks concatenate.
 char encodedChunk[1025];
 for(int32_t offset=0;offset<bytes;offset+=768){
  const size_t length=bytes-offset>768?768:bytes-offset;
  relayBase64(frame+offset,length,encodedChunk);chunks.add(encodedChunk);
 }
 std::free(frame);
 if(response.overflowed())return stopJob("camera_encoding_failed");
 return result(response.as<JsonObjectConst>());
}
int Node::frameResult(JsonObjectConst d){
 if(!frame.bytes||d["sha256"]!=frameHash||d["size_bytes"]!=frame.length)return stopJob("camera_artifact_mismatch");
 if(action==Action::CameraBegin){
  if(!copy(frameArtifact,sizeof(frameArtifact),d["id"]|"")||strncmp(frameArtifact,"artifact_",9)||strlen(frameArtifact+9)!=64)return stopJob("camera_artifact_id_invalid");
  for(const char* ch=frameArtifact+9;*ch;++ch)if(!((*ch>='0'&&*ch<='9')||(*ch>='a'&&*ch<='f')))return stopJob("camera_artifact_id_invalid");
  if(d["state"]!="verified"){
   auto service=config["service"];
   const char* base=service["url"]|"";
   const char* slash=base;
   if(strncmp(base,"https://",8))return stopJob("camera_upload_origin_invalid");
   slash+=8;while(*slash&&*slash!='/')++slash;
   char url[2304];
   if(!slash||snprintf(url,sizeof(url),"%.*s/v1/artifacts/%s/bytes",int(slash-base),base,frameArtifact)>=int(sizeof(url)))return stopJob("camera_upload_origin_invalid");
   if(!frameApi()->upload(url,credential(service["credential_ref"]|""),credential(service["site_credential_ref"]|""),&frame))return stopJob("camera_artifact_transfer_failed");
   auto a=make(Action::CameraFinalize,"artifact","upload_finalize");a["artifact_id"]=frameArtifact;a["upload_identity"]=frameArtifact;return send(false);
  }
 }
 if(d["state"]!="verified"||d["id"]!=frameArtifact)return stopJob("camera_artifact_unverified");
 const auto bytes=frame.length;const auto width=frame.width,height=frame.height;releaseFrame();
 response.clear();response["media_type"]="image/jpeg";response["width"]=width;response["height"]=height;
 response["bytes"]=bytes;response["sha256"]=frameHash;response["artifact_id"]=frameArtifact;
 return result(response.as<JsonObjectConst>());
}
int Node::inventoryStep(){
 inventoryNeeded=true;auto a=make(Action::Inventory,"participant","inventory");session(a);auto pools=a["pools"].to<JsonArray>();
 uint64_t amounts[]={1,capacity()?1ULL:0ULL,8,8,memory.internal_free,memory.psram_free};
 for(unsigned i=0;i<6;++i){auto p=pools.add<JsonObject>();char id[160],physical[160];snprintf(id,sizeof(id),"%s:%s",journal.state["participant_id"]|"",poolNames[i]);snprintf(physical,sizeof(physical),"%s:%s",journal.state["installation_id"]|"",poolNames[i]);p["pool_id"]=id;p["physical_identity"]=physical;p["resource_kind"]="stock";p["unit"]=poolUnits[i];p["allocatable_limit"]=amounts[i];p["external_usage"]=0;p["accounting_basis"]="external_only";p["inventory_revision"]=now();p["reservation_watermark"]=0;p["valid_until"]=net.wall(now())*1000+120000;}
 auto offers=a["offers"].to<JsonArray>();if(poolsEstablished)for(unsigned pi=inventoryBatch*4;pi<legacyProviderCount()&&pi<(inventoryBatch+1)*4;++pi){auto pin=legacyProviderAt(pi);
  auto item=offers.add<JsonObject>();item["provider_digest"]=pin["definition_digest"];item["package_digest"]=pin["package_digest"];auto o=item["offer"].to<JsonObject>();char id[200];snprintf(id,sizeof(id),"%s:%s@%u:infra",journal.state["participant_id"]|"",pin["provider_id"]|"",pin["revision"].as<unsigned>());o["offer_id"]=id;o["provider_id"]=pin["provider_id"];o["provider_revision"]=pin["revision"];o["local_instance_id"]="infra";o["offer_generation"]=sessionGeneration;o["installed_state"]="active";bool physical=hardwareCapability(pin["capability_id"]|"");bool enabled=physical&&hardwareReady();for(auto b:bindings())enabled|=bindingAllowed(configuration(),b)&&b["capability"]==pin["capability_id"];o["observed_health"]=capacity()&&(physical||roleReady(32000))&&enabled?"healthy":"capacity_blocked";o["probe_evidence"]["bootstrap"]="dependencies_storage_and_policy_verified";o["probe_evidence"]["mode"]=agentMode(configuration());o["probe_evidence"]["active_modes"]=configuration()["active_modes"];o["probe_evidence"]["hardware_qualification"]="pending";roleOffer(o,pin["capability_id"]|"");o["valid_until"]=net.wall(now())*1000+120000;for(const char* name:poolNames){char key[160];snprintf(key,sizeof(key),"%s:%s",journal.state["participant_id"]|"",name);o["pool_bindings"][name]=key;}
 }
 return send(false);
}
bool Node::bindingMatches(unsigned i)const{auto b=bindingAt(i);auto s=journal.state["job"]["spec"];return bindingAllowed(configuration(),b)&&b["binding_id"]==s["inputs"]["binding_id"]&&b["revision"]==s["inputs"]["binding_revision"]&&b["capability"]==s["capability"]["capability_id"]&&b["operation"]==s["operation"]&&b["effect_class"]==s["recovery_policy"]["effect_class"]&&!bindingDisabled[i];}
bool Node::localPlan(JsonObjectConst p)const{if(externalHardware&&hardwareCapability(p["capability"]["capability_id"]|""))return false;auto pin=provider(p["capability"]["capability_id"]|"");if(pin.isNull()||p["participant_id"]!=journal.state["participant_id"]||p["session_id"]!=sessionId||p["provider_digest"]!=pin["definition_digest"]||p["dependencies"].size()||p["resources"].size()>8)return false;
 for(auto r:p["resources"].as<JsonArrayConst>()){const char* id=r["pool_id"]|"";bool found=false;uint64_t limits[]={1,1,8,8,memory.internal_free,memory.psram_free};for(unsigned i=0;i<6;++i){char name[160];snprintf(name,sizeof(name),"%s:%s",journal.state["participant_id"]|"",poolNames[i]);if(!strcmp(name,id)&&integer(r["amount"],0,limits[i]))found=true;}if(!found)return false;}return capacity();}
int Node::bindingStep(bool job){
 if(!roleReady(cadence[bindingIndex].timeout+2000)){phase=Phase::Ready;return job?stopJob("role_assignment_not_active"):1;}
 auto b=bindingAt(bindingIndex);if(job&&!bindingMatches(bindingIndex))return stopJob("binding_revision_changed");if(!bindingAllowed(configuration(),b)){phase=Phase::Ready;return job?stopJob("mode_binding_disabled"):1;}if(b.isNull())return block(Phase::ProtocolBlocked,"binding_not_found");
 if(net.wall(now())&&net.wall(now())*1000>=b["expires_at_ms"].as<uint64_t>()){bindingDisabled[bindingIndex]=true;return job?stopJob("binding_expired"):1;}
 if(job&&(now()+cadence[bindingIndex].timeout+1000>=leaseUntil))return stopJob("insufficient_grant_budget");
 externalJob=job;cadence[bindingIndex].start(now());
 if(b["capability"]=="scheduler.drive"||b["capability"]=="service.reconcile"){
  action=Action::Maintain;request.clear();request["protocol_version"]="maintenance/1";request["operation"]="wake";char op[128];id(op,sizeof(op));request["operation_id"]=op;request["binding_id"]=b["binding_id"];auto a=request["arguments"].to<JsonObject>();a["max_items"]=b["max_items"];a["max_elapsed_ms"]=b["max_elapsed_ms"];if(cursors[bindingIndex][0])a["cursor"]=cursors[bindingIndex];return send(false);
 }
 action=Action::Probe;request.clear();return send(false);
}
int Node::jobStep(){
 auto j=journal.state["job"].as<JsonObject>();if(j.isNull())return 1;
 if(externalHardware&&hardwareCapability(j["spec"]["capability"]["capability_id"]|"")&&j["phase"]!="awaiting_acceptance")return stopJob("physical_provider_moved_to_biomerte");
 if(!hardwareCapability(j["spec"]["capability"]["capability_id"]|"")&&!cameraJob()&&!roleReady(32000)&&j["phase"]!="awaiting_acceptance")return stopJob("role_handoff_or_lease_expired");
 if(j["phase"]=="offered"){
  auto s=j["spec"];auto a=make(Action::Plan,"resolve","plan");a["capability"]=s["capability"];a["requested_operation"]=s["operation"];a["inputs"]=s["inputs"];a["target_policy"]=s["target_policy"];a["resource_request"].set(s["resource_request"].isNull()?JsonObjectConst():s["resource_request"].as<JsonObjectConst>());if(a["resource_request"].isNull())a.remove("resource_request");a["budget"]=8;return send(false);
 }
 if(j["phase"]=="prepared"||j["phase"]=="prepared_dependency"){
  if(j["boot_id"]!=boot||rebootRecovery)return stopJob("old_prepare_cannot_start");auto a=make(Action::Prepare,"execution","prepare_report");session(a);a["group_id"]=j["group_id"];a["confirmation"]="prepared";a["evidence"]["journal_sequence"]=journal.seq;return send(true);
 }
 if(j["phase"]=="awaiting_dependency_start")return now()>=leaseUntil?stopJob("dependency_prepare_expired"):1;
 if(hardwareCapability(j["spec"]["capability"]["capability_id"]|"")&&(j["phase"]=="running"||j["phase"]=="hardware_intent"||j["phase"]=="hardware_armed"||j["phase"]=="hardware_wait"||j["phase"]=="hardware_done"||j["phase"]=="hardware_result"))return hardwareStep();
 if(j["phase"]=="running"){
  if(j["boot_id"]!=boot||rebootRecovery)return stopJob("old_grant_cannot_start");
  if(now()+15000>=leaseUntil){if(text(j["binding_id"],128)){auto a=make(Action::BindingRenew,"execution","binding_report");a["binding_id"]=j["binding_id"];a["generation"]=j["generation"];a["kind"]="renew";return send(false);}auto a=make(Action::Renew,"execution","renew");attempt(a);a["lease_ms"]=120000;return send(false);}
  if(cameraJob())return capture();
  const char* binding=j["spec"]["inputs"]["binding_id"]|"";for(unsigned i=0;i<bindings().size();++i)if(bindingAt(i)["binding_id"]==binding){bindingIndex=i;if(!bindingMatches(i))return stopJob("binding_revision_changed");if(cadence[i].ready(now()))return bindingStep(true);return 1;}return stopJob("binding_revoked");
 }
 if(j["phase"]=="awaiting_acceptance"){
  if(now()<waitUntil)return 1;auto a=make(Action::Review,"assignment","get");a["assignment_id"]=j["assignment_id"];return send(false);
 }
 return stopJob("unknown_job_phase");
}
int Node::snapshotStep(){
 auto a=make(Action::Snapshot,"participant","snapshot");a["participant_id"]=journal.state["participant_id"];a["kind"]=snapshotStage==2?"desired":snapshotStage==1?"execution_binding":"attempt";if(snapshotAfter[0])a["after"]=snapshotAfter;return send(false);
}
int Node::control(JsonObjectConst c){
 auto d=c["data"];const char* kind=c["kind"]|"";
 if(!integer(c["seq"],1,9007199254740991ULL))return block(Phase::ProtocolBlocked,"control_sequence_invalid");
 if(c["seq"].as<uint64_t>()<=cursor)return 0;
 if(c["reference"].is<JsonObjectConst>()){
  if(!integer(c["reference"]["size_bytes"],1,24576)||!digest(c["reference"]["sha256"]))return block(Phase::CapacityBlocked,"control_reference_exceeds_profile");
  copy(controlHash,sizeof(controlHash),c["reference"]["sha256"]);controlSequence=c["seq"];auto a=make(Action::Control,"participant","control_value");a["session_id"]=sessionId;a["generation"]=sessionGeneration;a["control_id"]=c["reference"]["control_id"];return send(false);
 }
 if(!strcmp(kind,"prepare")&&d["binding_ids"].size()){
  if(journal.state["job"]["group_id"]==d["group_id"]){cursor=c["seq"];return 0;}
  auto candidate=d["bindings"][0];
  const bool photo=cameraSpec(candidate)&&cameraReady&&candidate["operation"]=="capture"&&
   dimensions(candidate["inputs"].as<JsonObjectConst>())&&candidate["capability"]["contract_digest"]==config["service"]["camera"]["contract"]["contract_digest"];
  if((cameraSpec(candidate)?!photo:!roleReady(32000))||!journal.state["job"].isNull()||d["binding_ids"].size()!=1||d["bindings"].size()!=1||!localPlan(d["bindings"][0])){cursor=c["seq"];auto a=make(Action::RejectPrepare,"execution","prepare_report");session(a);a["group_id"]=d["group_id"];a["confirmation"]="rejected";a["evidence"]["reason"]="dependency_capacity_or_pin_mismatch";return send(true);}
  leaseUntil=grantDeadline(*this,d);auto plan=d["bindings"][0];auto j=journal.state["job"].to<JsonObject>();j["phase"]="prepared_dependency";j["boot_id"]=boot;j["binding_id"]=d["binding_ids"][0];j["attempt_id"]=d["attempt_id"];j["group_id"]=d["group_id"];j["generation"]=d["generation"];j["spec"]["capability"]=plan["capability"];j["spec"]["operation"]=plan["operation"];j["spec"]["mode"]="job";j["spec"]["inputs"]=plan["inputs"];for(auto b:bindings())if(b["binding_id"]==plan["inputs"]["binding_id"])j["spec"]["recovery_policy"]["effect_class"]=b["effect_class"];
  if(photo)j["spec"]["recovery_policy"]["effect_class"]="repeatable_compute";
  bool valid=photo;for(unsigned i=0;i<bindings().size();++i)valid|=bindingMatches(i);if(!valid)return stopJob("dependency_binding_not_admitted");cursor=c["seq"];return persist(Phase::Ready);
 }
 if(!strcmp(kind,"dependency_start")){
  auto j=journal.state["job"];auto g=d["grant"];if(j["binding_id"]!=g["binding_id"]||j["boot_id"]!=boot||rebootRecovery){cursor=c["seq"];snapshotNeeded=true;snapshotStage=1;snapshotAfter[0]=0;return snapshotStep();}
  auto pin=provider(d["spec"]["capability"]["capability_id"]|"");char hash[65],specHash[65];canonicalDigest(d["spec"]["inputs"],hash);canonicalDigest(d["spec"],specHash);
  if(g["provider_digest"]!=pin["definition_digest"]||g["input_digest"]!=hash||g["spec_digest"]!=specHash||g["session_id"]!=sessionId||g["generation"]!=j["generation"]||g["artifact_ids"].size()||!integer(g["lease_ms"],1000,120000))return stopJob("dependency_grant_mismatch");
  j["spec"]=d["spec"];j["grant"]=g;j["phase"]="running";leaseUntil=grantDeadline(*this,g);cursor=c["seq"];return persist(Phase::Ready);
 }
 if(!strcmp(kind,"dependency_stop")){cursor=c["seq"];if(journal.state["job"]["binding_id"]==d["binding_id"])return stopJob("dependency_cancelled");snapshotNeeded=true;snapshotStage=1;snapshotAfter[0]=0;return snapshotStep();}
 if(!strcmp(kind,"stop")||!strcmp(kind,"abort")||!strcmp(kind,"reconcile")){
  cursor=c["seq"];if(journal.state["job"]["attempt_id"]==d["attempt_id"])return stopJob("cancellation_or_reconciliation_observed");
  snapshotNeeded=true;snapshotStage=0;snapshotAfter[0]=0;return snapshotStep();
 }
 if(!strcmp(kind,"lifecycle")){if(d["lifecycle"]!="enabled")drain=true;}
 else if(!strcmp(kind,"desired")){cursor=c["seq"];auto a=make(Action::Desired,"desired","get");a["desired_id"]=d["desired_id"];return send(false);}
 else if(!strcmp(kind,"start")){
  if(journal.state["job"]["attempt_id"]!=d["grant"]["attempt_id"]){cursor=c["seq"];snapshotNeeded=true;snapshotStage=0;snapshotAfter[0]=0;return snapshotStep();}
 }else if(strcmp(kind,"prepare")&&strcmp(kind,"dependency_hold"))return block(Phase::ProtocolBlocked,"unsupported_control");
 cursor=c["seq"];return 0;
}
int Node::applySync(JsonObjectConst data){
 if(data["generation"]!=sessionGeneration||!data["controls"].is<JsonArrayConst>()||data["controls"].size()>4||data["work_offers"].size()>1)return block(Phase::ProtocolBlocked,"sync_contract_bound");
 if(text(data["target_epoch"],128)&&journal.state["target_epoch"]!=data["target_epoch"]){status.gaps++;roleLeaseUntil=0;journal.state.remove("allocation");snapshotNeeded=true;snapshotStage=0;snapshotAfter[0]=0;rebootRecovery=true;return persist(Phase::Recover);}
 if(!roleGrant(data["role_assignment"]))return block(Phase::ProtocolBlocked,"role_assignment_invalid");
 if(roleGrantDirty){roleGrantDirty=false;nextSync=0;return persist(Phase::Ready);}
 nextSync=data["coverage"]["complete"]==true?now()+config["service"]["contact_interval_ms"].as<unsigned>():now();status.last_sync_ms=now();
 for(auto c:data["controls"].as<JsonArrayConst>()){int r=control(c);if(r){nextSync=now();return r;}}
 if(!drain&&capacity()&&journal.state["job"].isNull()&&data["work_offers"].size()&&
    (cameraSpec(data["work_offers"][0])?cameraReady:workReady())){
  auto offer=data["work_offers"][0];if(!copy(assignmentId,sizeof(assignmentId),offer["assignment_id"]))return block(Phase::ProtocolBlocked,"assignment_identity_bound");auto a=make(Action::Assignment,"assignment","get");a["assignment_id"]=assignmentId;return send(false);
 }
 phase=Phase::Ready;return 1;
}
int Node::result(JsonObjectConst output){
 auto j=journal.state["job"];bool dependency=text(j["binding_id"],128);auto a=make(dependency?Action::BindingResult:Action::Result,"execution",dependency?"binding_report":"result");if(dependency){a["binding_id"]=j["binding_id"];a["generation"]=j["generation"];a["kind"]="result";}else attempt(a);auto c=a["candidate"].to<JsonObject>();char candidate[128];id(candidate,sizeof(candidate));c["candidate_id"]=candidate;
 for(const char* k:{"spec_digest","provider_digest","input_digest"})c[k]=j["grant"][k];c["output"]=output;c["evidence"]["quiescent"]=true;c["evidence"]["executor_identity"]=boot;c["evidence"]["observer"]=journal.state["participant_id"];c["evidence"]["boot_id"]=boot;c["evidence"]["observed_at_ms"]=net.wall(now())*1000;c["evidence"]["monotonic_ms"]=now();auto refs=c["artifacts"].to<JsonArray>();if(cameraJob()&&output["artifact_id"].is<const char*>()){auto r=refs.add<JsonObject>();r["artifact_id"]=output["artifact_id"];r["sha256"]=output["sha256"];r["size_bytes"]=output["bytes"];}return send(true);
}
int Node::probeResult(){
 auto b=bindingAt(bindingIndex);const char* bid=b["binding_id"];bool unchanged=!net.outcome&&net.info.status_code==304;
 bool good=!net.outcome&&(unchanged||(net.info.status_code>=b["expected_status_min"].as<int>()&&net.info.status_code<=b["expected_status_max"].as<int>()));
 response.clear();if(good&&!unchanged){if(!parse(response,net.body,net.size))good=false;else if(response.size()>b["collection_bound"].as<unsigned>())good=false;else if(text(b["semantic_field"],64)&&response[b["semantic_field"]|""]!=b["semantic_value"])good=false;}
 // Keep the parsed source in response until a bounded projection is copied.
 request.clear();auto out=request.to<JsonObject>();out["binding_id"]=bid;out["binding_revision"]=b["revision"];out["healthy"]=good;out["unchanged"]=unchanged;out["http_status"]=net.info.status_code;out["transport_outcome"]=net.outcome;out["vantage_point"]=journal.state["participant_id"];out["observed_at_ms"]=net.wall(now())*1000;out["monotonic_ms"]=now();out["freshness_ms"]=b["cadence_ms"];out["coverage"]="latest_state";out["lossless"]=false;out["gap_count"]=status.gaps;
 if(good&&!unchanged){auto projected=out["value"].to<JsonObject>();for(auto f:b["projection"].as<JsonArrayConst>()){if(!response[f.as<const char*>()].isNull())projected[f.as<const char*>()]=response[f.as<const char*>()];}if(measureJson(projected)>1800)return block(Phase::CapacityBlocked,"projection_exceeds_result_bound");}
 char digestValue[65];hashBytes(net.body,net.size,digestValue);out["source_digest"]=unchanged?(journal.state["checkpoints"][bid]["digest"]|""):digestValue;
 if(good&&!externalJob&&(unchanged||journal.state["checkpoints"][bid]["digest"]==digestValue)&&integer(journal.state["checkpoints"][bid]["sequence"],1,9007199254740991ULL)){
  auto a=make(Action::Heartbeat,"observation","heartbeat");char source[200];snprintf(source,sizeof(source),"%s:%s",journal.state["participant_id"]|"",bid);a["source_id"]=source;a["source_generation"]=b["revision"];a["sequence"]=journal.state["checkpoints"][bid]["sequence"];a["measured_at"]=net.wall(now())*1000;a["healthy"]=true;return send(false);
 }
 response.set(request); // freeze output before rebuilding canonical envelope
 if(externalJob){auto r=result(response.as<JsonObjectConst>());if(r<0)return r;auto p=journal.state["pending"][0];p["binding_id"]=bid;if(good&&!unchanged){auto cp=p["checkpoint"].to<JsonObject>();cp["etag"]=net.info.etag;cp["last_modified"]=net.info.last_modified;cp["digest"]=digestValue;}return r;}
 auto a=make(Action::Observe,"observation","publish");char source[200];snprintf(source,sizeof(source),"%s:%s",journal.state["participant_id"]|"",bid);a["source_id"]=source;a["source_generation"]=b["revision"];auto obs=a["observations"].to<JsonArray>().add<JsonObject>();
 // An initial image can reuse an enrolled participant while losing its local
 // observation checkpoint. Start a new empty checkpoint at verified wall time,
 // not sequence 1, so it cannot collide with the previous installation's sample.
 const uint64_t accepted=journal.state["checkpoints"][bid]["sequence"]|0ULL;
 obs["sequence"]=accepted?accepted+1:net.wall(now())*1000;obs["measured_at"]=net.wall(now())*1000;obs["clock_quality"]="sntp_sample_tls_verified";obs["unit"]="latest_state";obs["data"]=response.as<JsonObjectConst>();auto r=send(true);if(r<0)return r;auto p=journal.state["pending"][0];p["binding_id"]=bid;auto cp=p["checkpoint"].to<JsonObject>();cp.set(journal.state["checkpoints"][bid]);cp["sequence"]=obs["sequence"];if(good&&!unchanged){cp["etag"]=net.info.etag;cp["last_modified"]=net.info.last_modified;cp["digest"]=digestValue;}return r;
}
int Node::rejectSavedRequest(){
 auto p=journal.state["pending"][0];
 // Never retire ambiguous custody, a different operation, or a read response.
 if(!durable||response["mutation_outcome"]!="not_applied"||!text(request["operation_id"],128)||response["operation_id"]!=request["operation_id"]||p["request"]["operation_id"]!=request["operation_id"])return block(Phase::ProtocolBlocked,"rejection_custody_unconfirmed");
 auto report=journal.state["protocol_rejections"].as<JsonObject>();if(report.isNull())report=journal.state["protocol_rejections"].to<JsonObject>();
 auto items=report["items"].as<JsonArray>();if(items.isNull())items=report["items"].to<JsonArray>();if(items.size()==8)items.remove(0);
 auto item=items.add<JsonObject>();item["action"]=static_cast<unsigned>(action);item["operation_id"]=request["operation_id"];item["code"]="INVALID_REQUEST";char hash[65];semanticDigest(request,hash);item["request_hash"]=hash;item["observed_at_ms"]=net.wall(now())*1000;
 report["count"]=(report["count"]|0ULL)+1;report["last_error"]="participant_INVALID_REQUEST";
 // Observation publishing has no execution custody. A fresh sample can recover
 // after a reset checkpoint. Other actions retain their job/rotation state for
 // operator reconciliation while relay and required maintenance keep running.
 report["quarantined"]=action!=Action::Observe;
 journal.state["pending"].as<JsonArray>().remove(0);durable=false;receiptChecked=false;relayHealthAt=0;relayYield=false;
 return persist(Phase::Ready);
}
int Node::received(){
 if(relayAction())return relayReceived();
 if(action==Action::CameraInventory){
  const bool accepted=!net.outcome&&net.info.status_code==200&&parse(response,net.body,net.size)&&
   response["protocol_version"]=="1.0"&&response["status"]=="completed"&&
   response["data"]["offers"].size()==1&&response["data"]["offers"][0]["offer_id"]==request["arguments"]["offers"][0]["offer"]["offer_id"];
  reason(Phase::Ready,accepted?"camera_offer_refreshed":"camera_offer_retry");return 1;
 }
 if(net.outcome){if(net.outcome==RISC_HTTP_TIMEOUT)status.timed_out++;if(net.info.sent_bytes)status.unknown++;if(action==Action::Probe)return probeResult();const auto result=backoff(net.info.sent_bytes?"outcome_unknown_same_identity":"network_failure");if(result==1)transportReason();return result;}
 if(action==Action::Probe){cadence[bindingIndex].lastCompleted=now();return probeResult();}
 if(net.info.status_code>=500||net.info.status_code==408||net.info.status_code==425||net.info.status_code==429)return serviceRetry("service_http_retry");
 if(net.info.status_code==401||net.info.status_code==403){if(action==Action::Maintain){bindingDisabled[bindingIndex]=true;phase=Phase::Ready;copy(status.reason,sizeof(status.reason),"binding_auth_blocked");return 1;}return block(Phase::AuthBlocked,"participant_auth_blocked");}
 if(!parse(response,net.body,net.size))return serviceRetry("service_response_unreadable");
 if(response["protocol_version"]!=(action==Action::Maintain?"maintenance/1":"1.0"))return block(Phase::ProtocolBlocked,"response_protocol_mismatch");
 if(!response["operation_id"].isNull()&&response["operation_id"]!=request["operation_id"])return block(Phase::ProtocolBlocked,"operation_receipt_identity_mismatch");
 auto d=response["data"].as<JsonObjectConst>();const char* code=response["code"]|"";bool missing=response["status"]=="rejected"&&!strcmp(code,"NOT_FOUND");
 if(response["status"]=="rejected"&&!((action==Action::PoolGet||action==Action::OfferGet)&&missing)){
  // A release's provider definitions may not yet exist in the catalog. This
  // read/replace inventory has no execution custody: retry without changing
  // pins or suspending independent relay/maintenance work. Admission stays off.
  if(missing&&!durable&&(action==Action::Inventory||action==Action::ProviderGet)){
   networkSucceeded();inventoryNeeded=true;inventoryRetryAt=now()+60000;
   reason(Phase::Ready,"inventory_provider_not_found_retry");return 1;
  }
  if((!strcmp(code,"PLAN_STALE")||!strcmp(code,"STALE_ATTEMPT")||!strcmp(code,"REVISION_CONFLICT"))&&(action==Action::Claim||action==Action::Prepare||action==Action::Renew||action==Action::BindingRenew||action==Action::RejectPrepare)&&response["mutation_outcome"]=="not_applied"){
   if(action==Action::Claim)journal.state["job"]=nullptr;rebootRecovery=true;snapshotNeeded=true;snapshotStage=0;snapshotAfter[0]=0;return finish(Phase::Recover);
  }
  if(!strcmp(code,"REVISION_CONFLICT")&&!durable&&(action==Action::Open||action==Action::Sync||action==Action::Inventory)&&response["mutation_outcome"]=="not_applied"){nextSync=0;return serviceRetry("allocation_conflict_retry");}
  if(!strcmp(code,"STALE_SESSION")){roleLeaseUntil=0;sessionId[0]=0;if(durable){if(response["mutation_outcome"]!="not_applied")return block(Phase::ProtocolBlocked,"stale_session_unknown_custody");return finish(Phase::Recover);}phase=Phase::Recover;return 1;}
  if(action==Action::Maintain&&!strcmp(code,"CURSOR_GAP")){cursors[bindingIndex][0]=0;status.gaps++;phase=Phase::Ready;return 1;}
  if(!strcmp(code,"REVISION_CONFLICT")&&(action==Action::PoolPut||action==Action::OfferPut)){return finish();}
  if(!strcmp(code,"INVALID_REQUEST")&&durable)return rejectSavedRequest();
  if(!strcmp(code,"BUSY")||!strcmp(code,"RATE_LIMITED"))return serviceRetry("service_retry_same_identity");
  return block(Phase::ProtocolBlocked,code[0]?code:"service_rejected");
 }
 if(!missing&&(response["status"]!="completed"&&response["status"]!="accepted"))return block(Phase::ProtocolBlocked,"unexpected_response_status");
 if(durable&&(!response["receipt"].is<JsonObjectConst>()||response["receipt"]["operation_id"]!=request["operation_id"]||!digest(response["receipt"]["request_hash"])))return block(Phase::ProtocolBlocked,"durable_receipt_missing_or_mismatched");
 if(durable){char expected[65];semanticDigest(request,expected);if(response["receipt"]["request_hash"]!=expected)return block(Phase::ProtocolBlocked,"receipt_semantic_hash_mismatch");}
 networkSucceeded();failures=0;if(action!=Action::Maintain){serviceFailures=0;serviceRetryAt=0;serviceError[0]=0;}status.completed++;
 switch(action){
 case Action::CameraBegin:case Action::CameraFinalize:return frameResult(d);
 case Action::RotationPrepare:if(d["credential_sha256"]!=journal.state["rotation"]["credential_sha256"]||d["state"]!="prepared")return block(Phase::AuthBlocked,"rotation_prepare_mismatch");journal.state["rotation"]["phase"]="prepared";return finish();
 case Action::RotationActivate:{auto r=journal.state["rotation"];if(d["phase"]!="activated"||d["credential_sha256"]!=r["credential_sha256"])return block(Phase::AuthBlocked,"rotation_activate_mismatch");journal.state["credentials"][config["service"]["credential_ref"]|""]=journal.state["credentials"][r["new_credential_ref"]|""];journal.state["credential_generation"]=d["credential_epoch"];r["phase"]="activated";sessionId[0]=0;return finish();}
 case Action::RotationConfirm:if(d["phase"]!="confirmed")return block(Phase::AuthBlocked,"rotation_confirmation_missing");journal.state["credentials"].remove(journal.state["rotation"]["new_credential_ref"]|"");journal.state.remove("rotation");return finish();
 case Action::ReceiptLookup:{
  if(d["receipt"].isNull()){receiptChecked=true;return resume();}
  const size_t size=measureJson(d["receipt"]);if(size>32768)return block(Phase::ProtocolBlocked,"receipt_exceeds_bound");serializeJson(d["receipt"],net.body,32769);net.size=size;auto p=journal.state["pending"][0];request.set(p["request"]);action=static_cast<Action>(p["action"].as<unsigned>());durable=true;return received();
 }
 case Action::Snapshot:{
  if(!text(d["target_epoch"],128)||!d["items"].is<JsonArrayConst>()||d["items"].size()>4||!d["coverage"]["complete"].is<bool>())return block(Phase::ProtocolBlocked,"snapshot_bound");
  if(journal.state["target_epoch"]!=d["target_epoch"]){journal.state["target_epoch"]=d["target_epoch"];roleLeaseUntil=0;journal.state.remove("allocation");snapshotStage=0;snapshotAfter[0]=0;snapshotNeeded=true;return persist(Phase::Recover);}
  for(auto item:d["items"].as<JsonArrayConst>()){
   if(!text(item["id"],128))return block(Phase::ProtocolBlocked,"snapshot_identity_bound");copy(snapshotAfter,sizeof(snapshotAfter),item["id"]);
   if(snapshotStage<2){auto j=journal.state["job"].to<JsonObject>();j["attempt_id"]=snapshotStage==1?item["attempt_id"]:item["id"];if(snapshotStage==1)j["binding_id"]=item["id"];j["generation"]=item["generation"];j["assignment_id"]=item["assignment_id"];j["phase"]="reconciling";return stopJob("snapshot_recovered_old_authority");}
   auto a=make(Action::Desired,"desired","get");a["desired_id"]=item["id"];return send(false);
  }
  if(d["coverage"]["complete"]==true){if(snapshotStage<2){snapshotStage++;snapshotAfter[0]=0;}else{snapshotNeeded=false;snapshotStage=0;snapshotAfter[0]=0;rebootRecovery=false;}}
  return finish(snapshotStage==2&&!sessionId[0]?Phase::Ready:Phase::Recover);
 }
 case Action::Control:{char hash[65];canonicalDigest(d["data"],hash);if(d["seq"]!=controlSequence||strcmp(hash,controlHash))return block(Phase::ProtocolBlocked,"control_reference_digest_mismatch");int r=control(d);if(r)return r;phase=Phase::Ready;nextSync=0;return 1;}
 case Action::RejectPrepare:if(d["state"]!="aborted")return block(Phase::ProtocolBlocked,"rejection_not_acknowledged");return finish();
 case Action::Progress:case Action::Heartbeat:return finish();
 case Action::Inventory:inventoryBatch=legacyProviderCount()?(inventoryBatch+1)%((legacyProviderCount()+3)/4):0;if(d["profile"]!="esp32s3-infrastructure/1")return block(Phase::ProtocolBlocked,"inventory_profile_mismatch");inventoryRetryAt=0;if(!poolsEstablished){poolsEstablished=true;inventoryNeeded=true;}else{inventoryNeeded=false;nextInventory=now()+(legacyProviderCount()>8?15000:legacyProviderCount()>4?30000:90000);}return finish();
 case Action::Enroll:
  if(!text(d["id"],128))return block(Phase::ProtocolBlocked,"enrollment_identity_missing");journal.state["participant_id"]=d["id"];journal.state.remove("bootstrap");return finish();
 case Action::Open:
  if(!copy(sessionId,sizeof(sessionId),d["id"])||!integer(d["generation"],1,9007199254740991ULL)||d["embedded_profile"]!="esp32s3-infrastructure/1")return block(Phase::ProtocolBlocked,"embedded_profile_not_negotiated");sessionGeneration=d["generation"];cameraOfferAt=0;cursor=d["cursor"]|0ULL;nextSync=0;inventoryNeeded=true;poolStage=true;inventoryIndex=0;if(!roleGrant(d["role_assignment"]))return block(Phase::ProtocolBlocked,"role_assignment_invalid");if(roleGrantDirty){roleGrantDirty=false;return persist(Phase::Ready);}return finish();
 case Action::Sync:return applySync(d);
 case Action::PoolGet:{
  inventoryRevision=missing?0:d["revision"].as<uint64_t>();auto a=make(Action::PoolPut,"catalog","pool_observe");session(a);request["expected_revision"]=inventoryRevision;auto p=a["pool"].to<JsonObject>();p["pool_id"]=poolId;char physical[160];snprintf(physical,sizeof(physical),"%s:%s",journal.state["installation_id"]|"",poolNames[inventoryIndex]);p["physical_identity"]=physical;p["resource_kind"]="stock";p["unit"]=poolUnits[inventoryIndex];uint64_t capacities[]={1,capacity()?1ULL:0ULL,8,8,memory.internal_free,memory.psram_free};p["allocatable_limit"]=capacities[inventoryIndex];p["external_usage"]=0;p["accounting_basis"]="external_only";p["inventory_revision"]=now();p["reservation_watermark"]=d["reservation_watermark"]|0;p["valid_until"]=net.wall(now())*1000+90000;return send(false);
 }
 case Action::PoolPut:if(++inventoryIndex==6){inventoryIndex=0;poolStage=false;}return finish();
 case Action::ProviderGet:{
  auto p=legacyProviderAt(inventoryIndex);if(d["definition_digest"]!=p["definition_digest"]||d["implementation_ref"]["package_digest"]!=p["package_digest"])return block(Phase::ProtocolBlocked,"provider_package_pin_mismatch");snprintf(offerId,sizeof(offerId),"%s:%s@%u:infra",journal.state["participant_id"]|"",p["provider_id"]|"",p["revision"].as<unsigned>());auto a=make(Action::OfferGet,"catalog","get");a["kind"]="offer";a["entity_id"]=offerId;return send(false);
 }
 case Action::OfferGet:{
  inventoryRevision=missing?0:d["revision"].as<uint64_t>();auto p=legacyProviderAt(inventoryIndex);auto a=make(Action::OfferPut,"catalog","offer_upsert");session(a);request["expected_revision"]=inventoryRevision;auto o=a["offer"].to<JsonObject>();o["offer_id"]=offerId;o["provider_id"]=p["provider_id"];o["provider_revision"]=p["revision"];o["local_instance_id"]="infra";o["offer_generation"]=sessionGeneration;o["installed_state"]="active";o["observed_health"]=capacity()&&(hardwareCapability(p["capability_id"]|"")?hardwareReady():modeAllows(configuration(),p["capability_id"]|""))?"healthy":"capacity_blocked";o["probe_evidence"]["bootstrap"]="dependencies_and_storage_verified";o["probe_evidence"]["mode"]=agentMode(configuration());o["probe_evidence"]["active_modes"]=configuration()["active_modes"];o["probe_evidence"]["hardware_qualification"]="pending";roleOffer(o,p["capability_id"]|"");o["valid_until"]=net.wall(now())*1000+90000;for(const char* name:poolNames){char key[160];snprintf(key,sizeof(key),"%s:%s",journal.state["participant_id"]|"",name);o["pool_bindings"][name]=key;}return send(false);
 }
 case Action::HardwareIntent:case Action::HardwareOutcome:{
  auto j=journal.state["job"];if(!text(d["id"],128)||d["attempt_id"]!=j["attempt_id"]||d["request_hash"]!=j["grant"]["input_digest"])return block(Phase::ProtocolBlocked,"hardware_effect_receipt_mismatch");
  j["phase"]=action==Action::HardwareIntent?"hardware_armed":"hardware_result";return finish(rebootRecovery?Phase::Recover:Phase::Ready);
 }
 case Action::OfferPut:if(++inventoryIndex==legacyProviderCount()){inventoryIndex=0;poolStage=true;inventoryNeeded=false;nextInventory=now()+45000;}return finish();
 case Action::Assignment:{
  auto s=d["spec"].as<JsonObjectConst>();auto input=s["inputs"].as<JsonObjectConst>();auto pin=find(config["service"]["contracts"],"capability_id",s["capability"]["capability_id"]|"");
  const bool photo=cameraSpec(s);
  if(photo)pin=config["service"]["camera"]["contract"].as<JsonObjectConst>();
  if(!(photo?cameraReady:workReady())){phase=Phase::Ready;return 1;}
  bool physical=hardwareCapability(s["capability"]["capability_id"]|"");
  if(pin.isNull()||(photo?!dimensions(input):physical?!hardwareInput(s["capability"]["capability_id"],s["operation"]|"",input):!keys(input,{"binding_id","binding_revision"}))||measureJson(s)>(s["capability"]["capability_id"]=="device.outputs.batch"?4096u:1600u)||s["capability"]["contract_digest"]!=pin["contract_digest"]||s["capability"]["api_version"]!=pin["api_version"]||!digest(d["spec_digest"])||!text(d["id"],128)||(s["mode"]!="job"&&s["mode"]!="desired_state")||s["artifact_refs"].size()||s["acceptance_policy"]["kind"]!="schema_only")return block(Phase::ProtocolBlocked,"assignment_not_admitted");
  bool admitted=photo?s["operation"]=="capture"&&s["mode"]=="job"&&s["recovery_policy"]["effect_class"]=="repeatable_compute":
    physical&&hardwareReady()&&s["mode"]=="job"&&s["recovery_policy"]["effect_class"]==hardwareEffect(s["capability"]["capability_id"]|"");for(unsigned i=0;!photo&&i<bindings().size();++i){auto b=bindingAt(i);if(b["binding_id"]==input["binding_id"]&&b["revision"]==input["binding_revision"]&&b["capability"]==s["capability"]["capability_id"]&&b["operation"]==s["operation"]&&b["effect_class"]==s["recovery_policy"]["effect_class"]&&!bindingDisabled[i])admitted=true;}
  if((externalHardware&&physical)||(s["mode"]=="desired_state"&&s["operation"]!="maintain"))admitted=false;
  if(!admitted||!capacity())return block(Phase::CapacityBlocked,"assignment_binding_or_capacity");auto j=journal.state["job"].to<JsonObject>();j["phase"]="offered";j["assignment_id"]=d["id"];j["assignment_revision"]=d["revision"];j["spec_digest"]=d["spec_digest"];j["spec"]=s;j["boot_id"]=boot;return persist(Phase::Ready);
 }
 case Action::Plan:{
  auto j=journal.state["job"];auto p=provider(j["spec"]["capability"]["capability_id"]|"");bool admitted=false;
  for(auto c:d["candidates"].as<JsonArrayConst>())if(c["feasibility"]=="ready"&&localPlan(c))admitted=true;
  if(!admitted||!text(d["plan_id"],128))return stopJob("plan_not_locally_admitted");auto a=make(Action::Claim,"execution","claim");session(a);a["assignment_id"]=j["assignment_id"];a["plan_id"]=d["plan_id"];request["expected_revision"]=j["assignment_revision"];return send(true);
 }
 case Action::Claim:{
  auto j=journal.state["job"];if(d["authority"]!="prepare_only"||!text(d["id"],128)||!text(d["group_id"],128)||d["assignment_id"]!=j["assignment_id"])return block(Phase::ProtocolBlocked,"claim_grant_mismatch");j["attempt_id"]=d["id"];j["group_id"]=d["group_id"];j["generation"]=d["generation"];j["phase"]="prepared";return finish(rebootRecovery?Phase::Recover:Phase::Ready);
 }
 case Action::Prepare:{
  auto j=journal.state["job"];if(text(j["binding_id"],128)){if(d["state"]!="starting"&&d["state"]!="preparing")return stopJob("dependency_prepare_not_confirmed");j["phase"]="awaiting_dependency_start";nextSync=0;return finish(rebootRecovery?Phase::Recover:Phase::Ready);}auto g=d["grant"].as<JsonObjectConst>();auto p=provider(j["spec"]["capability"]["capability_id"]|"");if(d["state"]!="starting"||g["attempt_id"]!=j["attempt_id"]||g["generation"]!=j["generation"]||g["spec_digest"]!=j["spec_digest"]||g["provider_digest"]!=p["definition_digest"]||!digest(g["input_digest"])||g["allowed_effects"]!=j["spec"]["recovery_policy"]["effect_class"]||!integer(g["lease_ms"],1000,120000))return block(Phase::ProtocolBlocked,"start_grant_mismatch");char inputHash[65];canonicalDigest(j["spec"]["inputs"],inputHash);if(g["input_digest"]!=inputHash)return block(Phase::ProtocolBlocked,"grant_input_digest_mismatch");j["grant"]=g;j["phase"]="running";leaseUntil=grantDeadline(*this,g);return finish(rebootRecovery?Phase::Recover:Phase::Ready);
 }
 case Action::BindingRenew:if(d["id"]!=journal.state["job"]["binding_id"]||d["ownership"]!="current")return stopJob("dependency_renewal_mismatch");leaseUntil=grantDeadline(*this,d["grant"]);return finish();
 case Action::BindingStop:case Action::BindingResult:{if(d["recorded"]!=true||d["quiescent"]!=true||d["binding_id"]!=journal.state["job"]["binding_id"])return block(Phase::ProtocolBlocked,"dependency_receipt_mismatch");auto p=journal.state["pending"][0];if(p["checkpoint"].is<JsonObject>())journal.state["checkpoints"][p["binding_id"]|""]=p["checkpoint"];journal.state["job"]=nullptr;return finish(rebootRecovery?Phase::Recover:Phase::Ready);}
 case Action::Renew:if(d["id"]!=journal.state["job"]["attempt_id"]||d["generation"]!=journal.state["job"]["generation"]||d["ownership"]!="current")return stopJob("renewal_mismatch");leaseUntil=grantDeadline(*this,d["grant"]);return finish();
 case Action::Result:{
  auto j=journal.state["job"];if(d["accepted"]!=true){j["phase"]="awaiting_acceptance";j["candidate_id"]=request["arguments"]["candidate"]["candidate_id"];waitUntil=now()+15000;return persist(Phase::Ready);}auto p=journal.state["pending"][0];if(p["checkpoint"].is<JsonObject>())journal.state["checkpoints"][p["binding_id"]|""]=p["checkpoint"];journal.state["job"]=nullptr;return finish();
 }
 case Action::Observe:{auto p=journal.state["pending"][0];if(d["sequence"]!=p["request"]["arguments"]["observations"][0]["sequence"])return block(Phase::ProtocolBlocked,"observation_receipt_mismatch");journal.state["checkpoints"][p["binding_id"]|""]=p["checkpoint"];return finish();}
 case Action::Stop:if(d["stopped"]!=true)return block(Phase::ProtocolBlocked,"quiescence_receipt_missing");journal.state["job"]=nullptr;return finish(rebootRecovery?Phase::Recover:Phase::Ready);
 case Action::Maintain:
  if(response["protocol_version"]!="maintenance/1"||d["coalescible"]!=true||!integer(d["progress"]["items_examined"],0,32)||!text(d["target_epoch"],128))return block(Phase::ProtocolBlocked,"maintenance_contract_mismatch");
  if(text(d["cursor"],512))copy(cursors[bindingIndex],513,d["cursor"]);cadence[bindingIndex].lastCompleted=now();if(externalJob){if(journal.state["job"]["spec"]["mode"]=="desired_state"){
   response["last_receipt"]=d;auto a=make(Action::Progress,"execution","progress");attempt(a);a["event_id"]="infra-current";a["observations"]["binding_id"]=bindingAt(bindingIndex)["binding_id"];a["observations"]["desired_revision"]=bindingAt(bindingIndex)["revision"];a["observations"]["last_receipt"]=response["last_receipt"];a["observations"]["freshness_ms"]=cadence[bindingIndex].interval;a["observations"]["observed_at_ms"]=net.wall(now())*1000;return send(false);
  }return result(d);}return finish();
 case Action::Desired:{
  if(!automaticRole()&&(d["state"]=="withdrawn"||d["state"]=="expired"||d["expires_at"].as<uint64_t>()<=net.wall(now())*1000)){if(journal.state["configuration_desired_id"]==d["id"]){journal.state["configuration"]["bindings"].to<JsonArray>();journal.state["configuration"]["enabled_providers"].to<JsonArray>();configureCadence();inventoryNeeded=true;return persist(snapshotNeeded?Phase::Recover:Phase::Ready);}return finish(snapshotNeeded?Phase::Recover:Phase::Ready);}
  if(d["logical_target"]!="infra.configuration"||d["expires_at"].as<uint64_t>()<=net.wall(now())*1000||!Infra::configuration(d["desired"],config["endpoints"],config["service"]["contact_interval_ms"])||d["desired"]["revision"].as<uint64_t>()<configuration()["revision"].as<uint64_t>())return block(Phase::ProtocolBlocked,"desired_configuration_not_admitted");
  if(automaticRole()||((strcmp(agentMode(configuration()),agentMode(d["desired"]))||configuration()["active_modes"]!=d["desired"]["active_modes"])&&roleBusy())){
   auto a=make(Action::DesiredReport,"desired","observe");a["desired_id"]=d["id"];a["desired_revision"]=d["desired_revision"];a["provider_generation"]=sessionGeneration;a["participant_id"]=journal.state["participant_id"];a["actual"]["mode"]=agentMode(configuration());a["actual"]["applied"]=false;a["actual"]["reason"]=automaticRole()?"automatic_role_owns_configuration":"mode_change_requires_quiescence";return send(true);
  }
  if((strcmp(agentMode(configuration()),agentMode(d["desired"]))||configuration()["active_modes"]!=d["desired"]["active_modes"])){relayFence=relayLeaseUntil=0;relayCheckpointHash[0]=0;relayBlocked=false;}
  journal.state["configuration_desired_id"]=d["id"];journal.state["configuration_expires_at"]=d["expires_at"];journal.state["configuration"]=d["desired"];journal.state["configuration_revision"]=d["desired"]["revision"];configureCadence();inventoryNeeded=true;auto a=make(Action::DesiredReport,"desired","observe");a["desired_id"]=d["id"];a["desired_revision"]=d["desired_revision"];a["provider_generation"]=sessionGeneration;a["participant_id"]=journal.state["participant_id"];a["actual"]["configuration_revision"]=configuration()["revision"];a["actual"]["binding_count"]=bindings().size();a["actual"]["mode"]=agentMode(configuration());a["actual"]["applied"]=true;a["actual"]["observed_at_ms"]=net.wall(now())*1000;return send(true);
 }
 case Action::DesiredReport:return finish(snapshotNeeded?Phase::Recover:Phase::Ready);
 case Action::Review:{
  auto job=journal.state["job"];
  const bool accepted=d["state"]=="completed"&&d["accepted_result"]==job["candidate_id"];
  // The coordinator has rejected this exact quiescent hardware result. Release
  // the local delivery record without treating it as success or retrying outputs.
  const bool rejected=job["hardware_output"]["status"]=="unknown"&&d["id"]==job["assignment_id"]&&
    d["attempt_id"]==job["attempt_id"]&&d["state"]=="waiting"&&d["reason_code"]=="review_rejected"&&
    text(job["candidate_id"],128)&&d["result_candidate_id"]==job["candidate_id"];
  if(accepted||rejected){auto p=journal.state["pending"][0];if(p["checkpoint"].is<JsonObject>())journal.state["checkpoints"][p["binding_id"]|""]=p["checkpoint"];journal.state["job"]=nullptr;durable=true;return finish();}waitUntil=now()+15000;phase=Phase::Ready;return 1;}
 default:return block(Phase::ProtocolBlocked,"unexpected_operation_response");
 }
}
}

