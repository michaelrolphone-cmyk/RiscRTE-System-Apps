#pragma once
#include <stdint.h>

namespace RoverSocket {
constexpr int StepPins[] = {0, 1, 3, 10};

struct Outputs {
  bool (*fence)();
  void (*finishFence)();
  bool (*apply)(uint8_t mask, int64_t deadlineUs, uint64_t sequence);
  void (*neutral)();
  bool (*applied)(uint64_t sequence, uint8_t mask);
  uint8_t (*commandedMask)();
  bool (*ready)();
};

void begin(const Outputs &outputs, uint64_t efuseMac);
const char *resourceId();
void suspend();
void resume();
void status(char *destination, unsigned size);
}  // namespace RoverSocket
