#include "rover_gimbal.h"
#include <Arduino.h>
#include <esp_timer.h>
#include <freertos/semphr.h>
#include <algorithm>
#include <cmath>

namespace rover_gimbal {
namespace {
constexpr int panPin = 1, tiltPin = 39;
// Arduino-ESP32 2.x maps channels 6 and 7 to timer 3. The camera uses timer 0.
constexpr int panChannel = 6, tiltChannel = 7;
constexpr uint32_t periodUs = 20000;
constexpr int integrationUs = 200000;
constexpr int64_t dwellUs = 1200000;
SemaphoreHandle_t lock;
int pan, tilt, scanIndex;
bool ready, scanning;
int64_t changedUs, usableAfterUs;
int pulseTicks(int angle) {
  const int pulse = 1500 + angle * 10;
  return (pulse * 16383U + periodUs / 2) / periodUs;
}
// All control, GPIO writes and timestamps share one lock. An old camera buffer
// captured before a newer command is marked unknown instead of relabelled.
void setPose(int p, int t, bool initial = false) {
  if (!initial && p == pan && t == tilt) return;
  const int travel = initial ? 120 : std::max(abs(p - pan), abs(t - tilt));
  ledcWrite(panChannel, pulseTicks(p));
  ledcWrite(tiltChannel, pulseTicks(t));
  pan = p; tilt = t;
  changedUs = esp_timer_get_time();
  usableAfterUs = changedUs + travel * 6000 + 150000 + integrationUs;
}
Pose readLocked(int64_t now) {
  Pose pose;
  pose.observed = now;
  pose.valid = ready && now >= changedUs;
  if (pose.valid) {
    pose.pan = pan; pose.tilt = tilt; pose.scanning = scanning;
    pose.settled = now >= usableAfterUs;
  }
  return pose;
}
bool integerAngle(JsonVariantConst value, int limit) {
  return value.is<int>() && value.as<int>() >= -limit && value.as<int>() <= limit;
}
void httpStatus(WebServer& server, int code, JsonDocument& d) {
  String payload;
  serializeJson(d, payload);
  server.send(code, "application/json", payload);
}
}
Pose snapshot(int64_t observedUs) {
  Pose pose;
  pose.observed = observedUs;
  if (lock && xSemaphoreTake(lock, pdMS_TO_TICKS(10)) == pdTRUE) {
    pose = readLocked(observedUs);
    xSemaphoreGive(lock);
  }
  return pose;
}
void write(JsonObject out, const Pose& pose) {
  out["valid"] = pose.valid;
  out["source"] = "commanded";
  out["observed_monotonic_us"] = pose.observed;
  out["settled"] = pose.settled;
  out["scanning"] = pose.scanning;
  if (pose.valid) { out["pan_deg"] = pose.pan; out["tilt_deg"] = pose.tilt; }
}
bool command(JsonObjectConst request, JsonObject reply) {
  const bool scan = request.containsKey("enabled");
  if ((scan && (!request["enabled"].is<bool>() || request.containsKey("pan_deg") ||
                request.containsKey("tilt_deg"))) ||
      (!scan && (!integerAngle(request["pan_deg"], 60) || !integerAngle(request["tilt_deg"], 30)))) {
    reply["error"] = "invalid_gimbal_command";
    return false;
  }
  if (!lock || xSemaphoreTake(lock, pdMS_TO_TICKS(20)) != pdTRUE) {
    reply["error"] = "gimbal_unavailable";
    return false;
  }
  if (ready) {
    if (scan) {
      if (request["enabled"].as<bool>() && !scanning) {
        scanIndex = 0;
        setPose(-60, -30);
      }
      scanning = request["enabled"].as<bool>();
    } else {
      scanning = false;
      setPose(request["pan_deg"], request["tilt_deg"]);
    }
  }
  const Pose pose = readLocked(esp_timer_get_time());
  xSemaphoreGive(lock);
  write(reply.createNestedObject("gimbal"), pose);
  if (!pose.valid) reply["error"] = "gimbal_unavailable";
  return pose.valid;
}
void loop() {
  if (!lock || xSemaphoreTake(lock, 0) != pdTRUE) return;
  if (scanning && esp_timer_get_time() >= usableAfterUs + dwellUs) {
    scanIndex = (scanIndex + 1) % 25;
    const int row = scanIndex / 5, column = scanIndex % 5;
    setPose((row % 2 ? 4 - column : column) * 30 - 60, row * 15 - 30);
  }
  xSemaphoreGive(lock);
}
void pause() {
  if (lock && xSemaphoreTake(lock, portMAX_DELAY) == pdTRUE) {
    scanning = false;
    xSemaphoreGive(lock);
  }
}
void begin(WebServer& server, bool (*authorize)()) {
  lock = xSemaphoreCreateMutex();
  if (lock && ledcSetup(panChannel, 50, 14) && ledcSetup(tiltChannel, 50, 14)) {
    ledcAttachPin(panPin, panChannel);
    ledcAttachPin(tiltPin, tiltChannel);
    ready = true;
    setPose(0, 0, true);
  }
  server.on("/api/gimbal", HTTP_GET, [&server, authorize]() {
    if (!authorize()) return;
    StaticJsonDocument<384> response;
    const Pose pose = snapshot(esp_timer_get_time());
    write(response.createNestedObject("gimbal"), pose);
    httpStatus(server, pose.valid ? 200 : 503, response);
  });
  server.on("/api/gimbal", HTTP_POST, [&server, authorize]() {
    if (!authorize()) return;
    StaticJsonDocument<256> input;
    StaticJsonDocument<384> response;
    if (server.arg("plain").length() > 256 || deserializeJson(input, server.arg("plain"))) {
      response["error"] = "invalid_json";
      httpStatus(server, 400, response);
      return;
    }
    const bool ok = command(input.as<JsonObjectConst>(), response.to<JsonObject>());
    httpStatus(server, ok ? 200 : 422, response);
  });
}
}
