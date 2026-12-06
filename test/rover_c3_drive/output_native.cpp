// Output task seam. The host provides a deterministic clock and GPIO driver.
// runOutputs itself (included by the Python runner) is the production function.
#include <cassert>
#include <cstdint>
#include "DifferentialDrive.h"
constexpr unsigned STEP_COUNT = 4;
constexpr unsigned DEFAULT_HZ = 250;
constexpr unsigned HOLD_TIMEOUT_MS = 600;
constexpr int STEP_PINS[] = {0, 1, 3, 10};
static uint64_t nowUs = 100000;
static uint8_t physical = 0;
static unsigned tick = 0;
static uint64_t lastLow[4] = {};
int holdLock;
void portENTER_CRITICAL(int *) {}
void portEXIT_CRITICAL(int *) {}
uint32_t millis() { return nowUs / 1000; }
int64_t esp_timer_get_time() { return nowUs; }

#include "drive_state.inc"

bool expired(const Hold &hold, uint32_t now) {
  return hold.id && now - hold.renewedAt >= HOLD_TIMEOUT_MS;
}
bool startStep(uint8_t index, const Hold &hold) {
  assert(hold.dutyPercent == 95 && hold.frequency == 250);
  assert(!lastLow[index ^ 2] || nowUs >= lastLow[index ^ 2] + 4000);
  physical |= 1 << index;
  assert(DifferentialDrive::safeOutputs(physical));
  return true;
}
bool stopStep(uint8_t index) {
  lastLow[index] = nowUs;
  physical &= ~(1 << index);
  return true;
}
bool driveStepLow(int) { return true; }
void vTaskDelay(unsigned);
#include "drive_executor.inc"

void vTaskDelay(unsigned) {
  assert(physical == socketOutput.hardwareMask);
  assert(!pinsChanging);
  switch (tick++) {
    case 0:  // Local two-wheel forward -> managed full reverse
      assert(physical == 3 && motionEpoch == 2);
      assert(commandSocket(12, nowUs + 20000, 1));
      break;
    case 1: case 2: case 3: case 4: assert(physical == 0); break;
    case 5:
      assert(physical == 12 && motionEpoch == 6 && appliedSocket(1, 12));
      // A conflicting raw input is rejected; no overlap on either side.
      assert(!commandSocket(5, nowUs + 20000, 2));
      assert(!commandSocket(10, nowUs + 20000, 2));
      assert(commandSocket(3, nowUs + 1700, 3));
      break;
    case 6: case 7: case 8: case 9: case 10:
      // Reversal was superseded by expiry inside the neutral gap.
      assert(physical == 0 && !appliedSocket(3, 3)); break;
    case 11:
      assert(commandSocket(9, nowUs + 20000, 4)); break;
    case 12:
      assert(physical == 9 && motionEpoch == 10 && appliedSocket(4, 9));
      neutralSocket();
      break;
    case 13:
      assert(physical == 0 && motionEpoch == 12);
      throw 1;
  }
  nowUs += 1000;
}
int main() {
  holds[0].id = 7;
  holds[1].id = 8;
  holds[0].renewedAt = holds[1].renewedAt = millis();
  try { runOutputs(nullptr); } catch (int) { return 0; }
  return 1;
}
