#pragma once

namespace rear_pins {
constexpr int peerTx = 38;

#ifdef REAR_BNO_RESET_GPIO38
constexpr int bnoReset = 38;
constexpr bool peerUartEnabled = false;
#else
constexpr int bnoReset = 46;
constexpr bool peerUartEnabled = true;
#endif

static_assert(!peerUartEnabled || bnoReset != peerTx,
              "The BNO reset output and peer UART TX cannot share a GPIO.");
}
