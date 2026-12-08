#pragma once
#include <cstdint>
struct XtExcFrame {
  int32_t exit, pc, ps, a0, a1, a2, a3, a4, a5, a6, a7;
  int32_t a8, a9, a10, a11, a12, a13, a14, a15;
  int32_t sar, exccause, excvaddr, lbeg, lend, lcount, tmp0, tmp1, tmp2;
};
