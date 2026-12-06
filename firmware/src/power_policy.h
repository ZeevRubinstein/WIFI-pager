#pragma once
#include <cstdint>

// BQ24074 Table 7-2. USB500 is deliberately unused: its 500mA ceiling
// leaves no allowance for the separate VBUS sensing/reference branches.
enum class ChargeMode { Usb100, ResistorLimit, Suspend };
struct PowerInputs {
  bool vbus, ccOut1, ccOut2, usbConfigured, usbSuspended;
};

// TinyUSB disconnect() need not clear its last configuration immediately.
// Require an observed unconfigured state in each new VBUS session before
// accepting a configured host. Missing a very fast reset conservatively
// leaves the device at USB100; it must never reuse the previous host's grant.
class UsbSession {
  bool sawUnconfigured=false;
public:
  bool configured(bool vbus,bool mounted) {
    if (!vbus) {sawUnconfigured=false;return false;}
    if (!mounted) {sawUnconfigured=true;return false;}
    return sawUnconfigured;
  }
};

class PowerPolicy {
  bool higherCandidate=false;
  uint32_t candidateAt=0;
public:
  static constexpr uint32_t RaiseDelayMs=100;
  ChargeMode step(const PowerInputs& in,uint32_t now) {
    if (!in.vbus) {higherCandidate=false;return ChargeMode::Usb100;}
    // TUSB320LA Table 3: LH and LL advertise >default; HH and HL do not.
    const bool higher=!in.ccOut1;
    if (!higher) higherCandidate=false; // Lower permission applies immediately.
    else if (!higherCandidate) {higherCandidate=true;candidateAt=now;}
    const bool confirmed=higher && uint32_t(now-candidateAt)>=RaiseDelayMs;
    // Type-C 1.3 section 4.6.1.1 permits advertised Type-C power in suspend.
    if (confirmed) return ChargeMode::ResistorLimit;
    if (in.usbSuspended) return ChargeMode::Suspend;
    if (in.usbConfigured) return ChargeMode::ResistorLimit;
    return ChargeMode::Usb100;
  }
};

inline uint32_t chargePinMask(ChargeMode mode,unsigned en1,unsigned en2) {
  return mode==ChargeMode::Suspend?((1UL<<en1)|(1UL<<en2)):
         mode==ChargeMode::ResistorLimit?(1UL<<en2):0;
}

// A single write sets/clears both pins when moving 00 <-> 11. Sequential
// digitalWrite calls would briefly select USB500 or the resistor limit.
template<class Clear,class Set>
void changeChargePins(ChargeMode before,ChargeMode after,unsigned en1,unsigned en2,Clear clear,Set set) {
  const uint32_t old=chargePinMask(before,en1,en2),next=chargePinMask(after,en1,en2);
  if (old & ~next) clear(old & ~next);
  if (next & ~old) set(next & ~old);
}
