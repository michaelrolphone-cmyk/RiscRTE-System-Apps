#pragma once
#include <stdint.h>

namespace DifferentialDrive {
// Button positions in the owner's two-column portal. Opposing inputs on a side
// are two channels apart. Never overlap them, including during a reversal.
enum Output : uint8_t {
  LeftForward = 1, RightForward = 2, LeftReverse = 4, RightReverse = 8
};

enum Direction : uint8_t { Forward = 1, Reverse = 2, Left = 4, Right = 8 };

inline bool safeOutputs(uint8_t mask) {
  return mask < 16 &&
         (mask & (LeftForward | LeftReverse)) != (LeftForward | LeftReverse) &&
         (mask & (RightForward | RightReverse)) != (RightForward | RightReverse);
}

inline bool mix(uint8_t intent, uint8_t &mask) {
  // Turns specify chassis yaw: reversing with left held backs the left side.
  switch (intent) {
    case 0: mask = 0; break;
    case Forward: mask = LeftForward | RightForward; break;
    case Reverse: mask = LeftReverse | RightReverse; break;
    case Left: mask = LeftReverse | RightForward; break;
    case Right: mask = LeftForward | RightReverse; break;
    case Forward | Left: mask = RightForward; break;
    case Forward | Right: mask = LeftForward; break;
    case Reverse | Left: mask = LeftReverse; break;
    case Reverse | Right: mask = RightReverse; break;
    default: mask = 0; return false;
  }
  return true;
}

inline uint8_t logicalMask(uint8_t gpioMask) {
  for (uint8_t intent = 0; intent < 16; ++intent) {
    uint8_t pins;
    if (mix(intent, pins) && pins == gpioMask) return intent;
  }
  return 0;
}

// The hardware executor revisits the request on each tick, so a superseding
// stop or expired command can cancel a reversal during the neutral interval.
class ReversalGuard {
 public:
  void stopped(uint8_t index, int64_t nowUs) {
    allowedAfter_[index ^ 2] = nowUs + 4000;
  }
  bool canStart(uint8_t index, int64_t nowUs) const { return nowUs >= allowedAfter_[index]; }
 private:
  int64_t allowedAfter_[4] = {};
};
} // namespace DifferentialDrive
