// Differential drive controlled by the leased BiomeRTE output stream.
#include <Arduino.h>
#include <ArduinoOTA.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <driver/gpio.h>
#include <driver/ledc.h>
#include <esp_ota_ops.h>
#include <esp_rom_gpio.h>
#include <esp_system.h>
#include <soc/gpio_sig_map.h>
#include <esp_timer.h>
#include <mbedtls/md.h>
#include <time.h>
#include "RoverSocket.h"
#include "DifferentialDrive.h"

#ifndef ROVER_STEP_BUILD
#define ROVER_STEP_BUILD "rover-drive.2"
#endif
constexpr char FIRMWARE_BUILD[] = ROVER_STEP_BUILD;
constexpr auto &STEP_PINS = RoverSocket::StepPins;
constexpr uint8_t STEP_COUNT = sizeof(STEP_PINS) / sizeof(STEP_PINS[0]);
constexpr uint32_t DRIVE_HZ = 250;
constexpr uint32_t DRIVE_DUTY_PERCENT = 95;
constexpr uint32_t DUTY_PERIOD = 4096;
constexpr ledc_mode_t PWM_MODE = LEDC_LOW_SPEED_MODE;
static_assert(STEP_COUNT <= LEDC_TIMER_MAX && STEP_COUNT <= LEDC_CHANNEL_MAX,
              "Each STEP output needs its own PWM timer and channel");

WebServer server(80);
portMUX_TYPE outputLock = portMUX_INITIALIZER_UNLOCKED;
bool outputFault = false;
uint64_t motionEpoch = 0;
bool pinsChanging = false;
char driveBootId[33] = {};
bool updating = false;
struct SocketOutput {
  bool live = false;
  bool fencing = false;
  uint8_t mask = 0;
  int64_t deadlineUs = 0;
  uint64_t sequence = 0;
  uint64_t appliedSequence = 0;
  bool applied = false;
  uint8_t hardwareMask = 0;
};
SocketOutput socketOutput;
struct NetworkSettings {
  uint32_t format;
  char ssid[33];
  char wifiPassword[65];
  char otaPassword[33];
};

constexpr uint32_t NETWORK_FORMAT = 0x52535431;
NetworkSettings network = {};
static_assert(sizeof(NetworkSettings) == 136, "Preserve existing USB provisioning record");
char otaHost[32] = {};
uint32_t lastStationAttempt = 0;
bool otaReady = false;
bool stationOnline = false;
char serialLine[152] = {};
size_t serialLength = 0;
bool serialOverflow = false;

bool driveStepLow(int pin) {
  const auto gpio = static_cast<gpio_num_t>(pin);
  // Load the low level before enabling or remapping the GPIO output.
  if (gpio_set_level(gpio, 0) != ESP_OK) return false;
  gpio_config_t config = {};
  config.pin_bit_mask = 1ULL << pin;
  config.mode = GPIO_MODE_OUTPUT;
  config.pull_down_en = GPIO_PULLDOWN_ENABLE;
  if (gpio_config(&config) != ESP_OK) return false;
  esp_rom_gpio_connect_out_signal(pin, SIG_GPIO_OUT_IDX, false, false);
  return true;
}

bool setupPwmTimers() {
  ledc_timer_config_t timer = {};
  timer.speed_mode = PWM_MODE;
  timer.duty_resolution = LEDC_TIMER_12_BIT;
  timer.freq_hz = DRIVE_HZ;
  timer.clk_cfg = LEDC_USE_APB_CLK;
  for (uint8_t index = 0; index < STEP_COUNT; ++index) {
    timer.timer_num = static_cast<ledc_timer_t>(index);
    if (ledc_timer_config(&timer) != ESP_OK) return false;
  }
  return true;
}

bool startStep(uint8_t index) {
  const auto timer = static_cast<ledc_timer_t>(index);
  const auto output = static_cast<ledc_channel_t>(index);

  // Only attach PWM to a STEP pin while its managed direction is active.
  ledc_channel_config_t channel = {};
  channel.gpio_num = STEP_PINS[index];
  channel.speed_mode = PWM_MODE;
  channel.channel = output;
  channel.timer_sel = timer;
  if (ledc_channel_config(&channel) != ESP_OK) return false;

  const uint32_t duty = (DUTY_PERIOD * DRIVE_DUTY_PERCENT + 50) / 100;
  return ledc_set_duty(PWM_MODE, output, duty) == ESP_OK &&
         ledc_update_duty(PWM_MODE, output) == ESP_OK;
}

