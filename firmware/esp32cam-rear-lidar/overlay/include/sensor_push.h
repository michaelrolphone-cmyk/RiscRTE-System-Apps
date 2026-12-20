#pragma once
#include <WebServer.h>
#include <ArduinoJson.h>
namespace sensor_push {
void offerCamera(uint32_t intervalMs);
void begin(WebServer &,bool (*)());
void pause(bool);
void writeStationRecovery(JsonObject status);
void bootProgress(uint32_t &cameraAcknowledged, uint32_t &sensorPackets);
}
