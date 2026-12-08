#include <cassert>
#include <cstdint>
#include <iostream>
#include <limits>
#include "esp_ota_ops.h"
#include "esp_system.h"
esp_app_desc_t application{};
const esp_app_desc_t* esp_ota_get_app_description() { return &application; }
uintptr_t testDramLow = 0, testDramHigh = 0;
#include "../gimbal/src/rover_diagnostics.cpp"
#include "../gimbal/src/rover_panic_hook.cpp"

unsigned originalCalls = 0;
panic_info_t* originalArgument = nullptr;
extern "C" void __real_esp_panic_handler(panic_info_t* info) {
  ++originalCalls; originalArgument = info;
}
using rover_diagnostic_record::Header;
void boot(const char* id, int reset, uint8_t elfByte) {
  rover_diagnostics::started = false;
  rover_diagnostics::current = Header{};
  for (auto& value : application.app_elf_sha256) value = elfByte;
  rover_diagnostics::begin(id, reset);
}
DynamicJsonDocument status() {
  DynamicJsonDocument document(8192);
  rover_diagnostics::write(document.to<JsonObject>());
  assert(!document.overflowed());
  return document;
}
struct Region { panic_info_t info; XtExcFrame frame; } region{};
void validInput() {
  region = Region{};
  region.frame.pc = 0x42012344; region.frame.ps = 0x60025;
  region.frame.a0 = 0x82005678; region.frame.a1 = 0x3fc90000;
  region.frame.a15 = 0x12345678; region.frame.sar = 7;
  region.frame.exccause = PANIC_RSN_INTWDT_CPU1;
  region.frame.excvaddr = 0x2468; region.frame.lbeg = 0x42001234;
  region.frame.lend = 0x42001300; region.frame.lcount = 9;
  region.info.core = 1; region.info.exception = PANIC_EXCEPTION_IWDT;
  region.info.pseudo_excause = true; region.info.frame = &region.frame;
  region.info.addr = nullptr; // This is the actual SDK IWDT contract.
  testDramLow = reinterpret_cast<uintptr_t>(&region);
  testDramHigh = testDramLow + sizeof(region);
}
void callOriginalExactlyOnce(panic_info_t* info) {
  const unsigned before = originalCalls;
  __wrap_esp_panic_handler(info);
  assert(originalCalls == before + 1 && originalArgument == info);
}
int main() {
  using namespace rover_panic_record;
  using namespace rover_diagnostics;
  assert(internalSpan(0x1000, 112, 0x1000, 0x1070));
  assert(!internalSpan(0x1001, 112, 0x1000, 0x1080));
  assert(!internalSpan(0x1000, 113, 0x1000, 0x1070));
  assert(!internalSpan(std::numeric_limits<uintptr_t>::max()-3, 112, 0x1000, 0x2000));
  assert(!internalSpan(0, 112, 0x1000, 0x2000));
  assert(!internalSpan(0x1000, 112, 0x2000, 0x1000));

  boot("0123456789abcdef", ESP_RST_POWERON, 0x11);
  validInput();
  callOriginalExactlyOnce(nullptr);
  assert(panicRetained.committed == 0);
  callOriginalExactlyOnce(&region.info);
  const Record first = snapshot(panicRetained);
  const Header firstHeader = current;
  assert(valid(firstHeader, first));
  assert(first.core == 1 && first.registers[0] == 0x42012344);
  assert(first.registers[1] == 0x60025 && first.registers[2] == 0x82005678);
  assert(first.registers[3] == 0x3fc90000 && first.registers[17] == 0x12345678);
  assert(first.registers[19] == 6 && first.registers[23] == 9);
  region.frame.pc = 0x42000000;
  callOriginalExactlyOnce(&region.info);
  assert(snapshot(panicRetained).checksum == first.checksum);

  boot("fedcba9876543210", ESP_RST_INT_WDT, 0x22);
  auto report = status();
  assert(report["previous"]["panic"]["valid"] == true);
  assert(report["previous"]["panic"]["registers"]["pc"] == 0x42012344U);
  assert(report["previous"]["boot_id"] == "0123456789abcdef");
  assert(report["previous"]["elf_sha256"].as<std::string>() == std::string(64, '1'));
  assert(!valid(current, first)); // Never relabel a prior frame as this boot.
  assert(panicRetained.committed == 0 && panicBusy == 0 && panicArmed == 1);

  // Every rejected input still delegates to the unmodified SDK handler once.
  for (int failure = 0; failure != 7; ++failure) {
    validInput(); panicBusy = 0; panicRetained.committed = 0;
    switch (failure) {
      case 0: region.info.frame = nullptr; break;
      case 1: region.info.frame = reinterpret_cast<void*>(testDramHigh-4); break;
      case 2: region.info.frame = reinterpret_cast<void*>(testDramLow+1); break;
      case 3: region.info.core = 0; break; // Cause says CPU1.
      case 4: region.info.exception = PANIC_EXCEPTION_TWDT; break;
      case 5: region.info.pseudo_excause = false; break;
      case 6: panicArmed = 0; break;
    }
    callOriginalExactlyOnce(&region.info);
    assert(panicRetained.committed == 0);
    panicArmed = 1;
  }
  validInput(); panicBusy = 0;
  callOriginalExactlyOnce(&region.info);
  panicRetained.registers[0] ^= 1;
  boot("2222222233333333", ESP_RST_INT_WDT, 0x33);
  assert(status()["previous"]["panic"]["valid"] == false);
  validInput(); callOriginalExactlyOnce(&region.info);
  panicRetained.committed = 0;
  boot("4444444455555555", ESP_RST_INT_WDT, 0x44);
  assert(status()["previous"]["panic"]["valid"] == false);
  validInput(); callOriginalExactlyOnce(&region.info);
  boot("6666666677777777", ESP_RST_SW, 0x55);
  assert(status()["previous"]["panic"]["valid"] == false);
  boot("short", ESP_RST_INT_WDT, 0x66);
  assert(panicArmed == 0);
  std::cout << "Panic capture: actual hook delegation, validated frame/core, first-entry retention, RTC integrity and prior build/boot binding passed\n";
}
