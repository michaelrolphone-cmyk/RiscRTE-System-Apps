#pragma once
#include <stdint.h>

namespace stream_station {
struct Lanes {
    uint32_t sensorDials, cameraDials, sensorConnections, cameraConnections, sensorPackets, cameraAcks;
    bool sensorConnected, cameraConnected;
    uint32_t stationDisconnects;
};

// Runs on the sensor worker. A failed dial is a WebSocket event from the
// configured ingress, not a missing camera frame or an idle sensor.
class Recovery {
public:
    bool observe(uint32_t now, uint32_t routeRevision, bool eligible, const Lanes &lanes) {
        if (!initialized || revision != routeRevision) {
            initialized = true;
            revision = routeRevision;
            backoff = 0;
            resetWitness(now, lanes);
            armed = eligible;
            return false;
        }
        // Clear the backoff only after BOTH application lanes made progress.
        if (backoff && lanes.sensorPackets != atReset.sensorPackets && lanes.cameraAcks != atReset.cameraAcks)
            backoff = 0;
        const bool reached = lanes.sensorConnected || lanes.cameraConnected ||
            lanes.sensorConnections != baseline.sensorConnections || lanes.cameraConnections != baseline.cameraConnections ||
            lanes.sensorPackets != baseline.sensorPackets || lanes.cameraAcks != baseline.cameraAcks;
        if (!eligible || reached || !armed || lanes.stationDisconnects != baseline.stationDisconnects) {
            resetWitness(now, lanes);
            armed = eligible && !reached;
            return false;
        }
        // An old burst on a lane that is now inactive cannot count against a
        // later outage on the other lane. Allow the normal slow dial timeout.
        if (now - lastSensorDial > 60000) baseline.sensorDials = previousSensorDials;
        if (now - lastCameraDial > 60000) baseline.cameraDials = previousCameraDials;
        if (lanes.sensorDials != previousSensorDials) lastSensorDial = now;
        if (lanes.cameraDials != previousCameraDials) lastCameraDial = now;
        previousSensorDials = lanes.sensorDials;
        previousCameraDials = lanes.cameraDials;
        if (now - started < 30000 || now - lastReset < backoff ||
            lanes.sensorDials - baseline.sensorDials < 3 || lanes.cameraDials - baseline.cameraDials < 3)
            return false;
        atReset = lanes;
        lastReset = now;
        backoff = backoff == 0 ? 60000 : (backoff < 480000 ? backoff * 2 : 900000);
        resetWitness(now, lanes);
        return true;
    }

    uint32_t cooldownMs() const { return backoff; }

private:
    void resetWitness(uint32_t now, const Lanes &lanes) {
        started = now;
        baseline = lanes;
        previousSensorDials = lanes.sensorDials;
        previousCameraDials = lanes.cameraDials;
        lastSensorDial = lastCameraDial = now;
    }
    Lanes baseline{}, atReset{};
    uint32_t previousSensorDials = 0, previousCameraDials = 0, lastSensorDial = 0, lastCameraDial = 0;
    uint32_t started = 0, lastReset = 0, backoff = 0, revision = 0;
    bool armed = false, initialized = false;
};
}
