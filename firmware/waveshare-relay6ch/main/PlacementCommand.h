#pragma once
#include <ArduinoJson.h>
#include "PlacementFence.h"

namespace BiomeRelay {
struct PlacementCommand {
 unsigned mask=0;
 PlacementFence claim;
 const char* challenge=nullptr;

 bool decode(const JsonDocument& msg,const PlacementFence& floor,bool storageReady){
  auto outputs=msg["outputs"].as<JsonObjectConst>();
  const bool managed=outputs["fenced_mask"].is<unsigned>();
  if(managed==outputs["mask"].is<unsigned>())return false;
  mask=outputs[managed?"fenced_mask":"mask"].as<unsigned>();
  if(mask>63)return false;
  auto stamp=msg["controller_fence"].as<JsonObjectConst>();
  const bool claimed=stamp["grant_generation"].is<uint64_t>() &&
   claim.assign(stamp["service_id"]|"",stamp["boot_epoch"]|"",stamp["grant_generation"].as<uint64_t>());
  if(mask){
   if(!storageReady || (managed && !claimed) || (!managed && !stamp.isNull()))return false;
   return floor.allows(mask,managed?&claim:nullptr);
  }
  const char* nonce=msg["fence_challenge"]|"";
  if(claimed && strlen(nonce)==24 && strspn(nonce,"0123456789abcdef")==24)challenge=nonce;
  return true;
 }
};
}
