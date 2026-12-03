#include "RelayOta.h"
#include "OtaAdmission.h"
#include <esp_app_desc.h>
#include <esp_http_server.h>
#include <esp_log.h>
#include <esp_netif.h>
#include <esp_ota_ops.h>
#include <esp_partition.h>
#include <esp_random.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <lwip/sockets.h>

namespace RelayOta {
namespace {
constexpr char Log[] = "relay-ota";
constexpr int64_t TrialUs = 120000000;
constexpr int64_t TransferUs = 180000000;
// The native provider can already own a 30-second request when the invitation
// arrives. Give it its existing timeout and bounded transport cleanup.
constexpr int64_t DrainUs = (Infra::ServiceRequestTimeoutMs + 5000LL) * 1000;
Admission gate;
std::atomic<bool> trial{false}, station{false};
esp_timer_handle_t trialTimer = nullptr;
httpd_handle_t server = nullptr;
const esp_partition_t* running = nullptr;
char device[32]{}, boot[33]{}, nonce[33]{}, runningDigest[65]{};
uint8_t key[32]{};
bool enrolled = false;
int64_t retryAt = 0, healthySince = 0;

// Single HTTP task owns the request, nonce and scratch buffer. The control
// loop only observes atomic custody states and never performs network I/O here.
uint8_t block[2048];
const char* lastUpdate = "none";
size_t flashBytes = 0;
int lastError = 0;

bool updateError(const char* reason, int error = 0) {
    lastUpdate = reason;
    lastError = error;
    return false;
}

void randomHex(char out[33]) {
    uint8_t bytes[16];
    esp_fill_random(bytes, sizeof(bytes));
    Infra::hexEncode(bytes, sizeof(bytes), out);
}

void rollback(void*) {
    if (!trial.load()) return;
    ESP_LOGE(Log, "unqualified trial; rebooting to fallback");
    esp_ota_mark_app_invalid_rollback_and_reboot();
    // Resetting a still-pending slot also makes the bootloader abandon it.
    esp_restart();
}

esp_err_t reply(httpd_req_t* req, const char* status, const char* json) {
    httpd_resp_set_status(req, status);
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "Connection", "close");
    httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
    // Close even when a denied POST has unread bytes.
    return ESP_FAIL;
}

esp_err_t status(httpd_req_t* req) {
    if (!station.load()) return reply(req, "503 Service Unavailable", "{\"error\":\"station_down\"}");
    const char* state = running->subtype == ESP_PARTITION_SUBTYPE_APP_FACTORY ? "factory" :
                        trial.load() ? "pending" : "accepted";
    char body[544];
    snprintf(body, sizeof(body),
        "{\"protocol\":1,\"device\":\"%s\",\"version\":\"%s\",\"boot_id\":\"%s\","
        "\"nonce\":\"%s\",\"partition\":\"%s\",\"app_sha256\":\"%s\","
        "\"trial\":\"%s\",\"enrolled\":%s,\"last_update\":\"%s\","
        "\"flash_bytes_written\":%zu,\"update_error_code\":%d}",
        device, esp_app_get_description()->version, boot, nonce, running->label,
        runningDigest, state, enrolled ? "true" : "false", lastUpdate, flashBytes, lastError);
    return reply(req, "200 OK", body);
}

template<size_t N>
bool header(httpd_req_t* req, const char* name, char (&value)[N]) {
    return httpd_req_get_hdr_value_len(req, name) == N-1 &&
           httpd_req_get_hdr_value_str(req, name, value, N) == ESP_OK;
}

bool receiveImage(httpd_req_t* req, const esp_partition_t* target, const uint8_t expected[32]) {
    esp_ota_handle_t handle;
    esp_err_t result = esp_ota_begin(target, OTA_WITH_SEQUENTIAL_WRITES, &handle);
    if (result != ESP_OK) return updateError("flash_begin_failed", result);
    lastUpdate = "receiving";
    dtls_sha256_ctx hash;
    dtls_sha256_init(&hash);
    size_t remaining = req->content_len;
    const int64_t deadline = esp_timer_get_time() + TransferUs;
    while (remaining && station.load() && esp_timer_get_time() < deadline) {
        size_t limit = remaining < sizeof(block) ? remaining : sizeof(block);
        int count = httpd_req_recv(req, reinterpret_cast<char*>(block), limit);
        if (count <= 0 || size_t(count) > limit) {
            esp_ota_abort(handle);
            return updateError("body_receive_failed", count);
        }
        result = esp_ota_write(handle, block, count);
        if (result != ESP_OK) {
            esp_ota_abort(handle);
            return updateError("flash_write_failed", result);
        }
        flashBytes += size_t(count);
        dtls_sha256_update(&hash, block, count);
        remaining -= count;
    }
    uint8_t received[32];
    dtls_sha256_final(received, &hash);
    if (remaining || crypto_verify32(received, expected) != 0) {
        esp_ota_abort(handle);
        return updateError(!remaining ? "digest_mismatch" :
                           !station.load() ? "station_lost" : "transfer_timeout");
    }
    // esp_ota_end validates the ESP image and invalidates the handle on every outcome.
    result = esp_ota_end(handle);
    if (result != ESP_OK) return updateError("invalid_image", result);
    esp_app_desc_t descriptor{};
    result = esp_ota_get_partition_description(target, &descriptor);
    if (result != ESP_OK) return updateError("unreadable_descriptor", result);
    if (strncmp(descriptor.project_name, esp_app_get_description()->project_name,
                sizeof(descriptor.project_name)) != 0) return updateError("wrong_project");
    result = esp_ota_set_boot_partition(target);
    if (result != ESP_OK) return updateError("slot_selection_failed", result);
    lastUpdate = "selected";
    return true;
}

esp_err_t update(httpd_req_t* req) {
    char proposed[33]{}, digest[65]{}, signature[65]{};
    const auto* target = esp_ota_get_next_update_partition(running);
    if (!enrolled || !station.load() || trial.load())
        return reply(req, "409 Conflict", "{\"error\":\"update_unavailable\"}");
    if (!target || target == running || !req->content_len || req->content_len > target->size)
        return reply(req, "413 Content Too Large", "{\"error\":\"image_size\"}");
    if (!header(req, "X-OTA-Nonce", proposed) || !header(req, "X-OTA-SHA256", digest) ||
        !header(req, "X-OTA-HMAC", signature) ||
        !authenticate(key, device, nonce, proposed, req->content_len, digest, signature))
        return reply(req, "403 Forbidden", "{\"error\":\"authorization\"}");

    // Consume an authorized challenge even if the board is currently busy.
    randomHex(nonce);
    lastUpdate = "awaiting_quiescence";
    flashBytes = 0;
    lastError = 0;
    if (!gate.request()) {
        lastUpdate = "busy";
        return reply(req, "409 Conflict", "{\"error\":\"busy\"}");
    }
    const int64_t deadline = esp_timer_get_time() + DrainUs;
    while (gate.draining() && station.load() && esp_timer_get_time() < deadline)
        vTaskDelay(pdMS_TO_TICKS(10));
    if (!gate.held()) {
        lastUpdate = !station.load() ? "station_lost" :
                     gate.get() == Gate::Denied ? "physical_work" : "drain_timeout";
        gate.release();
        return reply(req, "409 Conflict", "{\"error\":\"physical_work_or_busy\"}");
    }

    uint8_t expected[32];
    Infra::hexDecode(digest, expected, sizeof(expected));
    if (!receiveImage(req, target, expected)) {
        gate.release();
        return reply(req, "422 Unprocessable Content", "{\"error\":\"incomplete_or_invalid_image\"}");
    }
    // Keep custody after selecting the verified boot partition, even if the
    // client loses the final HTTP response. GET status on the new boot reconciles it.
    reply(req, "202 Accepted", "{\"accepted\":true}");
    vTaskDelay(pdMS_TO_TICKS(200));
    esp_restart();
    return ESP_FAIL;
}

bool listen() {
    auto* sta = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    struct ifreq iface{};
    if (!sta || esp_netif_get_netif_impl_name(sta, iface.ifr_name) != ESP_OK) return false;
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.server_port = 3233;
    cfg.if_name = &iface;
    cfg.stack_size = 6144;
    cfg.task_priority = 3;
    cfg.max_open_sockets = 2;
    cfg.max_uri_handlers = 2;
    cfg.max_req_hdr_len = 1024;
    cfg.max_uri_len = 64;
    cfg.recv_wait_timeout = 4;
    cfg.send_wait_timeout = 2;
    cfg.lru_purge_enable = true;
    httpd_handle_t candidate = nullptr;
    if (httpd_start(&candidate, &cfg) != ESP_OK) return false;
    httpd_uri_t endpoint{};
    endpoint.uri = "/api/ota";
    endpoint.method = HTTP_GET;
    endpoint.handler = status;
    esp_err_t result = httpd_register_uri_handler(candidate, &endpoint);
    if (result == ESP_OK) {
        endpoint.method = HTTP_POST;
        endpoint.handler = update;
        result = httpd_register_uri_handler(candidate, &endpoint);
    }
    if (result != ESP_OK) {
        httpd_stop(candidate);
        return false;
    }
    server = candidate;
    ESP_LOGI(Log, "station OTA ready on port 3233, enrolled=%d", int(enrolled));
    return true;
}
}

