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
        const uint32_t age = now - started;
        if (age >= 150000) return Action::rollback;
        if (age >= 120000 && !extended) {
            // Only the required-BNO field image can earn one bounded grace
            // period. Use evidence from before the absolute cutoff; counters
            // observed for the first time after a stalled task do not qualify.
            if (!requireImu || !station || !camera.recent(now) || !sensors.recent(now) ||
                !imuAdvanced || !lastQuaternion || quaternionSequence < lastQuaternion ||
                now - lastImuProgress >= 10000)
                return Action::rollback;
            extended = true;
        }
        if (now - sampled < 5000) return Action::wait;
        sampled = now;
        if (!station) {
            camera = Progress(cameraAcks);
            sensors = Progress(sensorPackets);
            lastQuaternion = 0;
            imuAdvanced = false;
            return Action::wait;
        }
        // JPEG and sensor packets arrive on independent connections. Require
        // sustained and recent progress from each across their own intervals.
        const bool cameraReady = camera.observe(now, cameraAcks);
        const bool sensorsReady = sensors.observe(now, sensorPackets);
        const bool advanced = lastQuaternion != 0 && quaternionSequence > lastQuaternion;
        if (advanced) {
            imuAdvanced = true;
            lastImuProgress = now;
        } else if (!quaternionSequence || quaternionSequence < lastQuaternion) {
            imuAdvanced = false;
        }
        lastQuaternion = quaternionSequence;
        return cameraReady && sensorsReady && (!requireImu || advanced) ? Action::accept : Action::wait;
    }

 private:
    class Progress {
     public:
        explicit Progress(uint32_t count = 0) : lastCount(count) {}

        bool recent(uint32_t now) const {
            return intervals >= 2 && now - lastProgress < 10000;
        }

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
    uint32_t lastQuaternion = 0, lastImuProgress = 0;
    bool imuAdvanced = false, extended = false;
};
}
