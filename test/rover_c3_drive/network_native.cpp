// Exercise production station startup/reconnection and its HTTP route registration.
#include <cassert>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include "RoverSocket.h"

enum { WIFI_OFF, WIFI_STA, WIFI_POWER_8_5dBm, WL_CONNECTED, HTTP_GET };
struct {
  char ssid[33] = {};
  char wifiPassword[65] = {};
} network;
char otaHost[32] = {};
uint32_t now = 0, lastStationAttempt = 0;
int usbPolls = 0, providerStarts = 0;
bool otaReady = false, stationOnline = false;
bool connected = false;
uint32_t millis() { return now; }
void delay(unsigned) {}
void handleSerial() { ++usbPolls; }
void startOta() { assert(connected); otaReady = true; }
struct {
  void handle() { assert(connected && otaReady); }
  void end() { assert(!connected); }
} ArduinoOTA;
struct {
  int radioMode = -1, stationAttempts = 0;
  void persistent(bool) {}
  void mode(int value) { radioMode = value; }
  void setHostname(const char *) {}
  void setTxPower(int) {}
  void setAutoReconnect(bool enabled) { assert(enabled); }
  void begin(const char *, const char *) { assert(radioMode == WIFI_STA); ++stationAttempts; }
  void reconnect() { assert(radioMode == WIFI_STA); ++stationAttempts; }
  int status() const { return connected ? WL_CONNECTED : -1; }
} WiFi;
bool fenceSocket() { return true; }
void finishSocketFence() {}
bool commandSocket(uint8_t, int64_t, uint64_t) { return true; }
void neutralSocket() {}
bool appliedSocket(uint64_t, uint8_t) { return true; }
uint8_t commandedSocketMask() { return 0; }
bool outputsReady() { return true; }
void RoverSocket::begin(const Outputs &outputs, uint64_t) {
  assert(outputs.apply == commandSocket && outputs.neutral == neutralSocket);
  ++providerStarts;
}
void showVersion() {}
void showDriveState() {}
void showSocketStatus() {}
using Routes = std::map<std::string, void (*)()>;
struct {
  Routes routes;
  bool listening = false;
  void collectHeaders(const char **headers, int count) {
    assert(count == 1 && std::string(headers[0]) == "Authorization");
  }
  void on(const char *path, int method, void (*handler)()) {
    assert(method == HTTP_GET);
    assert(routes.emplace(path, handler).second);
  }
  void begin() { listening = true; }
  void handleClient() { assert(listening); }
} server;
#include "network.inc"

int main() {
  startNetwork(1);
  for (now = 0; now < 150000; now += 30000) loop();
  assert(usbPolls == 5 && WiFi.radioMode == WIFI_OFF && !server.listening && !otaReady);
  assert(providerStarts == 0 && WiFi.stationAttempts == 0);

  strcpy(network.ssid, "fixture-network");
  startNetwork(1);
  const Routes allowed = {{"/version", showVersion}, {"/api/drive-state", showDriveState},
                          {"/socket-status", showSocketStatus}};
  assert(WiFi.radioMode == WIFI_STA && server.listening && !otaReady && providerStarts == 1);
  assert(server.routes == allowed && WiFi.stationAttempts == 1);
  connected = true;
  now += 60000;
  loop();
  assert(WiFi.stationAttempts == 1 && otaReady);
  connected = false;
  for (int n = 0; n < 4; ++n) { now += 30000; loop(); }
  assert(WiFi.stationAttempts == 5 && WiFi.radioMode == WIFI_STA);
  assert(server.routes == allowed && providerStarts == 1 && !otaReady);
  connected = true;
  loop();
  assert(otaReady && server.routes == allowed);
}
