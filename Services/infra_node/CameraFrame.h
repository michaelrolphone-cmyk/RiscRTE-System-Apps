#pragma once
#if __has_include(<RiscStillCameraV1.h>)
#include <RiscStillCameraV1.h>
#else
// Relay firmware also consumes Node.h with the pre-camera Runtime SDK.
// This declaration is the unmodified driver ABI from RiscRTE 889e0df0.
#include "LegacyCameraAbi.h"
#endif

// Product extension of the published v1 prefix. Existing consumers can still
// request the small identification JPEG through legacy.jpeg.
struct InfraCameraFrame {
    uint8_t* bytes;
    uint32_t length;
    uint16_t width, height;
};
struct InfraCameraApi {
    risc_still_camera_v1 legacy;
    // (0,0) selects the detected sensor maximum. Release successful results.
    bool (*capture)(uint16_t width, uint16_t height, InfraCameraFrame* out);
    bool (*upload)(const char* url, const char* bearer, const char* siteBearer, const InfraCameraFrame* frame);
    void (*release)(InfraCameraFrame* frame);
};
