#pragma once
#include <atomic>
#include <cstddef>
#include <cstdint>

// Fixed RTC records, with one owner per lane. No allocation, clock, I/O or
// synchronization primitive is used by mark(). Runtime gimbal writers already
// hold the existing servo mutex; the other lanes each have one task owner.
namespace rover_diagnostic_record {
constexpr uint32_t schema = 1, commit = 0x52444731U;
constexpr size_t laneCount = 3;
enum class Lane : uint32_t { Gimbal, Tof, Camera };
enum class Phase : uint32_t {
  Idle = 1, PanWrite = 2, TiltWrite = 3,
  TofBus = 10, TofInitialize = 11, TofConnected = 12,
  TofReady = 13, TofRead = 14,
  CameraGet = 20, CameraMetadata = 21, CameraAllocate = 22,
  CameraSerialize = 23, CameraCopy = 24, CameraQueue = 25, CameraReturn = 26,
};
struct Header {
  uint32_t schema, boot[2], source[5], dirty, elf[8], checksum, committed;
};
struct Entry {
  uint32_t sequence, phase, arg0, arg1, checksum, committed;
};
struct Retained { Header header; Entry lanes[laneCount]; };

inline void barrier() {
#if defined(__XTENSA__)
  __asm__ __volatile__("memw" ::: "memory");
#else
  std::atomic_thread_fence(std::memory_order_seq_cst);
#endif
}
inline uint32_t mix(uint32_t hash, uint32_t value) {
  // Hash explicit words, not struct padding or pointer representations.
  for (unsigned i = 0; i != 4; ++i) {
    hash = (hash ^ (value & 255U)) * 16777619U;
    value >>= 8;
  }
  return hash;
}
inline uint32_t checksum(const Header& h) {
  uint32_t hash = mix(2166136261U, h.schema);
  for (auto word : h.boot) hash = mix(hash, word);
  for (auto word : h.source) hash = mix(hash, word);
  hash = mix(hash, h.dirty);
  for (auto word : h.elf) hash = mix(hash, word);
  return hash;
}
inline uint32_t checksum(uint32_t headerHash, size_t lane, const Entry& e) {
  uint32_t hash = mix(headerHash, static_cast<uint32_t>(lane));
  hash = mix(hash, e.sequence); hash = mix(hash, e.phase);
  hash = mix(hash, e.arg0); return mix(hash, e.arg1);
}
inline bool valid(const Header& h) {
  return h.committed == commit && h.schema == schema && h.dirty <= 1 &&
         (h.boot[0] || h.boot[1]) && checksum(h) == h.checksum;
}
inline bool validPhase(size_t lane, uint32_t phase) {
  return phase == 1 || (lane == 0 && phase >= 2 && phase <= 3) ||
         (lane == 1 && phase >= 10 && phase <= 14) ||
         (lane == 2 && phase >= 20 && phase <= 26);
}
inline bool valid(const Header& h, size_t lane, const Entry& e) {
  return valid(h) && lane < laneCount && e.committed == commit &&
         e.sequence && validPhase(lane, e.phase) &&
         checksum(h.checksum, lane, e) == e.checksum;
}
inline void initialize(volatile Retained& rtc, Header header) {
  // Invalidate the old header BEFORE clearing slots. A reset at any point
  // before the final commit cannot associate an old slot with the new boot.
  rtc.header.committed = 0; barrier();
  for (size_t i = 0; i != laneCount; ++i) {
    rtc.lanes[i].committed = 0; rtc.lanes[i].sequence = 0;
    rtc.lanes[i].phase = 0; rtc.lanes[i].arg0 = 0;
    rtc.lanes[i].arg1 = 0; rtc.lanes[i].checksum = 0;
  }
  header.schema = schema; header.checksum = checksum(header);
  rtc.header.schema = header.schema;
  for (size_t i = 0; i != 2; ++i) rtc.header.boot[i] = header.boot[i];
  for (size_t i = 0; i != 5; ++i) rtc.header.source[i] = header.source[i];
  rtc.header.dirty = header.dirty;
  for (size_t i = 0; i != 8; ++i) rtc.header.elf[i] = header.elf[i];
  rtc.header.checksum = header.checksum; barrier();
  rtc.header.committed = commit; barrier();
}
inline void mark(volatile Retained& rtc, Lane lane, Phase phase,
                 uint32_t arg0, uint32_t arg1) {
  const size_t index = static_cast<size_t>(lane);
  if (index >= laneCount || rtc.header.committed != commit) return;
  volatile Entry& target = rtc.lanes[index];
  uint32_t sequence = target.sequence + 1U;
  if (!sequence) sequence = 1;
  const Entry entry{sequence, static_cast<uint32_t>(phase), arg0, arg1, 0, 0};
  target.committed = 0; barrier();
  target.sequence = entry.sequence; target.phase = entry.phase;
  target.arg0 = entry.arg0; target.arg1 = entry.arg1;
  target.checksum = checksum(rtc.header.checksum, index, entry); barrier();
  target.committed = commit; barrier();
}
inline Retained snapshot(const volatile Retained& rtc) {
  // Called once before any task/servo is started; never races mark().
  Retained copy{};
  copy.header.schema = rtc.header.schema;
  for (size_t i = 0; i != 2; ++i) copy.header.boot[i] = rtc.header.boot[i];
  for (size_t i = 0; i != 5; ++i) copy.header.source[i] = rtc.header.source[i];
  copy.header.dirty = rtc.header.dirty;
  for (size_t i = 0; i != 8; ++i) copy.header.elf[i] = rtc.header.elf[i];
  copy.header.checksum = rtc.header.checksum;
  copy.header.committed = rtc.header.committed;
  for (size_t i = 0; i != laneCount; ++i) {
    const volatile Entry& e = rtc.lanes[i];
    copy.lanes[i] = {e.sequence, e.phase, e.arg0, e.arg1, e.checksum, e.committed};
  }
  return copy;
}
inline bool parseHex(const char* text, uint32_t* words, size_t count) {
  if (!text) return false;
  for (size_t i = 0; i != count; ++i) {
    uint32_t word = 0;
    for (unsigned j = 0; j != 8; ++j) {
      const char c = *text++;
      const int nibble = c >= '0' && c <= '9' ? c - '0' :
                         c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
      if (nibble < 0) return false;
      word = (word << 4) | static_cast<uint32_t>(nibble);
    }
    words[i] = word;
  }
  return *text == '\0';
}
inline void formatHex(char* text, const uint32_t* words, size_t count) {
  constexpr char digits[] = "0123456789abcdef";
  for (size_t i = 0; i != count; ++i)
    for (unsigned j = 0; j != 8; ++j)
      *text++ = digits[(words[i] >> (28 - 4 * j)) & 15U];
  *text = '\0';
}
}
