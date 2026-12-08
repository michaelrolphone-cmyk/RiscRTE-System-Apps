#pragma once
#include "rover_diagnostic_record.h"
#include <ArduinoJson.h>

namespace rover_diagnostics {
using rover_diagnostic_record::Lane;
using rover_diagnostic_record::Phase;
void begin(const char* bootId, int resetReason);
void mark(Lane lane, Phase phase, int32_t arg0 = 0, int32_t arg1 = 0);
void write(JsonObject out);
}
