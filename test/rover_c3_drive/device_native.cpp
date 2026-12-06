// Compiles the sketch's real decoder, encoder and placement gate without GPIO.
#include <cassert>
#include <cstdio>
#include <iostream>
#include <memory>
#include <string>
#include "StepPlacement.h"
#include "DifferentialDrive.h"
extern "C" {
struct cJSON;
cJSON *cJSON_CreateObject(void);
void cJSON_Delete(cJSON *);
cJSON *cJSON_GetObjectItemCaseSensitive(const cJSON *, const char *);
char *cJSON_GetStringValue(const cJSON *);
double cJSON_GetNumberValue(const cJSON *);
char *cJSON_PrintUnformatted(const cJSON *);
void cJSON_free(void *);
cJSON *cJSON_AddStringToObject(cJSON *, const char *, const char *);
cJSON *cJSON_AddRawToObject(cJSON *, const char *, const char *);
cJSON *cJSON_AddFalseToObject(cJSON *, const char *);
cJSON *cJSON_AddTrueToObject(cJSON *, const char *);
cJSON *cJSON_AddObjectToObject(cJSON *, const char *);
cJSON *cJSON_ParseWithLengthOpts(const char *, size_t, const char **, int);
}

using namespace RoverSocket;
using String = std::string;
constexpr size_t FrameLimit = 2048;
#include "device_wire.inc"

int main() {
  using namespace DifferentialDrive;
  // Indexed by the four logical bits from Rover GUI. -1 denotes conflict.
  const int expected[] = {0, 3, 12, -1, 6, 2, 4, -1, 9, 1, 8, -1, -1, -1, -1, -1};
  for (unsigned intent = 0; intent < 16; ++intent) {
    uint8_t pins = 0xff;
    const bool ok = mix(intent, pins);
    assert(ok == (expected[intent] >= 0));
    if (ok) {
      assert(pins == expected[intent] && safeOutputs(pins));
      assert(logicalMask(pins) == intent);
    } else {
      assert(pins == 0);
    }
    assert(safeOutputs(intent) == (!(intent & (intent >> 2) & 3)));
  }
  for (uint8_t channel = 0; channel < 4; ++channel) {
    ReversalGuard guard;
    assert(guard.canStart(channel, 1000));
    guard.stopped(channel, 1000);
    assert(!guard.canStart(channel ^ 2, 4999));
    assert(guard.canStart(channel ^ 2, 5000));
    assert(guard.canStart(channel ^ 1, 1000));
  }
  Binding binding;
  memset(binding.authority, 'a', 64);
  memset(binding.epoch, 'b', 32);
  binding.generation = 7;
  Receiver receiver;
  assert(receiver.attach(binding));
  StepPlacement placement;
  PlacementFence durable;
  placement.load(durable, true);
  bool storageFault = false;
  for (std::string line; std::getline(std::cin, line);) {
    if (line == "REBOOT" || line == "RECONNECT") {
      if (line == "REBOOT") placement.load(durable, true);
      else placement.detach();
      receiver.detach();
      assert(receiver.attach(binding));
      std::cout << "{}" << std::endl;
      continue;
    }
    if (line == "FAIL_STORAGE") {
      storageFault = true;
      std::cout << "{}" << std::endl;
      continue;
    }
    Intent intent;
    PlacementIntent frame;
    uint64_t remaining = 0;
    const bool decoded = decodeIntent(reinterpret_cast<const uint8_t *>(line.data()), line.size(), false, intent, frame);
    if (!decoded || !placement.allows(frame, intent.mask) || !receiver.accept(intent, intent.issued + .001, remaining)) {
      std::cout << "{}" << std::endl;
      continue;
    }
    uint8_t pins = intent.mask;
    if (frame.managed ? !DifferentialDrive::mix(intent.mask, pins) : !DifferentialDrive::safeOutputs(pins)) {
      std::cout << "{}" << std::endl;
      continue;
    }
    bool confirmed = false;
    // The physical build calls this only after its hardware mask and sequence agree.
    if (intent.mask == 0 && frame.prepare()) {
      placement.detach();
      confirmed = placement.confirmNeutral(frame, [&](const PlacementFence &next) {
        if (storageFault) return false;
        durable = next;
        return true;
      });
    }
    std::cout << encodeAck(binding, true, intent.sequence, intent.mask, 1000, confirmed ? &frame : nullptr) << std::endl;
  }
}
