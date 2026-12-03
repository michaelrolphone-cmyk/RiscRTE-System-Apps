#pragma once
#include <RiscTcpListenerV1.h>
#include <cstdio>
#include <cstring>

namespace BiomeRelay {
// One bounded, nonblocking exchange on the station address. The setup portal
// gets the listener back before the network changes to access-point mode.
class StationStatus {
    uint64_t listener = 0, client = 0;
    uint64_t deadline = 0, retryAt = 0;
    uint32_t boundAddress = 0;
    char input[1024]{}, response[768]{};
    unsigned used = 0, size = 0, sent = 0;

    static int closeHandle(const risc_tcp_listener_v1& api, uint64_t& handle) {
        if (!handle) return 0;
        int result = api.close(api.context, handle);
        if (!result) handle = 0;
        return result;
    }

    void reply(unsigned code, const char* body) {
        const char* status = code == 200 ? "OK" : code == 404 ? "Not Found" : "Bad Request";
        int length = snprintf(response, sizeof(response),
            "HTTP/1.1 %u %s\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n"
            "Content-Length: %u\r\nConnection: close\r\n\r\n%s", code, status, unsigned(strlen(body)), body);
        size = length > 0 && unsigned(length) < sizeof(response) ? unsigned(length) : 0;
    }

public:
    using Report = void (*)(char*, size_t);

    int close(const risc_tcp_listener_v1& api) {
        int result = closeHandle(api, client);
        if (result) return result;
        boundAddress = 0;
        return closeHandle(api, listener);
    }

    int tick(const risc_tcp_listener_v1& api, uint32_t stationAddress, uint64_t now, Report report) {
        if (!stationAddress || (listener && stationAddress != boundAddress)) return close(api);
        if (!listener) {
            if (now < retryAt) return 0;
            risc_tcp_listen_v1 request{sizeof(request), {}, 80, 0};
            memcpy(request.address, &stationAddress, 4); // already in network byte order
            int result = api.listen(api.context, &request, &listener);
            if (result) { retryAt = now + 5000; return result; }
            boundAddress = stationAddress;
        }
        if (!client) {
            int result = api.accept(api.context, listener, &client);
            if (result) return result;
            used = size = sent = 0;
            deadline = now + 2000;
        }
        if (now >= deadline) return closeHandle(api, client);
        uint32_t count = 0;
        int result;
        if (!size) {
            result = api.read(api.context, client, input + used, sizeof(input) - used - 1, &count);
            if (!result) {
                used += count;
                input[used] = 0;
                if (strstr(input, "\r\n\r\n")) {
                    if (!strncmp(input, "GET /api/status HTTP/1.1\r\n", 26) ||
                        !strncmp(input, "GET /api/status HTTP/1.0\r\n", 26)) {
                        char body[384]{};
                        report(body, sizeof(body));
                        reply(200, body);
                    } else {
                        reply(404, "{}");
                    }
                } else if (used + 1 == sizeof(input)) {
                    reply(400, "{}");
                }
            }
        } else {
            result = api.write(api.context, client, response + sent, size - sent, &count);
            if (!result && (sent += count) == size) return closeHandle(api, client);
        }
        if (result == RISC_TCP_RETAINED) return result;
        if (result && result != RISC_TCP_WOULD_BLOCK) return closeHandle(api, client);
        return 0;
    }
};
}
