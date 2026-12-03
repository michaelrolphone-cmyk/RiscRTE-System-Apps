#include "../../firmware/waveshare-relay6ch/main/StationStatus.h"
#include <algorithm>
#include <cassert>
#include <string>

struct Wire {
    risc_tcp_listener_v1 api{};
    unsigned opens = 0, closes = 0;
    uint32_t address = 0;
    bool pending = false;
    std::string input, output;
    Wire() {
        api.context = this;
        api.listen = [](void* ctx, const risc_tcp_listen_v1* request, uint64_t* handle) -> int32_t {
            auto& wire = *static_cast<Wire*>(ctx);
            assert(request->port == 80);
            memcpy(&wire.address, request->address, sizeof(wire.address));
            *handle = 1; ++wire.opens; return 0;
        };
        api.accept = [](void* ctx, uint64_t, uint64_t* handle) -> int32_t {
            auto& wire = *static_cast<Wire*>(ctx);
            if (!wire.pending) return RISC_TCP_WOULD_BLOCK;
            wire.pending = false; *handle = 2; return 0;
        };
        api.read = [](void* ctx, uint64_t, void* out, uint32_t max, uint32_t* size) -> int32_t {
            auto& wire = *static_cast<Wire*>(ctx);
            if (wire.input.empty()) return RISC_TCP_WOULD_BLOCK;
            *size = std::min<size_t>({max, wire.input.size(), 17});
            memcpy(out, wire.input.data(), *size); wire.input.erase(0, *size); return 0;
        };
        api.write = [](void* ctx, uint64_t, const void* in, uint32_t size, uint32_t* wrote) -> int32_t {
            *wrote = std::min(size, 11u);
            static_cast<Wire*>(ctx)->output.append(static_cast<const char*>(in), *wrote); return 0;
        };
        api.close = [](void* ctx, uint64_t) -> int32_t { ++static_cast<Wire*>(ctx)->closes; return 0; };
    }
};
unsigned reports = 0;
void report(char* out, size_t size) { ++reports; snprintf(out, size, "{\"ready\":false}"); }

int main() {
    BiomeRelay::StationStatus status;
    Wire wire;
    uint32_t addr = 0x1101a8c0;
    status.tick(wire.api, 0, 0, report);
    assert(wire.opens == 0);
    auto exchange = [&](const std::string& request) {
        wire.input = request;
        wire.pending = true;
        wire.output.clear();
        unsigned previous = wire.closes;
        for (unsigned tick = 0; tick < 150 && wire.closes == previous; ++tick)
            status.tick(wire.api, addr, tick, report);
        assert(wire.closes == previous + 1);
        return wire.output;
    };
    auto ok = exchange("GET /api/status HTTP/1.1\r\nHost: relay\r\n\r\n");
    assert(ok.find("200 OK\r\n") != std::string::npos && ok.find("{\"ready\":false}") != std::string::npos);
    assert(wire.address == addr && wire.opens == 1 && reports == 1);
    assert(exchange("POST /api/status HTTP/1.1\r\n\r\n").find("404 Not Found") != std::string::npos);
    assert(exchange("GET /setup HTTP/1.1\r\n\r\n").find("404 Not Found") != std::string::npos);
    assert(exchange(std::string(1200, 'A')).find("400 Bad Request") != std::string::npos);
    assert(reports == 1);
    wire.pending = true;
    wire.input = "GET /api";
    status.tick(wire.api, addr, 1000, report);
    unsigned prior = wire.closes;
    status.tick(wire.api, addr, 3000, report);
    assert(wire.closes == prior + 1);
    status.tick(wire.api, 0, 3001, report);
    assert(wire.closes == prior + 2);
    status.tick(wire.api, addr + 1, 3002, report);
    assert(wire.address == addr + 1 && wire.opens == 2);
}
