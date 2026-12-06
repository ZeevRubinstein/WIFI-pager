#include "../src/power_monitor.h"
#include <cassert>
#include <cstdio>
int main() {
  // Known divider points, absent USB, upper measurable range and nearest mV.
  assert(supplyMillivolts(0)==0);
  assert(supplyMillivolts(330)==1330);
  assert(supplyMillivolts(1042)==4200);
  assert(supplyMillivolts(1241)==5002);
  assert(supplyMillivolts(1750)==7053);
  PowerTelemetry p{};
  assert(!powerTelemetryFresh(p,0));
  p.sequence=1;p.valid=1;p.sampledAtMs=200;
  assert(powerTelemetryFresh(p,1200));assert(!powerTelemetryFresh(p,1201));
  p.valid=0;assert(!powerTelemetryFresh(p,200));
  p.valid=1;p.sampledAtMs=UINT32_MAX-20;
  assert(powerTelemetryFresh(p,30));assert(!powerTelemetryFresh(p,1000));
  std::puts("PASS divider conversion, invalid/uninitialized/stale readings and millis wrap");
}
