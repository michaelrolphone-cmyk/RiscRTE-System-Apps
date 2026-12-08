#pragma once
#include <cstdint>
enum panic_exception_t {
  PANIC_EXCEPTION_DEBUG, PANIC_EXCEPTION_IWDT, PANIC_EXCEPTION_TWDT,
  PANIC_EXCEPTION_ABORT, PANIC_EXCEPTION_FAULT
};
using panic_info_dump_fn_t = void (*)(const void*);
struct panic_info_t {
  int core;
  panic_exception_t exception;
  const char *reason, *description;
  panic_info_dump_fn_t details, state;
  const void *addr, *frame;
  bool pseudo_excause;
};
