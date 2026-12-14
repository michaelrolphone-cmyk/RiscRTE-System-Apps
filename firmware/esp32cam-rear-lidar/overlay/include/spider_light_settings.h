#pragma once

#include "camera_light_model.h"
#include <nvs.h>

namespace spider_light {
// One versioned NVS value keeps on/brightness/RGB from different updates
// from being restored together after power loss.
struct Settings {
    camera_light_model::State savedState;
    bool haveSavedState = false;
    esp_err_t storageError = ESP_OK;

    esp_err_t readSavedState() {
        nvs_handle_t handle;
        esp_err_t result = nvs_open("camera-light", NVS_READONLY, &handle);
        if (result == ESP_ERR_NVS_NOT_FOUND) return ESP_OK; // First boot.
        if (result != ESP_OK) return result;
        uint8_t record[6];
        size_t size = sizeof(record);
        result = nvs_get_blob(handle, "settings", record, &size);
        nvs_close(handle);
        if (result == ESP_ERR_NVS_NOT_FOUND) return ESP_OK;
        if (result != ESP_OK) return result;
        if (size != sizeof(record) || record[0] != 1 || record[1] > 1)
            return ESP_ERR_INVALID_STATE;
        savedState.on = record[1] == 1;
        savedState.brightness = record[2];
        savedState.rgb = {record[3], record[4], record[5]};
        haveSavedState = true;
        return ESP_OK;
    }

    esp_err_t saveAppliedState(const camera_light_model::State &state) {
        if (haveSavedState && camera_light_model::same(state, savedState)) return ESP_OK;
        nvs_handle_t handle;
        esp_err_t result = nvs_open("camera-light", NVS_READWRITE, &handle);
        if (result != ESP_OK) return result;
        const uint8_t record[] = {1, static_cast<uint8_t>(state.on), state.brightness,
                                  state.rgb.red, state.rgb.green, state.rgb.blue};
        result = nvs_set_blob(handle, "settings", record, sizeof(record));
        if (result == ESP_OK) result = nvs_commit(handle);
        nvs_close(handle);
        if (result == ESP_OK) {
            savedState = state;
            haveSavedState = true;
        } else {
            haveSavedState = false; // Storage may have accepted the write before a commit error.
        }
        return result;
    }
};
}
