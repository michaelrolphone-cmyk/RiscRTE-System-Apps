#include "../../firmware/waveshare-relay6ch/main/PlacementCommand.h"
#include <cassert>

int main(){
 using namespace BiomeRelay;
 PlacementFence floor;
 JsonDocument frame;
 frame["outputs"]["mask"]=5;
 auto accepts=[&](bool ready=true){return PlacementCommand{}.decode(frame,floor,ready);};
 assert(accepts());assert(!accepts(false));
 frame["controller_fence"]["service_id"]="managed";
 frame["controller_fence"]["boot_epoch"]="boot-10";
 frame["controller_fence"]["grant_generation"]=1;
 frame["fence_challenge"]="0123456789abcdef02468abc";
 assert(!accepts());  // A managed mask must never use legacy encoding.
 frame["outputs"]["mask"]=0;
 PlacementCommand handoff;assert(handoff.decode(frame,floor,true));assert(handoff.challenge);
 assert(handoff.claim.advances(floor));floor=handoff.claim;
 frame["outputs"].remove("mask");frame["outputs"]["fenced_mask"]=5;
 assert(accepts());assert(!accepts(false));
 frame["outputs"]["mask"]=5;assert(!accepts());frame["outputs"].remove("mask");
 frame["controller_fence"]["grant_generation"]=2;assert(!accepts());
 frame["outputs"].remove("fenced_mask");frame["outputs"]["mask"]=0;
 PlacementCommand next;assert(next.decode(frame,floor,true)&&next.challenge&&next.claim.advances(floor));floor=next.claim;
 frame["outputs"].remove("mask");frame["outputs"]["fenced_mask"]=5;
 assert(accepts());frame["controller_fence"]["grant_generation"]=1;assert(!accepts());
 frame.remove("controller_fence");assert(!accepts());
 frame["outputs"].remove("fenced_mask");frame["outputs"]["mask"]=5;assert(!accepts());
 frame["outputs"]["mask"]=0;assert(accepts(false));
}
