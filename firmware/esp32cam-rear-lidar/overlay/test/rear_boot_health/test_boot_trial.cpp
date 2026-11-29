#include <assert.h>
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
