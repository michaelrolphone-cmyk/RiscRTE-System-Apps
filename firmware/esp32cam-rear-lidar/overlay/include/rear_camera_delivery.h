#pragma once
#include <stdint.h>

namespace rear_camera_delivery {
// A JPEG remains in flight until the authenticated receiver accepts that exact
// frame. New captures continue to replace the unsent frame in the mailbox.
class Window {
 public:
    void reset(uint32_t now) { pending = 0; since = now; }
    bool begin(uint64_t capture, uint32_t now) {
        if (!capture || pending) return false;
        pending = capture;
        since = now;
        return true;
    }
    bool acknowledge(uint64_t capture) {
        if (!capture || capture != pending) return false;
        pending = 0;
        return true;
    }
    bool expired(uint32_t now, bool ready) const {
        return (pending || !ready) && now - since >= 8000;
    }
    uint64_t capture() const { return pending; }

 private:
    uint64_t pending = 0;
    uint32_t since = 0;
};
}
