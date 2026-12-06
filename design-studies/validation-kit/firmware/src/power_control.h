#pragma once
#include <USBCDC.h>
#include "power_policy.h"

extern USBCDC PagerUSB;
void startPowerControl();
bool usbPowerPresent();
ChargeMode currentChargeMode();
const char* chargeModeName();
