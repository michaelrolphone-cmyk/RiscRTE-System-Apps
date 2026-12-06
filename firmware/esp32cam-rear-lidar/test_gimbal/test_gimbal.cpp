#include "rover_gimbal.h"
#include <Arduino.h>
#include <freertos/semphr.h>
#include <cassert>
#include <cstdint>
#include <iostream>

uint64_t testNowUs = 1000000;
TestSemaphore testSnapshotMutex;
int pwm[8], pins[8], writes;
bool authorized = true;
double ledcSetup(int channel, int hz, int bits) {
  assert((channel == 6 || channel == 7) && hz == 50 && bits == 14);
  return hz;
}
void ledcAttachPin(int pin, int channel) { pins[channel] = pin; }
void ledcWrite(int channel, unsigned duty) { pwm[channel] = duty; ++writes; }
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
  for (int i = 0; i < 25; ++i) {
    auto pose = snapshot(testNowUs);
    const int row = i / 5, col = i % 5;
    assert(pose.pan == 30 * (row % 2 ? 4-col : col) - 60);
    assert(pose.tilt == row * 15 - 30 && pose.scanning);
    testNowUs += 3000000;
    loop();
  }
  pause();
  const int previous = writes;
  testNowUs += 4000000;
  loop();
  assert(writes == previous && !snapshot(testNowUs).scanning);
  std::cout << "PASS gimbal pin/timer setup, bounded inputs, auth, settling, 25 scan poses and pause\n";
}
