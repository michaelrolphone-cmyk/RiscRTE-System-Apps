#pragma once
#include <cstdint>

namespace RelayOta {
void armBootTrial();
void start(const uint8_t mac[6]);
void tick(bool stationUp, bool localBootHealthy, bool physicalWork, bool settled);
bool draining();
bool held();
bool pendingTrial();
bool available();
}
