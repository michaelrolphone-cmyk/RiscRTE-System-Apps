#include "stream_station_recovery.h"
#include "rear_boot_health.h"
#include "rear_camera_delivery.h"
#include <cassert>
#include <cstdint>

int main() {
    using stream_station::Recovery;
    using stream_station::Lanes;
    // Counters are the two installed WebSocket callbacks, including their
    // pre-outage history. Advance virtual time through repeated failed dials.
    Lanes lanes{29, 181, 8, 9, 120, 64, false, false, 0};
    Recovery guard;
    unsigned resets = 0;
    for (uint32_t t = 0; t <= 300000; t += 1000) {
        if (t && t % 5000 == 0) { ++lanes.sensorDials; ++lanes.cameraDials; }
        if (guard.observe(t, 1, true, lanes)) {
            ++resets;
            if (resets == 1) assert(t == 30000 && guard.cooldownMs() == 60000);
            if (resets == 2) assert(t == 90000 && guard.cooldownMs() == 120000);
            if (resets == 3) assert(t == 210000 && guard.cooldownMs() == 240000);
        }
    }
    assert(resets == 3);
    // The reassociated station can send a real sensor packet and receive a
    // camera ACK. One lane alone must not clear the outage backoff.
    ++lanes.sensorPackets;
    ++lanes.sensorConnections;
    lanes.sensorConnected = true;
    assert(!guard.observe(301000, 1, true, lanes));
    assert(guard.cooldownMs() == 240000);
    ++lanes.cameraAcks;
    ++lanes.cameraConnections;
    lanes.cameraConnected = true;
    assert(!guard.observe(302000, 1, true, lanes));
    assert(guard.cooldownMs() == 0);

    Recovery isolated;
    Lanes single{};
    for (uint32_t t = 0; t <= 120000; t += 1000) {
        ++single.cameraDials;
        assert(!isolated.observe(t, 1, true, single)); // idle sensor lane
    }
    single.sensorConnected = true;
    for (uint32_t t = 121000; t <= 200000; t += 1000) {
        ++single.sensorDials; ++single.cameraDials;
        assert(!isolated.observe(t, 1, true, single));
    }
    single.sensorConnected = false;
    // No outage evidence survives an OTA trial, transfer, missing route, or
    // loss of station association. An entirely new window is required after.
    for (uint32_t t = 201000; t <= 300000; t += 1000) {
        ++single.sensorDials; ++single.cameraDials;
        assert(!isolated.observe(t, 1, false, single));
    }
    assert(!isolated.observe(301000, 1, true, single));
    single.sensorDials += 10; single.cameraDials += 10;
    assert(!isolated.observe(329000, 1, true, single));
    // Reconfiguring the ingress also discards both earlier dial counts.
    assert(!isolated.observe(331000, 2, true, single));
    assert(!isolated.observe(364000, 2, true, single));
    single.sensorDials += 3; single.cameraDials += 3;
    assert(isolated.observe(365000, 2, true, single));

    Recovery disjoint;
    Lanes burst{};
    assert(!disjoint.observe(0, 2, true, burst));
    burst.sensorDials = 5;
    assert(!disjoint.observe(5000, 2, true, burst));
    burst.cameraDials = 6;
    assert(!disjoint.observe(90000, 2, true, burst));
    // Even a brief STA loss between polls invalidates the previous evidence.
    burst.stationDisconnects++;
    burst.sensorDials += 5;
    assert(!disjoint.observe(91000, 2, true, burst));
    assert(!disjoint.observe(130000, 2, true, burst));

    // A pending image gets one normal-mode reassociation after two failing
    // lanes. Neither the attempt nor a reconnection relaxes its boot deadline.
    Recovery trialRecovery;
    rear_boot_health::StationReconnect gate;
    rear_boot_health::Trial trial(0, true);
    Lanes trialLanes{};
    unsigned trialAttempts = 0;
    assert(!gate.permitted("pending", true, true)); // active OTA never spends the budget
    for (uint32_t t = 0; t <= 120000; t += 1000) {
        if (t && t % 5000 == 0) { ++trialLanes.sensorDials; ++trialLanes.cameraDials; }
        const bool allowed = gate.permitted("pending", false, false);
        if (trialRecovery.observe(t, 1, allowed, trialLanes)) {
            assert(gate.permitted("pending", false, true));
            assert(t == 30000);
            ++trialAttempts;
        }
        const auto result = trial.observe(t, true, 0, 0, 0);
        assert(result == (t < 120000 ? rear_boot_health::Action::wait : rear_boot_health::Action::rollback));
    }
    assert(trialAttempts == 1);
    assert(!gate.permitted("pending", false, true));
    assert(!gate.permitted("rollback", false, true));
    assert(!gate.permitted("accepted", true, true));
    assert(gate.permitted("accepted", false, true));
    assert(gate.permitted("accepted", false, true));

    rear_camera_delivery::Window delivery;
    const uint32_t connectedAt = UINT32_MAX - 3999u;
    delivery.reset(connectedAt);
    assert(!delivery.expired(connectedAt + 7999, false));
    assert(delivery.expired(connectedAt + 8000, false));
    assert(!delivery.expired(connectedAt + 8000, true));
    assert(delivery.begin(200, 10000));
    assert(!delivery.begin(201, 10001)); // Never queue another JPEG behind an unacknowledged one.
    assert(!delivery.acknowledge(199)); // Late ACK from the prior session.
    assert(!delivery.expired(17999, true));
    assert(delivery.expired(18000, true));
    delivery.reset(18001);
    assert(!delivery.acknowledge(200));
    assert(delivery.begin(202, 18002));
    assert(delivery.acknowledge(202));
    assert(!delivery.expired(30000, true));
    assert(delivery.begin(203, 30000));

    Recovery wrapping;
    Lanes rolled{};
    const uint32_t start = UINT32_MAX - 14999u;
    assert(!wrapping.observe(start, 1, true, rolled));
    rolled.sensorDials = rolled.cameraDials = 5;
    assert(wrapping.observe(start + 30000u, 1, true, rolled));
}
