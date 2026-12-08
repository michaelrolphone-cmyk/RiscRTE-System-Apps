// Independently paced JPEG connection. Socket I/O never runs on the sensor worker.
// Capture on the Arduino loop to serialize with camera initialization and OTA.
#ifdef ROVER_GIMBAL
#define CAMERA_DIAGNOSTIC(phase) rover_diagnostics::mark(rover_diagnostics::Lane::Camera, rover_diagnostics::Phase::phase)
#else
#define CAMERA_DIAGNOSTIC(phase) ((void)0)
#endif
#ifndef CAMERA_SOCKET_YIELD_BETWEEN_FRAGMENTS
#define CAMERA_SOCKET_YIELD_BETWEEN_FRAGMENTS false
#endif
struct CameraMessage {
    uint8_t *buffer;
    size_t length;
    uint64_t captureUs;
    uint32_t session;
};

QueueHandle_t cameraMailbox = nullptr;
std::atomic<uint32_t> cameraCaptureSession{0}, cameraFrames{0}, cameraAcks{0}, cameraSuperseded{0};
std::atomic<uint32_t> cameraCapturePeriodMs{0}, cameraCaptureWidth{0}, cameraCaptureHeight{0};
std::atomic<uint32_t> cameraConnections{0}, cameraDisconnects{0}, cameraDialFailures{0};
std::atomic<uint32_t> cameraCaptureAttempts{0}, cameraCaptures{0}, cameraCaptureFailures{0};
std::atomic<uint32_t> cameraLastCaptureDurationMs{0};
std::atomic<uint32_t> cameraLastJpegBytes{0}, cameraLastPayloadBytes{0}, cameraLastSendDurationMs{0};
LiveWebSocket videoSocket;
String videoHeaders;
uint32_t cameraSession = 0;

std::atomic<bool> videoConnected{false}, videoReady{false};

#if LIVE_WEBSOCKET_SEND_TIMING
portMUX_TYPE cameraSendTimingLock = portMUX_INITIALIZER_UNLOCKED;
LiveSendTimingSnapshot cameraSendTiming;

LiveSendTimingSnapshot cameraSendTimingSnapshot() {
    portENTER_CRITICAL(&cameraSendTimingLock);
    const LiveSendTimingSnapshot snapshot = cameraSendTiming;
    portEXIT_CRITICAL(&cameraSendTimingLock);
    return snapshot;
}
#endif

void nextCameraSession() {
    cameraCaptureSession.store(0);
    if (++cameraSession == 0) ++cameraSession;
    videoReady = false;
}

void cameraEvent(WStype_t type, uint8_t *payload, size_t length) {
    if (type == WStype_CONNECTED || type == WStype_DISCONNECTED) {
        if (type == WStype_CONNECTED) ++cameraConnections;
        else if (videoConnected.load()) ++cameraDisconnects;
        else ++cameraDialFailures;
        videoSocket.transportChanged(false);
        nextCameraSession();
        videoConnected = type == WStype_CONNECTED;
        return;
    }
    if (type != WStype_TEXT) return;
    const uint64_t received = esp_timer_get_time();
    StaticJsonDocument<512> message;
    if (deserializeJson(message, payload, length)) return;
    const String kind = message["type"] | "";
    if (kind == "clock") {
        videoSocket.noteClock(message["id"], received);
    } else if (kind == "camera_ready" && String(message["boot_id"] | "") == boot) {
        videoReady = true;
        cameraCaptureSession.store(cameraSession);
    } else if (kind == "camera_ack" && String(message["frame_id"] | "").startsWith(boot + ":")) {
        ++cameraAcks;
    }
}

void cameraWorker(void *) {
    uint32_t revision = UINT32_MAX;
    Config route;
    videoSocket.onEvent(cameraEvent);
    videoSocket.setReconnectInterval(1000);
    videoSocket.enableHeartbeat(5000, 2000, 2);
    bool wifi = false;
    for (;;) {
        xSemaphoreTake(mutex, portMAX_DELAY);
        const bool changed = revision != config.revision;
        if (changed) route = config;
        xSemaphoreGive(mutex);
        const bool online = WiFi.status() == WL_CONNECTED;
        if (changed || online != wifi) {
            videoSocket.disconnect();
            nextCameraSession();
            videoConnected = false;
            revision = route.revision;
            wifi = online;
            if (online && route.host.length() && route.token.length()) {
                videoHeaders = "Authorization: Sensor " + route.token;
                videoSocket.setExtraHeaders(videoHeaders.c_str());
                videoSocket.begin(route.host, route.port, "/camera");
            }
        }
        if (wifi && route.host.length()) videoSocket.loop();
        if (videoConnected) videoSocket.flushClock(boot);
        CameraMessage frame{};
        if (xQueueReceive(cameraMailbox, &frame, 0) == pdTRUE) {
            if (videoConnected && videoReady && frame.session == cameraSession) {
                const uint32_t sendStartMs = millis();
                cameraLastPayloadBytes.store(frame.length);
#if LIVE_WEBSOCKET_SEND_TIMING
                LiveSendTiming timing;
#endif
                const bool delivered = videoSocket.writeLive(WSop_binary, frame.buffer, frame.length,
                                                            CAMERA_SOCKET_YIELD_BETWEEN_FRAGMENTS
#if LIVE_WEBSOCKET_SEND_TIMING
                                                            , &timing
#endif
                                                            );
                cameraLastSendDurationMs.store(millis() - sendStartMs);
#if LIVE_WEBSOCKET_SEND_TIMING
                timing.capture_us = frame.captureUs;
                portENTER_CRITICAL(&cameraSendTimingLock);
                cameraSendTiming.record(timing);
                portEXIT_CRITICAL(&cameraSendTimingLock);
#endif
                if (delivered) ++cameraFrames;
            }
            heap_caps_free(frame.buffer);
        }

        vTaskDelay(pdMS_TO_TICKS(2));
    }
}

