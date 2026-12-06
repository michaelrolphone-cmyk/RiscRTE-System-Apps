#pragma once
#include <ArduinoJson.h>
#include <WebServer.h>

namespace rover_gimbal {
struct Pose {
  int pan = 0, tilt = 0, scanStep = 0;
  bool valid = false, settled = false, scanning = false;
  int64_t observed = 0;
};
void begin(WebServer& server, bool (*authorize)());
void loop();
void pause();
Pose snapshot(int64_t observedUs);
void write(JsonObject out, const Pose& pose, bool includeRaster = false);
bool command(JsonObjectConst request, JsonObject reply);
}
