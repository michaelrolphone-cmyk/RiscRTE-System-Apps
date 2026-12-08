#include "rover_diagnostics.h"
#include "rover_panic_record.h"
#include "rover_diagnostic_build.h"
#include <Arduino.h>
#include <esp_attr.h>
#include <esp_ota_ops.h>
#include <esp_system.h>

namespace rover_diagnostics {
RTC_NOINIT_ATTR volatile rover_panic_record::Record panicRetained;
DRAM_ATTR volatile uint32_t panicArmed = 0, panicBusy = 0, panicBinding = 0;
namespace {
using namespace rover_diagnostic_record;
RTC_NOINIT_ATTR volatile Retained retained;
Retained previous{};
Header current{};
rover_panic_record::Record previousPanic{};
bool previousValid = false, started = false;
int resetReason = 0;
bool retainedReset(int reason) {
  return reason == ESP_RST_SW || reason == ESP_RST_PANIC ||
         reason == ESP_RST_INT_WDT || reason == ESP_RST_TASK_WDT ||
         reason == ESP_RST_WDT || reason == ESP_RST_DEEPSLEEP;
}
const char* phaseName(uint32_t phase) {
  switch (static_cast<Phase>(phase)) {
  case Phase::Idle: return "idle";
  case Phase::PanWrite: return "pan_ledc_write";
  case Phase::TiltWrite: return "tilt_ledc_write";
  case Phase::TofBus: return "tof_bus_begin";
  case Phase::TofInitialize: return "tof_initialize";
  case Phase::TofConnected: return "tof_is_connected";
  case Phase::TofReady: return "tof_is_data_ready";
  case Phase::TofRead: return "tof_get_ranging_data";
  case Phase::CameraGet: return "camera_fb_get";
  case Phase::CameraMetadata: return "camera_metadata";
  case Phase::CameraAllocate: return "camera_payload_allocate";
  case Phase::CameraSerialize: return "camera_metadata_serialize";
  case Phase::CameraCopy: return "camera_jpeg_copy";
  case Phase::CameraQueue: return "camera_mailbox";
  case Phase::CameraReturn: return "camera_fb_return";
  default: return "unknown";
  }
}
void writeIdentity(JsonObject out, const Header& header) {
  char boot[17], source[41], elf[65];
  formatHex(boot, header.boot, 2); formatHex(source, header.source, 5);
  formatHex(elf, header.elf, 8);
  // String values must be copied: these buffers are local to this function.
  out["boot_id"] = String(boot); out["source_revision"] = String(source);
  out["source_dirty"] = header.dirty != 0; out["elf_sha256"] = String(elf);
}
}
void begin(const char* bootId, int reason) {
  if (started) return;
  started = true; resetReason = reason;
  panicArmed = 0; panicBusy = 0;
  previous = snapshot(retained);
  previousPanic = rover_panic_record::snapshot(panicRetained);
  panicRetained.committed = 0; barrier();
  previousValid = retainedReset(reason) && valid(previous.header);
  // Missing/invalid build identity must not relabel old RTC records.
  if (!parseHex(bootId, current.boot, 2) ||
      !parseHex(ROVER_DIAGNOSTIC_SOURCE_REVISION, current.source, 5)) {
    retained.header.committed = 0; barrier(); return;
  }
  current.dirty = ROVER_DIAGNOSTIC_SOURCE_DIRTY ? 1 : 0;
  const esp_app_desc_t* description = esp_ota_get_app_description();
  for (size_t i = 0; i != 8; ++i) {
    uint32_t word = 0;
    for (size_t j = 0; j != 4; ++j)
      word = (word << 8) | description->app_elf_sha256[i * 4 + j];
    current.elf[i] = word;
  }
  initialize(retained, current);
  current = snapshot(retained).header;
  panicBinding = current.checksum;
  barrier(); panicArmed = 1;
}
void mark(Lane lane, Phase phase, int32_t arg0, int32_t arg1) {
  rover_diagnostic_record::mark(retained, lane, phase,
                               static_cast<uint32_t>(arg0), static_cast<uint32_t>(arg1));
}
void write(JsonObject out) {
  out["schema"] = "rover.gimbal.diagnostics/1";
  out["interpretation"] = "last_completed_marker_not_causal_backtrace";
  JsonObject now = out.createNestedObject("current");
  now["valid"] = valid(current);
  if (valid(current)) writeIdentity(now, current);
  JsonObject prior = out.createNestedObject("previous");
  prior["valid"] = previousValid;
  if (!previousValid) {
    prior["reason"] = retainedReset(resetReason) ? "rtc_integrity_unavailable" : "reset_does_not_qualify_rtc";
    return;
  }
  writeIdentity(prior, previous.header);
  prior["reset_reason_code"] = resetReason;
  // This describes why the recorded boot ended, not why it originally began.
  prior["reset_reason"] = resetReason == ESP_RST_INT_WDT ? "interrupt_watchdog" :
                          resetReason == ESP_RST_TASK_WDT ? "task_watchdog" :
                          resetReason == ESP_RST_PANIC ? "panic" :
                          resetReason == ESP_RST_SW ? "software" :
                          resetReason == ESP_RST_DEEPSLEEP ? "deep_sleep" : "watchdog";
  JsonObject panic = prior.createNestedObject("panic");
  const bool panicValid = resetReason == ESP_RST_INT_WDT &&
                          rover_panic_record::valid(previous.header, previousPanic);
  panic["valid"] = panicValid;
  if (panicValid) {
    panic["schema"] = "rover.panic.context/1";
    panic["interpretation"] = "interrupted_cpu_context_not_complete_backtrace";
    panic["core"] = previousPanic.core;
    panic["exception"] = "interrupt_watchdog";
    panic["pseudo_excause"] = true;
    constexpr const char* registers[] = {
      "pc", "ps", "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7",
      "a8", "a9", "a10", "a11", "a12", "a13", "a14", "a15", "sar",
      "exccause", "excvaddr", "lbeg", "lend", "lcount"
    };
    JsonObject values = panic.createNestedObject("registers");
    for (size_t i = 0; i != rover_panic_record::registerCount; ++i)
      values[registers[i]] = previousPanic.registers[i];
  } else {
    panic["reason"] = resetReason == ESP_RST_INT_WDT ?
      "unwritten_torn_or_unqualified_panic_record" : "reset_is_not_interrupt_watchdog";
  }
  constexpr const char* names[] = {"gimbal", "tof", "camera"};
  JsonObject lanes = prior.createNestedObject("lanes");
  for (size_t i = 0; i != laneCount; ++i) {
    JsonObject slot = lanes.createNestedObject(names[i]);
    const Entry& entry = previous.lanes[i];
    const bool qualified = valid(previous.header, i, entry);
    slot["valid"] = qualified;
    if (!qualified) { slot["reason"] = "unwritten_or_torn_record"; continue; }
    slot["phase"] = phaseName(entry.phase); slot["sequence"] = entry.sequence;
    slot["arg0"] = static_cast<int32_t>(entry.arg0); slot["arg1"] = static_cast<int32_t>(entry.arg1);
  }
}
}
