#include <cassert>
#include <cstring>
#include <iostream>
#include "esp_ota_ops.h"
#include "esp_system.h"
esp_app_desc_t application{};
const esp_app_desc_t* esp_ota_get_app_description() { return &application; }
// Include the real implementation so resets can reset its ordinary RAM while
// preserving its RTC storage. No diagnostic logic is replaced by a test double.
#include "../gimbal/src/rover_diagnostics.cpp"

using namespace rover_diagnostic_record;
void boot(const char* id, int reset, uint8_t elfByte) {
  rover_diagnostics::started = false;
  rover_diagnostics::current = Header{};
  rover_diagnostics::previous = Retained{};
  rover_diagnostics::previousValid = false;
  for (auto& value : application.app_elf_sha256) value = elfByte;
  rover_diagnostics::begin(id, reset);
}
DynamicJsonDocument status() {
  DynamicJsonDocument document(8192);
  rover_diagnostics::write(document.to<JsonObject>());
  assert(!document.overflowed());
  return document;
}
int main() {
  // A first install has no qualified previous record. The exact current boot,
  // source and ELF are reported without inventing a prior identity or reset.
  boot("0123456789abcdef", ESP_RST_POWERON, 0x11);
  auto cold = status();
  assert(cold["current"]["valid"] == true);
  assert(cold["current"]["boot_id"] == "0123456789abcdef");
  assert(cold["current"]["source_revision"] == ROVER_DIAGNOSTIC_SOURCE_REVISION);
  assert(cold["previous"]["valid"] == false);
  assert(!cold["previous"].containsKey("boot_id"));
  assert(!cold["previous"].containsKey("reset_reason_code"));

  rover_diagnostics::mark(Lane::Gimbal, Phase::PanWrite, 30, -5);
  rover_diagnostics::mark(Lane::Tof, Phase::TofRead, 1, 13);
  rover_diagnostics::mark(Lane::Camera, Phase::CameraCopy);
  const Retained first = snapshot(rover_diagnostics::retained);
  for (size_t lane = 0; lane != laneCount; ++lane)
    assert(valid(first.header, lane, first.lanes[lane]));

  // A watchdog reset captures the previous boot and previous image, even when
  // the current image differs. Fresh slots are empty until their owner writes.
  boot("fedcba9876543210", ESP_RST_INT_WDT, 0x22);
  auto reset = status();
  assert(reset["previous"]["valid"] == true);
  assert(reset["previous"]["boot_id"] == "0123456789abcdef");
  assert(reset["current"]["boot_id"] == "fedcba9876543210");
  assert(reset["previous"]["reset_reason_code"] == 5);
  assert(reset["previous"]["reset_reason"] == "interrupt_watchdog");
  assert(reset["previous"]["elf_sha256"].as<std::string>() == std::string(64, '1'));
  assert(reset["current"]["elf_sha256"].as<std::string>() == std::string(64, '2'));
  assert(reset["previous"]["lanes"]["gimbal"]["phase"] == "pan_ledc_write");
  assert(reset["previous"]["lanes"]["gimbal"]["arg0"] == 30);
  assert(reset["previous"]["lanes"]["gimbal"]["arg1"] == -5);
  const Retained clean = snapshot(rover_diagnostics::retained);
  for (size_t lane = 0; lane != laneCount; ++lane)
    assert(!valid(clean.header, lane, clean.lanes[lane]));
  // Live markers cannot change the immutable previous-reset report.
  rover_diagnostics::mark(Lane::Gimbal, Phase::Idle, 0, 0);
  assert(status()["previous"]["lanes"]["gimbal"]["phase"] == "pan_ledc_write");

  // Corruption of a slot or an interrupted write rejects only that slot.
  rover_diagnostics::mark(Lane::Tof, Phase::TofReady, 1, 14);
  rover_diagnostics::mark(Lane::Camera, Phase::CameraGet);
  rover_diagnostics::retained.lanes[1].arg1 ^= 1;
  rover_diagnostics::retained.lanes[2].committed = 0;
  boot("2222222233333333", ESP_RST_INT_WDT, 0x33);
  auto torn = status();
  assert(torn["previous"]["valid"] == true);
  assert(torn["previous"]["lanes"]["gimbal"]["valid"] == true);
  assert(torn["previous"]["lanes"]["tof"]["valid"] == false);
  assert(torn["previous"]["lanes"]["camera"]["valid"] == false);
  assert(!torn["previous"]["lanes"]["camera"].containsKey("phase"));

  // Neither a copied slot from another lane/boot nor a corrupted header can
  // bind old operation data to a fresh identity.
  Header wrongBoot = first.header; wrongBoot.boot[0] ^= 1;
  wrongBoot.checksum = checksum(wrongBoot);
  assert(!valid(wrongBoot, 0, first.lanes[0]));
  assert(!valid(first.header, 1, first.lanes[0]));
  rover_diagnostics::retained.header.source[2] ^= 1;
  boot("4444444455555555", ESP_RST_INT_WDT, 0x44);
  assert(status()["previous"]["valid"] == false);
  rover_diagnostics::retained.header.committed = 0;
  boot("6666666677777777", ESP_RST_INT_WDT, 0x55);
  assert(status()["previous"]["valid"] == false);
  // RTC contents alone cannot qualify a power-on/brownout/unknown boot.
  for (int reason : {ESP_RST_POWERON, ESP_RST_BROWNOUT, ESP_RST_UNKNOWN, ESP_RST_EXT}) {
    boot("8888888899999999", reason, 0x66);
    assert(status()["previous"]["valid"] == false);
  }
  boot("short", ESP_RST_INT_WDT, 0x77);
  assert(status()["current"]["valid"] == false);
  assert(rover_diagnostics::retained.header.committed == 0);
  std::cout << "RTC diagnostics: boot/source binding, torn writes, reset qualification and immutable status passed\n";
}
