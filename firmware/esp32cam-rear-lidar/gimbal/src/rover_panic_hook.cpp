#include "rover_panic_record.h"
#include <esp_attr.h>
#include <esp_private/panic_internal.h>
#include <esp_private/panic_reason.h>
#include <soc/soc.h>
#include <xtensa/xtensa_context.h>

static_assert(PANIC_EXCEPTION_IWDT == 1, "Re-review panic exception ABI");
static_assert(PANIC_RSN_INTWDT_CPU0 == 5 && PANIC_RSN_INTWDT_CPU1 == 6,
              "Re-review watchdog pseudo causes");
static_assert(sizeof(XtExcFrame) == 112 && offsetof(XtExcFrame, pc) == 4 &&
              offsetof(XtExcFrame, exccause) == 80 &&
              offsetof(XtExcFrame, lcount) == 96, "Re-review S3 exception frame");

extern "C" void __real_esp_panic_handler(panic_info_t* info);
extern "C" void IRAM_ATTR __wrap_esp_panic_handler(panic_info_t* info) {
  using namespace rover_diagnostics;
  using namespace rover_panic_record;
  // No locks, clocks, allocation, logging, flash writes or stack walking.
  // Keep the first entry if panic handling itself faults/re-enters.
  if (panicArmed && !panicBusy &&
      internalSpan(reinterpret_cast<uintptr_t>(info), sizeof(*info),
                   SOC_DRAM_LOW, SOC_DRAM_HIGH)) {
    panicBusy = 1;
    const XtExcFrame* frame = static_cast<const XtExcFrame*>(info->frame);
    if (internalSpan(reinterpret_cast<uintptr_t>(frame), sizeof(*frame),
                     SOC_DRAM_LOW, SOC_DRAM_HIGH) &&
        watchdogContext(static_cast<uint32_t>(info->core),
                        static_cast<uint32_t>(info->exception),
                        static_cast<uint32_t>(info->pseudo_excause),
                        static_cast<uint32_t>(frame->exccause))) {
      // info->addr is NOT populated for the SDK's IWDT pseudo exception.
      const uint32_t words[registerCount] = {
        static_cast<uint32_t>(frame->pc), static_cast<uint32_t>(frame->ps),
        static_cast<uint32_t>(frame->a0), static_cast<uint32_t>(frame->a1),
        static_cast<uint32_t>(frame->a2), static_cast<uint32_t>(frame->a3),
        static_cast<uint32_t>(frame->a4), static_cast<uint32_t>(frame->a5),
        static_cast<uint32_t>(frame->a6), static_cast<uint32_t>(frame->a7),
        static_cast<uint32_t>(frame->a8), static_cast<uint32_t>(frame->a9),
        static_cast<uint32_t>(frame->a10), static_cast<uint32_t>(frame->a11),
        static_cast<uint32_t>(frame->a12), static_cast<uint32_t>(frame->a13),
        static_cast<uint32_t>(frame->a14), static_cast<uint32_t>(frame->a15),
        static_cast<uint32_t>(frame->sar), static_cast<uint32_t>(frame->exccause),
        static_cast<uint32_t>(frame->excvaddr), static_cast<uint32_t>(frame->lbeg),
        static_cast<uint32_t>(frame->lend), static_cast<uint32_t>(frame->lcount)
      };
      capture(panicRetained, panicBinding, static_cast<uint32_t>(info->core), words);
    }
  }
  // Always preserve the SDK's handling, reset reason and debug-return behavior.
  // The windowed Xtensa ABI may emit call+return instead of a tail jump.
  __real_esp_panic_handler(info);
}