void startCameraPush() {
    cameraMailbox = xQueueCreate(1, sizeof(CameraMessage));
    if (cameraMailbox) xTaskCreate(cameraWorker, "camera-websocket", 8192, nullptr, 1, nullptr);
}

void captureForSocket(uint32_t intervalMs) {
    static uint32_t lastCapture = 0;
    cameraCapturePeriodMs.store(intervalMs);
    const uint32_t session = cameraCaptureSession.load();
    if (!session || millis() - lastCapture < intervalMs) return;
    lastCapture = millis();
    ++cameraCaptureAttempts;
    const uint32_t captureStartMs = millis();
    CAMERA_DIAGNOSTIC(CameraGet);
    camera_fb_t *fb = esp_camera_fb_get();
    CAMERA_DIAGNOSTIC(Idle);
    cameraLastCaptureDurationMs.store(millis() - captureStartMs);
    if (!fb) { ++cameraCaptureFailures; return; }
    if (fb->format == PIXFORMAT_JPEG && fb->len) {
        ++cameraCaptures;
        cameraLastJpegBytes.store(fb->len);
        cameraCaptureWidth.store(fb->width);
        cameraCaptureHeight.store(fb->height);
        const uint64_t captureUs = static_cast<uint64_t>(fb->timestamp.tv_sec) * 1000000ULL + fb->timestamp.tv_usec;
        CAMERA_DIAGNOSTIC(CameraMetadata);
        Document metadata(131072);
        JsonObject packet = metadata.to<JsonObject>();
        if (!captureUs || !radio_telemetry::writeFrameJson(packet, captureUs, captureUs)) {
            CAMERA_DIAGNOSTIC(CameraReturn);
            esp_camera_fb_return(fb);
            CAMERA_DIAGNOSTIC(Idle);
            return;
        }
        packet["camera_id"] = CAMERA_SOCKET_ROLE;
        packet["width"] = fb->width;
        packet["height"] = fb->height;
        packet["capture_timestamp_semantics"] = "camera_driver_first_dma_buffer";
        packet["image_available"] = true;
        packet["served_monotonic_us"] = static_cast<uint64_t>(esp_timer_get_time());
        if (!metadata.overflowed()) {
            const size_t size = measureJson(metadata);
            const size_t length = 4 + size + fb->len;
            CAMERA_DIAGNOSTIC(CameraAllocate);
            uint8_t *buffer = static_cast<uint8_t *>(heap_caps_malloc(
                WEBSOCKETS_MAX_HEADER_SIZE + length, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            if (buffer) {
                uint8_t *body = buffer + WEBSOCKETS_MAX_HEADER_SIZE;
                body[0] = size >> 24; body[1] = size >> 16;
                body[2] = size >> 8; body[3] = size;
                CAMERA_DIAGNOSTIC(CameraSerialize);
                serializeJson(metadata, reinterpret_cast<char *>(body + 4), size + 1);
                CAMERA_DIAGNOSTIC(CameraCopy);
                memcpy(body + 4 + size, fb->buf, fb->len);
                CAMERA_DIAGNOSTIC(CameraQueue);
                CameraMessage frame{buffer, length, captureUs, session};
                if (xQueueSend(cameraMailbox, &frame, 0) != pdTRUE) {
                    CameraMessage old{};
                    if (xQueueReceive(cameraMailbox, &old, 0) == pdTRUE) {
                        heap_caps_free(old.buffer);
                        ++cameraSuperseded;
                    }
                    xQueueSend(cameraMailbox, &frame, 0);
                }
            }
        }
    }
    CAMERA_DIAGNOSTIC(CameraReturn);
    esp_camera_fb_return(fb);
    CAMERA_DIAGNOSTIC(Idle);
}
#undef CAMERA_DIAGNOSTIC