bool stopStep(uint8_t index) {
  const auto output = static_cast<ledc_channel_t>(index);
  const bool pwmStopped = ledc_stop(PWM_MODE, output, 0) == ESP_OK;
  const bool gpioLow = driveStepLow(STEP_PINS[index]);
  return pwmStopped && gpioLow;
}

void neutralSocket() {
  portENTER_CRITICAL(&outputLock);
  socketOutput.live = false;
  socketOutput.applied = false;
  portEXIT_CRITICAL(&outputLock);
}

bool fenceSocket() {
  portENTER_CRITICAL(&outputLock);
  socketOutput.fencing = true;
  socketOutput.live = false;
  socketOutput.applied = false;
  portEXIT_CRITICAL(&outputLock);

  bool ready = false;
  const int64_t deadline = esp_timer_get_time() + 100000;
  do {
    vTaskDelay(1);
    portENTER_CRITICAL(&outputLock);
    ready = !outputFault && socketOutput.hardwareMask == 0;
    portEXIT_CRITICAL(&outputLock);
  } while (!ready && esp_timer_get_time() < deadline);

  return ready;
}

void finishSocketFence() {
  portENTER_CRITICAL(&outputLock);
  socketOutput.fencing = false;
  portEXIT_CRITICAL(&outputLock);
}

bool commandSocket(uint8_t mask, int64_t deadlineUs, uint64_t sequence) {
  portENTER_CRITICAL(&outputLock);
  const bool allowed = DifferentialDrive::safeOutputs(mask) && !outputFault && !updating &&
                       !socketOutput.fencing && deadlineUs > esp_timer_get_time();
  if (allowed) {
    socketOutput.live = true;
    socketOutput.mask = mask;
    socketOutput.sequence = sequence;
    socketOutput.deadlineUs = deadlineUs;
    socketOutput.applied = false;
  }
  portEXIT_CRITICAL(&outputLock);
  return allowed;
}

uint8_t commandedSocketMask() {
  portENTER_CRITICAL(&outputLock);
  const uint8_t mask = socketOutput.hardwareMask;
  portEXIT_CRITICAL(&outputLock);
  return mask;
}

bool appliedSocket(uint64_t sequence, uint8_t mask) {
  portENTER_CRITICAL(&outputLock);
  const bool applied = socketOutput.applied && socketOutput.appliedSequence == sequence &&
                       socketOutput.hardwareMask == mask && !outputFault;
  portEXIT_CRITICAL(&outputLock);
  return applied;
}

bool outputsReady() {
  portENTER_CRITICAL(&outputLock);
  const bool ready = !outputFault;
  portEXIT_CRITICAL(&outputLock);
  return ready;
}

void notePinTransition() {
  portENTER_CRITICAL(&outputLock);
  ++motionEpoch;  // Count every electrical transition, including stops and reversals.
  pinsChanging = true;
  portEXIT_CRITICAL(&outputLock);
}

// The output task owns PWM and enforces the stream deadline independently of network I/O.
void runOutputs(void *) {
  uint8_t applied = 0;
  DifferentialDrive::ReversalGuard reversal;
  for (;;) {
    portENTER_CRITICAL(&outputLock);
    if (socketOutput.live && esp_timer_get_time() >= socketOutput.deadlineUs) {
      socketOutput.live = false;
      socketOutput.applied = false;
    }
    const bool live = socketOutput.live;
    const uint8_t requested = live ? socketOutput.mask : 0;
    const uint64_t sequence = socketOutput.sequence;
    portEXIT_CRITICAL(&outputLock);

    // Stop every released direction before starting its opposite.
    bool ok = true;
    for (uint8_t index = 0; index < STEP_COUNT && ok; ++index) {
      const uint8_t bit = 1u << index;
      if ((applied & bit) && !(requested & bit)) {
        notePinTransition();
        ok = stopStep(index);
        if (ok) {
          applied &= ~bit;
          reversal.stopped(index, esp_timer_get_time());
        }
      }
    }
    for (uint8_t index = 0; index < STEP_COUNT && ok; ++index) {
      const uint8_t bit = 1u << index;
      if ((applied & bit) || !(requested & bit) || (applied & (1u << (index ^ 2))) ||
          !reversal.canStart(index, esp_timer_get_time())) continue;
      notePinTransition();
      ok = startStep(index);
      applied |= bit;  // A partial start must also be stopped on failure.
    }
    if (!ok) {
      portENTER_CRITICAL(&outputLock);
      outputFault = true;
      socketOutput.live = false;
      socketOutput.applied = false;
      portEXIT_CRITICAL(&outputLock);
      for (uint8_t index = 0; index < STEP_COUNT; ++index) {
        if (applied & (1u << index)) stopStep(index);
        driveStepLow(STEP_PINS[index]);
      }
      applied = 0;
    }
    portENTER_CRITICAL(&outputLock);
    socketOutput.hardwareMask = applied;
    pinsChanging = false;
    if (!outputFault && live && socketOutput.live && socketOutput.sequence == sequence &&
        applied == requested && esp_timer_get_time() < socketOutput.deadlineUs) {
      socketOutput.applied = true;
      socketOutput.appliedSequence = sequence;
    }
    portEXIT_CRITICAL(&outputLock);
    vTaskDelay(1);
  }
}

