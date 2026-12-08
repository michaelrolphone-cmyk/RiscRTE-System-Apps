#pragma once
#include "rover_diagnostic_record.h"
#include <cstddef>
#include <cstdint>

// Optional IWDT-only interrupted-context record. The SDK has selected one
// offending core and stalled its peer before entering our panic wrapper.
// Every helper used there must inline: the post-link guard rejects other calls.
#define ROVER_PANIC_INLINE inline __attribute__((always_inline))
namespace rover_panic_record {
constexpr uint32_t schema = 1, commit = 0x52504631U;
constexpr size_t registerCount = 24;
// Order: PC, PS, A0..A15, SAR, EXCCAUSE, EXCVADDR, LBEG, LEND, LCOUNT.
struct Record {
  uint32_t schema, binding, core, exception, pseudo;
  uint32_t registers[registerCount];
  uint32_t checksum, committed;
};
ROVER_PANIC_INLINE void barrier() {
#if defined(__XTENSA__)
  __asm__ __volatile__("memw" ::: "memory");
#else
  std::atomic_thread_fence(std::memory_order_seq_cst);
#endif
}
ROVER_PANIC_INLINE uint32_t mix(uint32_t hash, uint32_t value) {
  for (unsigned i = 0; i != 4; ++i) {
    hash = (hash ^ (value & 255U)) * 16777619U;
    value >>= 8;
  }
  return hash;
}
ROVER_PANIC_INLINE bool internalSpan(uintptr_t address, size_t bytes,
                                     uintptr_t lower, uintptr_t upper) {
  return lower < upper && bytes <= upper - lower && !(address & 3U) &&
         address >= lower && address <= upper - bytes;
}
ROVER_PANIC_INLINE bool watchdogContext(uint32_t core, uint32_t exception,
                                        uint32_t pseudo, uint32_t cause) {
  // Exact guarded IDF4.4.7 values: IWDT=1; pseudo causes CPU0=5, CPU1=6.
  return core < 2 && exception == 1 && pseudo == 1 && cause == 5 + core;
}
ROVER_PANIC_INLINE void capture(volatile Record& target, uint32_t binding,
                                uint32_t core, const uint32_t* registers) {
  target.committed = 0;
  barrier();
  uint32_t hash = mix(2166136261U, schema);
  target.schema = schema;
  target.binding = binding; hash = mix(hash, binding);
  target.core = core; hash = mix(hash, core);
  target.exception = 1; hash = mix(hash, 1);
  target.pseudo = 1; hash = mix(hash, 1);
  for (size_t i = 0; i != registerCount; ++i) {
    const uint32_t value = registers[i];
    target.registers[i] = value;
    hash = mix(hash, value);
  }
  target.checksum = hash;
  barrier();
  target.committed = commit;
  barrier();
}
inline Record snapshot(const volatile Record& rtc) {
  Record copy{};
  copy.schema = rtc.schema; copy.binding = rtc.binding;
  copy.core = rtc.core; copy.exception = rtc.exception; copy.pseudo = rtc.pseudo;
  for (size_t i = 0; i != registerCount; ++i) copy.registers[i] = rtc.registers[i];
  copy.checksum = rtc.checksum; copy.committed = rtc.committed;
  return copy;
}
inline bool valid(const rover_diagnostic_record::Header& header, const Record& r) {
  if (!rover_diagnostic_record::valid(header) || r.schema != schema ||
      r.committed != commit || r.binding != header.checksum ||
      !watchdogContext(r.core, r.exception, r.pseudo, r.registers[19])) return false;
  uint32_t hash = mix(2166136261U, r.schema);
  hash = mix(hash, r.binding); hash = mix(hash, r.core);
  hash = mix(hash, r.exception); hash = mix(hash, r.pseudo);
  for (auto value : r.registers) hash = mix(hash, value);
  return hash == r.checksum;
}
}

namespace rover_diagnostics {
extern volatile rover_panic_record::Record panicRetained;
extern volatile uint32_t panicArmed, panicBusy, panicBinding;
}