void armBootTrial() {
    running = esp_ota_get_running_partition();
    if (!running || running->subtype == ESP_PARTITION_SUBTYPE_APP_FACTORY) return;
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(running, &state) != ESP_OK ||
        state != ESP_OTA_IMG_PENDING_VERIFY) return;
    trial.store(true);
    esp_timer_create_args_t timer{};
    timer.callback = rollback;
    timer.name = "relay-trial";
    if (esp_timer_create(&timer, &trialTimer) != ESP_OK ||
        esp_timer_start_once(trialTimer, TrialUs) != ESP_OK) rollback(nullptr);
}

void start(const uint8_t mac[6]) {
    snprintf(device, sizeof(device), "relay6ch.%02x%02x%02x%02x%02x%02x",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    const auto* partition = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
        static_cast<esp_partition_subtype_t>(0x40), "ota_key");
    uint8_t record[40]{};
    if (partition && esp_partition_read(partition, 0, record, sizeof(record)) == ESP_OK &&
        memcmp(record, "R6OTA001", 8) == 0) {
        uint8_t any = 0, all = 0xff;
        for (size_t i = 8; i < sizeof(record); ++i) { any |= record[i]; all &= record[i]; }
        if (any && all != 0xff) {
            memcpy(key, record + 8, sizeof(key));
            enrolled = true;
        }
    }
    crypto_wipe(record, sizeof(record));
    uint8_t hash[32];
    if (running && esp_partition_get_sha256(running, hash) == ESP_OK)
        Infra::hexEncode(hash, sizeof(hash), runningDigest);
}

void tick(bool stationUp, bool localBootHealthy, bool physicalWork, bool settled) {
    station.store(stationUp);
    const int64_t now = esp_timer_get_time();
    if (stationUp && running && !server && now >= retryAt) {
        // Hardware RNG is seeded by the running Wi-Fi radio.
        if (!boot[0]) { randomHex(boot); randomHex(nonce); }
        if (!listen()) retryAt = now + 5000000;
    }
    if (trial.load()) {
        if (!stationUp || !localBootHealthy || !server || !enrolled || !runningDigest[0]) {
            healthySince = 0;
        } else if (!healthySince) {
            healthySince = now;
        } else if (now - healthySince >= 3000000 && esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
            trial.store(false);
            esp_timer_stop(trialTimer);
            esp_timer_delete(trialTimer);
            trialTimer = nullptr;
            ESP_LOGI(Log, "OTA boot accepted: station, OTA and local provider initialized");
        }
    }
    gate.inspect(physicalWork || !stationUp || trial.load(), settled);
}
bool held() { return gate.held(); }
bool draining() { return gate.draining(); }
bool pendingTrial() { return trial.load(); }
bool available() { return server && enrolled; }
}