void loadNetwork() {
  Preferences prefs;
  if (prefs.begin("rover-step", true) &&
      prefs.getBytesLength("network") == sizeof(network)) {
    prefs.getBytes("network", &network, sizeof(network));
  }
  if (network.format != NETWORK_FORMAT ||
      network.ssid[sizeof(network.ssid) - 1] ||
      network.wifiPassword[sizeof(network.wifiPassword) - 1] ||
      network.otaPassword[sizeof(network.otaPassword) - 1]) {
    network = {};
  }
}

bool provisionNetwork(char *settings) {
  char *wifiPassword = strchr(settings, '\t');
  if (!wifiPassword) return false;
  *wifiPassword++ = '\0';
  char *otaPassword = strchr(wifiPassword, '\t');
  if (!otaPassword) return false;
  *otaPassword++ = '\0';

  const size_t ssidLength = strlen(settings);
  const size_t wifiLength = strlen(wifiPassword);
  const size_t otaLength = strlen(otaPassword);
  NetworkSettings candidate = {};
  if (ssidLength == 0 || ssidLength >= sizeof(candidate.ssid) ||
      wifiLength < 8 || wifiLength >= sizeof(candidate.wifiPassword) ||
      otaLength < 24 || otaLength >= sizeof(candidate.otaPassword) ||
      strchr(otaPassword, '\t')) {
    return false;
  }

  candidate.format = NETWORK_FORMAT;
  memcpy(candidate.ssid, settings, ssidLength);
  memcpy(candidate.wifiPassword, wifiPassword, wifiLength);
  memcpy(candidate.otaPassword, otaPassword, otaLength);
  Preferences prefs;
  return prefs.begin("rover-step", false) &&
         prefs.putBytes("network", &candidate, sizeof(candidate)) == sizeof(candidate);
}

const char *runningSlot() {
  const esp_partition_t *running = esp_ota_get_running_partition();
  return running ? running->label : "unknown";
}

void handleSerial() {
  for (size_t processed = 0; processed < sizeof(serialLine) && Serial.available(); ++processed) {
    const char byte = static_cast<char>(Serial.read());
    if (byte == '\r') continue;
    if (byte == '\n') {
      serialLine[serialLength] = '\0';
      if (!serialOverflow && strcmp(serialLine, "INFO") == 0) {
        Serial.printf("STEP_INFO %s %s %s %s\n", FIRMWARE_BUILD,
                      WiFi.localIP().toString().c_str(), otaHost, runningSlot());
      } else if (!serialOverflow && strcmp(serialLine, "NET") == 0) {
        Serial.printf("STEP_NET sta=%s online=%u mode=%u reset=%u\n",
                      WiFi.localIP().toString().c_str(), unsigned(WiFi.status() == WL_CONNECTED),
                      unsigned(WiFi.getMode()), unsigned(esp_reset_reason()));
      } else if (!serialOverflow && strcmp(serialLine, "SOCKET") == 0) {
        char report[185];
        RoverSocket::status(report, sizeof(report));
        Serial.printf("STEP_SOCKET %s\n", report);
      } else if (!serialOverflow && strncmp(serialLine, "PROVISION\t", 10) == 0) {
        if (provisionNetwork(serialLine + 10)) {
          RoverSocket::suspend();
          neutralSocket();
          Serial.println("STEP_PROVISION_OK");
          Serial.flush();
          delay(100);
          ESP.restart();
        }
        Serial.println("STEP_PROVISION_FAILED");
      }
      memset(serialLine, 0, sizeof(serialLine));
      serialLength = 0;
      serialOverflow = false;
    } else if (serialLength + 1 < sizeof(serialLine)) {
      serialLine[serialLength++] = byte;
    } else {
      serialOverflow = true;
    }
  }
}

