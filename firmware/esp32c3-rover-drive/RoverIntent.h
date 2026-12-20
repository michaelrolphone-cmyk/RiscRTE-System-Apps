#pragma once

#include <math.h>
#include <stdint.h>
#include <string.h>

// Provider side of BiomeRTE device.outputs.stream:1. Time validation uses UTC;
// the resulting deadline uses the board's monotonic clock.
namespace RoverSocket {

constexpr uint64_t MaxJsonInteger = 9007199254740991ULL;
constexpr uint64_t MaxIntentSequence = (MaxJsonInteger - 2) / 2;
constexpr uint8_t ChannelMask = 0x0f;

struct Binding {
  char authority[65] = {};
  char epoch[33] = {};
  uint64_t generation = 0;
};

inline bool isHex(const char *s, size_t length) {
  if (!s || strlen(s) != length) return false;
  for (size_t i = 0; i < length; ++i) {
    if (!((s[i] >= '0' && s[i] <= '9') || (s[i] >= 'a' && s[i] <= 'f'))) return false;
  }
  return true;
}

inline bool validBinding(const Binding &binding) {
  return isHex(binding.authority, 64) && isHex(binding.epoch, 32) &&
         binding.generation > 0 && binding.generation <= MaxJsonInteger;
}

inline bool sameBinding(const Binding &a, const Binding &b) {
  return a.generation == b.generation && !strcmp(a.authority, b.authority) &&
         !strcmp(a.epoch, b.epoch);
}

struct Intent {
  Binding binding;
  uint64_t sequence = 0;
  uint8_t mask = 0;
  double issued = 0;
  double expires = 0;
};

class Receiver {
 public:
  bool attach(const Binding &next) {
    if (!validBinding(next)) return false;
    if (!sameBinding(binding_, next)) {
      binding_ = next;
      seen_ = false;
      sequence_ = 0;
    }
    attached_ = true;
    return true;
  }

  void detach() { attached_ = false; }

  bool accept(const Intent &intent, double utc, uint64_t &remainingUs) {
    if (!attached_ || !sameBinding(binding_, intent.binding) ||
        intent.sequence > MaxIntentSequence || (seen_ && intent.sequence <= sequence_) ||
        (intent.mask & ~ChannelMask) || !isfinite(utc) || !isfinite(intent.issued) ||
        !isfinite(intent.expires) || utc < 1704067200 || intent.issued > utc ||
        intent.expires <= utc || intent.expires > intent.issued + 1.0) return false;
    remainingUs = static_cast<uint64_t>((intent.expires - utc) * 1000000.0);
    if (remainingUs == 0) return false;
    sequence_ = intent.sequence;
    seen_ = true;
    return true;
  }

 private:
  Binding binding_;
  bool attached_ = false;
  bool seen_ = false;
  uint64_t sequence_ = 0;
};

}  // namespace RoverSocket
