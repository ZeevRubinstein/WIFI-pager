#pragma once
#include <cstdint>

// The two fitted dividers are R5/R7=1M, R6/R8=330k (C4/C5=100nF).
constexpr uint32_t supplyMillivolts(uint32_t pinMv) {
  return (pinMv * 133U + 16U) / 33U;
}
struct PowerTelemetry {
  uint32_t sequence, sampledAtMs;
  uint32_t batteryRaw, vbusRaw;
  uint32_t batteryMv, vbusMv;
  uint32_t calibrated, valid;
};
constexpr bool powerTelemetryFresh(const PowerTelemetry& p,uint32_t now) {
  return p.sequence && p.valid && uint32_t(now-p.sampledAtMs)<=1000U;
}
void startPowerMonitor();
PowerTelemetry readPowerTelemetry();