void startOta() {
  if (!network.otaPassword[0]) return;
  if (!esp_ota_get_next_update_partition(nullptr)) {
    Serial.println("STEP_OTA_NO_SLOT");
    return;
  }

  ArduinoOTA.setHostname(otaHost);
  ArduinoOTA.setPassword(network.otaPassword);
  ArduinoOTA.setTimeout(4000);
  ArduinoOTA.onStart([] {
    portENTER_CRITICAL(&outputLock);
    updating = true;
    portEXIT_CRITICAL(&outputLock);
    RoverSocket::suspend();
    neutralSocket();
    // Give the independent output task time to apply the stop before writing flash.
    delay(20);
    if (ArduinoOTA.getCommand() != U_FLASH) Update.abort();
  });
  ArduinoOTA.onError([](ota_error_t error) {
    if (Update.isRunning()) Update.abort();
    portENTER_CRITICAL(&outputLock);
    updating = false;
    portEXIT_CRITICAL(&outputLock);
    RoverSocket::resume();
    Serial.printf("STEP_OTA_ERROR %u\n", static_cast<unsigned>(error));
  });
  ArduinoOTA.begin();
  otaReady = true;
}

void showVersion() {
  server.sendHeader("Cache-Control", "no-store");
  portENTER_CRITICAL(&outputLock);
  const bool outputsReady = !outputFault;
  portEXIT_CRITICAL(&outputLock);
  char response[232];
  snprintf(response, sizeof(response),
           "{\"build\":\"%s\",\"host\":\"%s\",\"slot\":\"%s\","
           "\"ota_port\":%u,\"outputs_ready\":%s,\"ap_ip\":\"0.0.0.0\"}", FIRMWARE_BUILD, otaHost,
           runningSlot(), otaReady ? 3232 : 0, outputsReady ? "true" : "false");
  server.send(200, "application/json", response);
}

// LAN challenge/response. The host keeps only the domain-separated state
// key; neither the OTA password nor a reusable bearer is sent over HTTP.
void hexBytes(const uint8_t *bytes, size_t size, char *out) {
  static const char digits[] = "0123456789abcdef";
  for (size_t i = 0; i < size; ++i) {
    *out++ = digits[bytes[i] >> 4];
    *out++ = digits[bytes[i] & 15];
  }
  *out = 0;
}

bool stateHmac(const uint8_t *key, size_t size, const char *text, uint8_t digest[32]) {
  const auto *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  return md && mbedtls_md_hmac(md, key, size, reinterpret_cast<const uint8_t *>(text),
                                strlen(text), digest) == 0;
}

bool verifyStateRequest(const String &challenge, uint8_t key[32]) {
  if (!network.otaPassword[0] || challenge.length() != 43 || challenge[10] != '.') return false;
  int64_t stamp = 0;
  for (unsigned i = 0; i < 10; ++i) {
    if (challenge[i] < '0' || challenge[i] > '9') return false;
    stamp = stamp * 10 + challenge[i] - '0';
  }
  for (unsigned i = 11; i < 43; ++i) {
    const char c = challenge[i];
    if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) return false;
  }
  const int64_t now = time(nullptr);
  if (now < 1704067200 || stamp < now - 30 || stamp > now + 30) return false;
  String auth = server.header("Authorization");
  if (!auth.startsWith("RoverState ") || auth.length() != 75) return false;
  uint8_t digest[32];
  if (!stateHmac(reinterpret_cast<const uint8_t *>(network.otaPassword), strlen(network.otaPassword),
                 "rover-drive-state-key-v1", key) ||
      !stateHmac(key, 32, (String("read:") + challenge).c_str(), digest)) return false;
  char expected[65];
  hexBytes(digest, sizeof(digest), expected);
  unsigned difference = 0;
  for (unsigned i = 0; i < 64; ++i) difference |= auth[i + 11] ^ expected[i];
  return difference == 0;
}

