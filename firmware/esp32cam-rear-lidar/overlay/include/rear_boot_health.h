#pragma once
#include <stdint.h>
#include <string.h>

namespace rear_boot_health {
enum class Action { wait, accept, rollback };

// The sensor task owns the attempt budget for the lifetime of this boot.
// Merely observing a stalled route never spends the trial's one attempt.
class StationReconnect {
 public:
    bool permitted(const char *trial, bool maintenance, bool start) {
        if (maintenance) return false;
        if (strcmp(trial, "pending") == 0) {
            if (trialAttempted) return false;
            if (start) trialAttempted = true;
            return true;
        }
        return strcmp(trial, "accepted") == 0 || strcmp(trial, "not_applicable") == 0 ||
               strcmp(trial, "unprotected") == 0;
    }

 private:
    bool trialAttempted = false;
};

class Trial {
 public:
    explicit Trial(uint32_t bootMs, bool requireImu = false)
        : started(bootMs), sampled(bootMs), requireImu(requireImu) {}

    Action observe(uint32_t now, bool station, uint32_t cameraAcks, uint32_t sensorPackets,
                   uint32_t quaternionSequence = 0) {
        if (now - started >= 120000) return Action::rollback;
        if (now - sampled < 5000) return Action::wait;
        sampled = now;
        if (!station) {
            camera = Progress(cameraAcks);
            sensors = Progress(sensorPackets);
            lastQuaternion = 0;
            return Action::wait;
        }
        // JPEG and sensor packets arrive on independent connections. Require
        // sustained and recent progress from each across their own intervals.
        const bool cameraReady = camera.observe(now, cameraAcks);
        const bool sensorsReady = sensors.observe(now, sensorPackets);
        const bool imuReady = !requireImu || (lastQuaternion != 0 && quaternionSequence > lastQuaternion);
        lastQuaternion = quaternionSequence;
        return cameraReady && sensorsReady && imuReady ? Action::accept : Action::wait;
    }

 private:
    class Progress {
     public:
        explicit Progress(uint32_t count = 0) : lastCount(count) {}

        bool observe(uint32_t now, uint32_t count) {
            if (count < lastCount || now - lastProgress > 15000) intervals = 0;
            if (count > lastCount) {
                lastProgress = now;
                ++intervals;
            }
            lastCount = count;
            return intervals >= 4 && now - lastProgress < 10000;
        }

     private:
        uint32_t lastCount, lastProgress = 0;
        unsigned intervals = 0;
    };

    uint32_t started, sampled;
    bool requireImu;
    Progress camera, sensors;
    uint32_t lastQuaternion = 0;
};
}
