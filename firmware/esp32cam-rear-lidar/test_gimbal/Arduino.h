#pragma once
#include <string>
using String = std::string;
constexpr unsigned portMAX_DELAY = 0xffffffffU;
double ledcSetup(int, int, int);
void ledcAttachPin(int, int);
void ledcWrite(int, unsigned);
