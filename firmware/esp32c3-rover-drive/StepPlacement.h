#pragma once

#include "../waveshare-relay6ch/main/PlacementFence.h"
#include "RoverIntent.h"

namespace RoverSocket {
using BiomeRelay::PlacementFence;

struct PlacementIntent {
  PlacementFence claim;
  char challenge[25]{};
  bool managed = false;

  bool prepare() const { return claim.valid() && isHex(challenge, 24); }
};

// Only the socket task owns this state. A reconnect requires a fresh neutral proof.
class StepPlacement {
 public:
  void load(const PlacementFence &stored, bool valid) {
    floor_ = stored;
    storageReady_ = valid;
    detach();
  }
  void detach() { armed_ = false; }

  bool allows(const PlacementIntent &frame, uint8_t mask) const {
    if (!mask) return true;
    if (!storageReady_) return false;
    if (!frame.managed) return !frame.claim.valid() && floor_.allows(mask, nullptr);
    return armed_ && floor_.allows(mask, &frame.claim);
  }

  template <typename Save>
  bool confirmNeutral(const PlacementIntent &frame, Save save) {
    armed_ = false;
    if (!storageReady_ || !frame.prepare()) return false;
    if (!frame.claim.same(floor_)) {
      if (!frame.claim.advances(floor_)) return false;
      if (!save(frame.claim)) {
        storageReady_ = false;
        return false;
      }
      floor_ = frame.claim;
    }
    armed_ = true;
    return true;
  }

 private:
  PlacementFence floor_;
  bool storageReady_ = false;
  bool armed_ = false;
};
}  // namespace RoverSocket
