#include "../src/power_policy.h"
#include <cassert>
#include <cstdio>

int main() {
  using M=ChargeMode;
  UsbSession session;
  assert(!session.configured(false,true));
  assert(!session.configured(true,true)); // Retained configuration on a new cable.
  assert(!session.configured(true,false));
  assert(session.configured(true,true));
  assert(!session.configured(true,false)); // Bus reset revokes permission.
  assert(session.configured(true,true));
  assert(!session.configured(false,true));
  assert(!session.configured(true,true)); // Second host must enumerate again.
  // All 32 combinations, both before and after CC stability has elapsed.
  unsigned checks=0;
  for (unsigned bits=0;bits<32;++bits) {
    PowerInputs in{bool(bits&1),bool(bits&2),bool(bits&4),bool(bits&8),bool(bits&16)};
    PowerPolicy p;
    M initial=!in.vbus?M::Usb100:in.usbSuspended?M::Suspend:in.usbConfigured?M::ResistorLimit:M::Usb100;
    assert(p.step(in,10)==initial);++checks;
    M settled=in.vbus&&!in.ccOut1?M::ResistorLimit:initial;
    assert(p.step(in,109)==initial);++checks;
    assert(p.step(in,110)==settled);++checks;
  }
  PowerPolicy p;
  PowerInputs in{true,false,true,false,false}; // 1.5A wall charger.
  assert(p.step(in,0)==M::Usb100);
  assert(p.step(in,100)==M::ResistorLimit);
  in.usbSuspended=true;assert(p.step(in,101)==M::ResistorLimit);
  in.ccOut1=true;in.ccOut2=false;assert(p.step(in,102)==M::Suspend); // Downgrade during suspend.
  in.usbSuspended=false;assert(p.step(in,103)==M::Usb100);
  in.usbConfigured=true;assert(p.step(in,104)==M::ResistorLimit);
  in.usbConfigured=false;assert(p.step(in,105)==M::Usb100); // Bus reset / deconfigure.
  in.vbus=false;in.usbConfigured=true;assert(p.step(in,106)==M::Usb100); // Stale stack state cannot override VBUS.
  in={true,false,false,false,false};assert(p.step(in,107)==M::Usb100);
  in.ccOut1=true;assert(p.step(in,190)==M::Usb100);
  in.ccOut1=false;assert(p.step(in,195)==M::Usb100);
  assert(p.step(in,294)==M::Usb100);assert(p.step(in,295)==M::ResistorLimit);
  PowerPolicy wrap;
  assert(wrap.step(in,UINT32_MAX-49)==M::Usb100);
  assert(wrap.step(in,49)==M::Usb100);assert(wrap.step(in,50)==M::ResistorLimit);
  // Exercise the actual GPIO transition helper, including each intermediate write.
  const M modes[]={M::Usb100,M::ResistorLimit,M::Suspend};
  for (M before:modes) for (M after:modes) {
    uint32_t pins=chargePinMask(before,12,13);unsigned writes=0;
    auto check=[&](){assert(pins!=uint32_t(1UL<<12));++writes;};
    changeChargePins(before,after,12,13,[&](uint32_t mask){pins&=~mask;check();},[&](uint32_t mask){pins|=mask;check();});
    assert(pins==chargePinMask(after,12,13));
    assert(writes==(before==after?0u:1u)); // No temporary higher-current mode.
  }
  std::printf("PASS %u state/time cases, attach/reset/suspend/resume/downgrade, CC bounce, timer wrap and all 9 atomic GPIO transitions\n",checks);
}
