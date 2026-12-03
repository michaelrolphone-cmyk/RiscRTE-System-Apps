#include <assert.h>
#include <initializer_list>
#include <stdint.h>
#include "rear_boot_health.h"

using rear_boot_health::Action;
using rear_boot_health::Trial;

int main() {
    Trial healthy(0);
    for (uint32_t i = 1; i < 4; ++i)
        assert(healthy.observe(i * 5000, true, i, i) == Action::wait);
    assert(healthy.observe(20000, true, 4, 4) == Action::accept);

    Trial stalledCamera(0), stalledSensors(0), disconnected(0);
    for (uint32_t i = 1; i < 24; ++i) {
        assert(stalledCamera.observe(i * 5000, true, 0, i) == Action::wait);
        assert(stalledSensors.observe(i * 5000, true, i, 0) == Action::wait);
        assert(disconnected.observe(i * 5000, false, i, i) == Action::wait);
    }
    assert(stalledCamera.observe(120000, true, 0, 24) == Action::rollback);
    assert(stalledSensors.observe(120000, true, 24, 0) == Action::rollback);
    assert(disconnected.observe(120000, false, 24, 24) == Action::rollback);

    Trial staggered(0, true);
    for (uint32_t i = 1; i < 18; ++i) {
        const uint32_t camera = i / 2;
        const uint32_t sensors = i > 10 ? (i - 9) / 2 : 0;
        const uint32_t sequence = i < 17 ? i : 0;
        assert(staggered.observe(i * 5000, true, camera, sensors, sequence) == Action::wait);
    }
    assert(staggered.observe(90000, true, 9, 4, 18) == Action::wait);
    assert(staggered.observe(95000, true, 9, 5, 19) == Action::accept);

    Trial staleCamera(0, true), stalledImu(0, true);
    for (uint32_t i = 1; i < 24; ++i) {
        const uint32_t camera = i < 4 ? i : 3;
        const uint32_t sensors = i > 5 ? i - 5 : 0;
        assert(staleCamera.observe(i * 5000, true, camera, sensors, i) == Action::wait);
        assert(stalledImu.observe(i * 5000, true, i, i, 7) == Action::wait);
    }
    assert(staleCamera.observe(120000, true, 3, 19, 24) == Action::rollback);
    assert(stalledImu.observe(120000, true, 24, 24, 7) == Action::rollback);

    // Field startup: sparse JPEG ACKs begin at 94.3s and the first
    // identified fresh BNO quaternion appears at 100s. Sample the actual
    // counters at the worker's 250ms cadence, including timer rollover.
    for (uint32_t origin : {uint32_t(0), UINT32_MAX - 60000u}) {
        Trial late(origin, true);
        for (uint32_t elapsed = 250; elapsed <= 125000; elapsed += 250) {
            const uint32_t camera = (elapsed >= 94300) + (elapsed >= 103100) +
                                    (elapsed >= 113900) + (elapsed >= 124200);
            const uint32_t imu = elapsed >= 100000 ? 1 + (elapsed - 100000) / 250 : 0;
            const Action action = late.observe(origin + elapsed, true, camera, elapsed / 200, imu);
            assert(action == (elapsed == 125000 ? Action::accept : Action::wait));
        }
    }
    // Two recent advances per stream can earn more observation time, never
    // acceptance. No progress during that period must still roll back at 150s.
    Trial bounded(0, true), noCamera(0, true), noSensors(0, true), staleImu(0, true);
    Trial unqualified(0, true), noImuProfile(0), stationLost(0, true), imuLost(0, true);
    for (uint32_t t = 5000; t < 120000; t += 5000) {
        const uint32_t sparse = (t >= 110000) + (t >= 115000);
        const uint32_t imu = t >= 100000 ? 1 + (t - 100000) / 5000 : 0;
        assert(bounded.observe(t, true, sparse, sparse, imu) == Action::wait);
        assert(noCamera.observe(t, true, 0, sparse, imu) == Action::wait);
        assert(noSensors.observe(t, true, sparse, 0, imu) == Action::wait);
        assert(staleImu.observe(t, true, sparse, sparse, t <= 105000 ? imu : 2) == Action::wait);
        assert(unqualified.observe(t, true, t >= 115000, sparse, imu) == Action::wait);
        assert(noImuProfile.observe(t, true, sparse, sparse) == Action::wait);
        assert(stationLost.observe(t, true, sparse, sparse, imu) == Action::wait);
        assert(imuLost.observe(t, true, sparse, sparse, imu) == Action::wait);
    }
    assert(noCamera.observe(120000, true, 1, 3, 5) == Action::rollback);
    assert(noSensors.observe(120000, true, 3, 1, 5) == Action::rollback);
    assert(staleImu.observe(120000, true, 3, 3, 2) == Action::rollback);
    assert(unqualified.observe(120000, true, 2, 3, 5) == Action::rollback);
    assert(noImuProfile.observe(120000, true, 3, 3) == Action::rollback);
    assert(stationLost.observe(120000, false, 3, 3, 5) == Action::rollback);
    assert(imuLost.observe(120000, true, 3, 3, 0) == Action::rollback);
    for (uint32_t t = 120000; t < 150000; t += 5000)
        assert(bounded.observe(t, true, 2, 2, t / 5000) == Action::wait);
    assert(bounded.observe(150000, true, 100, 100, 30) == Action::rollback);

    Trial intermittent(UINT32_MAX - 8000);
    const uint32_t start = UINT32_MAX - 8000;
    assert(intermittent.observe(start + 5000, true, 1, 1) == Action::wait);
    assert(intermittent.observe(start + 10000, true, 2, 2) == Action::wait);
    assert(intermittent.observe(start + 15000, false, 2, 2) == Action::wait);
    assert(intermittent.observe(start + 20000, true, 3, 3) == Action::wait);
    assert(intermittent.observe(start + 25000, true, 4, 4) == Action::wait);
    assert(intermittent.observe(start + 30000, true, 5, 5) == Action::wait);
    assert(intermittent.observe(start + 34999, true, 6, 6) == Action::wait);
    assert(intermittent.observe(start + 35000, true, 6, 6) == Action::accept);
}
