#include "spider_light_settings.h"
#include <cassert>
#include <cstring>
#include <vector>

namespace {
std::vector<uint8_t> flash;
std::vector<uint8_t> staged;
unsigned commits = 0;
bool allowCommit = true;
}
esp_err_t nvs_open(const char *, nvs_open_mode_t mode, nvs_handle_t *handle) {
    *handle = 1;
    return mode == NVS_READONLY && flash.empty() ? ESP_ERR_NVS_NOT_FOUND : ESP_OK;
}
void nvs_close(nvs_handle_t) { staged.clear(); }
esp_err_t nvs_get_blob(nvs_handle_t, const char *, void *out, size_t *size) {
    if (flash.size() > *size) return ESP_ERR_INVALID_STATE;
    std::memcpy(out, flash.data(), flash.size());
    *size = flash.size();
    return ESP_OK;
}
esp_err_t nvs_set_blob(nvs_handle_t, const char *, const void *data, size_t size) {
    const auto *bytes = static_cast<const uint8_t *>(data);
    staged.assign(bytes, bytes + size);
    return ESP_OK;
}
esp_err_t nvs_commit(nvs_handle_t) {
    ++commits;
    if (!allowCommit) return ESP_ERR_INVALID_STATE;
    flash = staged;
    return ESP_OK;
}

int main() {
    spider_light::Settings first;
    assert(first.readSavedState() == ESP_OK && !first.haveSavedState);
    camera_light_model::State desired;
    desired.on = true;
    desired.brightness = 17;
    desired.rgb = {255, 32, 0};
    assert(first.saveAppliedState(desired) == ESP_OK);
    assert(first.saveAppliedState(desired) == ESP_OK && commits == 1);
    spider_light::Settings boot;
    assert(boot.readSavedState() == ESP_OK && boot.haveSavedState);
    assert(camera_light_model::same(desired, boot.savedState));
    allowCommit = false;
    desired.on = false;
    assert(boot.saveAppliedState(desired) != ESP_OK && !boot.haveSavedState);
    allowCommit = true;
    assert(boot.saveAppliedState(desired) == ESP_OK && commits == 3);
    spider_light::Settings later;
    assert(later.readSavedState() == ESP_OK && camera_light_model::same(desired, later.savedState));
    flash[0] = 2;
    spider_light::Settings corrupt;
    assert(corrupt.readSavedState() != ESP_OK && !corrupt.haveSavedState);
}