void showDriveState() {
  server.sendHeader("Cache-Control", "no-store");
  uint8_t key[32];
  const String challenge = server.arg("challenge");
  if (!verifyStateRequest(challenge, key)) {
    server.send(403, "text/plain", "Drive state authorization required");
    return;
  }
  portENTER_CRITICAL(&outputLock);
  const bool ready = !outputFault && !updating && !pinsChanging;
  const uint64_t epoch = motionEpoch;
  const uint8_t mask = socketOutput.hardwareMask;
  portEXIT_CRITICAL(&outputLock);
  if (!ready) { server.send(503, "text/plain", "Output state changing or unavailable"); return; }
  char text[220], proof[65], reply[260];
  uint8_t digest[32];
  snprintf(text, sizeof(text), "drive-state-v1\n%s\n%s\n%s\n%llu\n%u",
           challenge.c_str(), RoverSocket::resourceId(), driveBootId,
           static_cast<unsigned long long>(epoch), unsigned(mask));
  if (!stateHmac(key, sizeof(key), text, digest)) {
    server.send(503, "text/plain", "Drive state unavailable");
    return;
  }
  hexBytes(digest, sizeof(digest), proof);
  snprintf(reply, sizeof(reply), "{\"resource\":\"%s\",\"boot_id\":\"%s\",\"motion_epoch\":%llu,"
           "\"physical_mask\":%u,\"proof\":\"%s\"}", RoverSocket::resourceId(), driveBootId,
           static_cast<unsigned long long>(epoch), unsigned(mask), proof);
  server.send(200, "application/json", reply);
}

void showSocketStatus() {
  char status[200];
  RoverSocket::status(status, sizeof(status));
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "text/plain", status);
}

void startNetwork(uint64_t chipId) {
  WiFi.persistent(false);
  if (!network.ssid[0]) {
    WiFi.mode(WIFI_OFF);
    return;  // USB provisioning is available at all times.
  }
  snprintf(otaHost, sizeof(otaHost), "rover-step-%06lx",
           static_cast<unsigned long>((chipId >> 24) & 0xffffff));
  WiFi.setHostname(otaHost);
  WiFi.mode(WIFI_STA);
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  WiFi.setAutoReconnect(true);
  WiFi.begin(network.ssid, network.wifiPassword);
  lastStationAttempt = millis();
  RoverSocket::begin({fenceSocket, finishSocketFence, commandSocket, neutralSocket, appliedSocket,
                      commandedSocketMask, outputsReady}, chipId);
  const char *headers[] = {"Authorization"};
  server.collectHeaders(headers, 1);
  server.on("/version", HTTP_GET, showVersion);
  server.on("/api/drive-state", HTTP_GET, showDriveState);
  server.on("/socket-status", HTTP_GET, showSocketStatus);
  server.begin();
}

void setup() {
  for (int pin : STEP_PINS) {
    if (!driveStepLow(pin)) outputFault = true;
  }
  Serial.begin(115200);
  if (outputFault || !setupPwmTimers() || xTaskCreate(runOutputs, "step-output", 3072, nullptr, 2, nullptr) != pdPASS) {
    outputFault = true;
    Serial.println("STEP output initialization failed.");
  }

  loadNetwork();
  uint8_t nonce[16];
  esp_fill_random(nonce, sizeof(nonce));
  hexBytes(nonce, sizeof(nonce), driveBootId);
  startNetwork(ESP.getEfuseMac());
}

void loop() {
  handleSerial();
  if (network.ssid[0]) {
    const bool connected = WiFi.status() == WL_CONNECTED;
    if (connected != stationOnline) {
      stationOnline = connected;
      if (connected) {
        startOta();  // Start mDNS and the OTA listener on a connected station.
      } else if (otaReady) {
        ArduinoOTA.end();
        otaReady = false;
      }
    }
    if (otaReady) ArduinoOTA.handle();
    const uint32_t now = millis();
    if (!connected && uint32_t(now - lastStationAttempt) >= 30000) {
      lastStationAttempt = now;
      WiFi.reconnect();
    }
    server.handleClient();
  }
  delay(1);
}
