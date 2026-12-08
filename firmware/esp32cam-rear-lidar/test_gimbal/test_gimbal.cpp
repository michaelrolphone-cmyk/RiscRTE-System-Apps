#include "rover_gimbal.h"
#include "rover_diagnostics.h"
#include <Arduino.h>
#include <freertos/semphr.h>
#include <cassert>
#include <cstdint>
#include <iostream>
#include <map>
#include <utility>

uint64_t testNowUs = 1000000;
TestSemaphore testSnapshotMutex;
int pwm[8], pins[8], writes;
bool authorized = true;
rover_diagnostics::Phase lastPhase = rover_diagnostics::Phase::Idle;
void rover_diagnostics::mark(Lane lane, Phase phase, int32_t, int32_t) {
  assert(lane == Lane::Gimbal); lastPhase = phase;
}
double ledcSetup(int channel, int hz, int bits) {
  assert((channel == 6 || channel == 7) && hz == 50 && bits == 14);
  return hz;
}
void ledcAttachPin(int pin, int channel) { pins[channel] = pin; }
void ledcWrite(int channel, unsigned duty) {
  assert(lastPhase == (channel == 6 ? rover_diagnostics::Phase::PanWrite : rover_diagnostics::Phase::TiltWrite));
  pwm[channel] = duty; ++writes;
}
bool auth() { return authorized; }

int main() {
  using namespace rover_gimbal;
  WebServer server;
  begin(server, auth);
  assert(pins[6] == 1 && pins[7] == 39 && pwm[6] == 1229 && pwm[7] == 1229);
  assert(!snapshot(testNowUs).settled);
  testNowUs += 2000000;
  assert(snapshot(testNowUs).settled);
  authorized = false;
  server.request("/api/gimbal", HTTP_POST, R"({"pan_deg":10,"tilt_deg":20})");
  assert(writes == 2);
  authorized = true;
  for (const char* cmd : {R"({"pan_deg":61,"tilt_deg":0})", R"({"pan_deg":0})",
                          R"({"pan_deg":0,"tilt_deg":2.5})", R"({"enabled":"true"})",
                          R"({"enabled":true,"pan_deg":1})"}) {
    server.request("/api/gimbal", HTTP_POST, cmd);
    assert(server.responseCode == 422 && writes == 2);
  }
  server.request("/api/gimbal", HTTP_POST, R"({"pan_deg":60,"tilt_deg":-30})");
  assert(server.responseCode == 200 && writes == 4);
  auto start = testNowUs;
  assert(!snapshot(start - 1).valid);
  assert(!snapshot(start + 709999).settled && snapshot(start + 710000).settled);
  assert(snapshot(start).pan == 60 && snapshot(start).tilt == -30);
  server.request("/api/gimbal", HTTP_POST, R"({"enabled":true})");
  assert(server.responseCode == 200);
  std::map<std::pair<int, int>, int> visits;
  auto first = snapshot(testNowUs);
  assert(first.pan == 0 && first.tilt == 0 && first.scanStep == 0);
  auto previousPose = first;
  for (int i = 0; i < 170; ++i) {
    const auto pose = snapshot(testNowUs);
    assert(pose.valid && pose.scanning && pose.scanStep == i);
    assert(pose.pan >= -60 && pose.pan <= 60 && pose.pan % 10 == 0);
    assert(pose.tilt >= -30 && pose.tilt <= 30 && pose.tilt % 5 == 0);
    ++visits[{pose.pan, pose.tilt}];
    if (i != 0) {
      const int dx = abs(pose.pan - previousPose.pan), dy = abs(pose.tilt - previousPose.tilt);
      assert((dx == 10 && dy == 0) || (dx == 0 && dy == 5));
    }
    // Issuing Start a second time must preserve the active pose, dwell and index.
    server.request("/api/gimbal", HTTP_POST, R"({"enabled":true})");
    StaticJsonDocument<1024> receipt;
    assert(!deserializeJson(receipt, server.responseBody));
    JsonObject profile = receipt["gimbal"]["raster"];
    assert(profile["unique_aims"] == 169 && profile["cycle_stops"] == 170 && profile["step"] == i);
    assert(profile["rows"] == 13 && profile["columns"] == 13 && profile["dwell_ms"] == 1200);
    assert(profile["pan_step_deg"] == 10 && profile["tilt_step_deg"] == 5);
    const int travel = i == 0 ? 60 : std::max(abs(pose.pan - previousPose.pan), abs(pose.tilt - previousPose.tilt));
    testNowUs += 350000 + 6000 * travel;
    assert(snapshot(testNowUs).settled);
    // Five future, distinct 5Hz range exposures must all see the same settled aim.
    for (int j = 0; j < 5; ++j) {
      testNowUs += 200000;
      loop();
      const auto sample = snapshot(testNowUs);
      assert(sample.settled && sample.pan == pose.pan && sample.tilt == pose.tilt);
    }
    testNowUs += 199999;
    loop();
    assert(snapshot(testNowUs).scanStep == i);
    ++testNowUs;
    loop();
    previousPose = pose;
  }
  auto wrapped = snapshot(testNowUs);
  assert(wrapped.scanStep == 0 && wrapped.pan == 0 && wrapped.tilt == 0);
  assert((abs(wrapped.pan - previousPose.pan) == 10 && wrapped.tilt == previousPose.tilt) ||
         (abs(wrapped.tilt - previousPose.tilt) == 5 && wrapped.pan == previousPose.pan));
  assert(visits.size() == 169);
  int repeats = 0;
  for (const auto& entry : visits) {
    assert(entry.second <= 2);
    repeats += entry.second == 2;
  }
  assert(repeats == 1);
  server.request("/api/gimbal", HTTP_POST, R"({"enabled":false})");
  testNowUs += 5000000;
  const int stopped = writes;
  loop();
  assert(writes == stopped && !snapshot(testNowUs).scanning);
  server.request("/api/gimbal", HTTP_POST, R"({"enabled":true})");
  loop();
  assert(snapshot(testNowUs).scanStep == 0 && !snapshot(testNowUs).settled);
  server.request("/api/gimbal", HTTP_POST, R"({"pan_deg":10,"tilt_deg":5})");
  assert(!snapshot(testNowUs).scanning && snapshot(testNowUs).pan == 10);
  server.request("/api/gimbal", HTTP_POST, R"({"enabled":true})");
  pause();
  const int previous = writes;
  testNowUs += 4000000;
  loop();
  assert(writes == previous && !snapshot(testNowUs).scanning);
  std::cout << "PASS gimbal pin/timer setup, bounded inputs, auth, settling, 169 scan poses, qualified dwells, wrap, manual override and pause\n";
}
