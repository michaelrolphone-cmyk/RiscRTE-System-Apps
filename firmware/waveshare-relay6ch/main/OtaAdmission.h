#pragma once

#include "EnrollmentCrypto.h"
#include <atomic>

namespace RelayOta {
// The HTTP task requests custody. Only the control-loop owner can grant it,
// after draining outstanding requests and checking hardware and journal state.
enum class Gate { Idle, Requested, Held, Denied };
class Admission {
    std::atomic<Gate> state{Gate::Idle};
public:
    Gate get() const { return state.load(); }
    bool request() {
        Gate expected = Gate::Idle;
        return state.compare_exchange_strong(expected, Gate::Requested);
    }
    void inspect(bool physicalWork, bool settled) {
        if (!physicalWork && !settled) return;
        Gate expected = Gate::Requested;
        state.compare_exchange_strong(expected, physicalWork ? Gate::Denied : Gate::Held);
    }
    bool draining() const { return get() == Gate::Requested; }
    bool held() const { return get() == Gate::Held; }
    void release() { state.store(Gate::Idle); }
};

inline bool authenticate(const uint8_t key[32], const char* device, const char* challenge,
                         const char* nonce, size_t length, const char* digest, const char* signature) {
    uint8_t actual[32], supplied[32], image[32];
    if (strcmp(challenge, nonce) || !Infra::hexDecode(digest, image, sizeof(image)) ||
        !Infra::hexDecode(signature, supplied, sizeof(supplied))) return false;
    char message[192];
    int used = snprintf(message, sizeof(message), "relay6ch-ota-v1\n%s\n%s\n%zu\n%s\n",
                        device, nonce, length, digest);
    if (used <= 0 || size_t(used) >= sizeof(message)) return false;
    Infra::rawHmac(key, reinterpret_cast<const uint8_t*>(message), size_t(used), actual);
    return crypto_verify32(actual, supplied) == 0;
}
}
