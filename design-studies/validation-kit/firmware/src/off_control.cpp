#include <Arduino.h>
#include <esp_sleep.h>
#include "board.h"
#include "power_control.h"
#include "off_control.h"

static RTC_DATA_ATTR bool retainedOff=false;
static bool offMode=false;

bool resumeOffMode() {
  // A Back wake starts paging; USB insertion into an off pager only charges.
  offMode=retainedOff && esp_sleep_get_wakeup_cause()==ESP_SLEEP_WAKEUP_EXT1 &&
          !(esp_sleep_get_ext1_wakeup_status()&(1ULL<<Board::Back));
  retainedOff=offMode;
  return offMode;
}

void startOffMode() {retainedOff=true;offMode=true;}

bool handleOffMode() {
  if (!offMode) return false;
  if (digitalRead(Board::Back)==LOW) {retainedOff=false;ESP.restart();}
  else if (!usbPowerPresent()) {
    // Both inputs have external pull-ups. USB insertion wakes the MCU so
    // it can enumerate, observe CC and enforce suspend while paging is off.
    const uint64_t wakePins=(1ULL<<Board::Back)|(1ULL<<Board::PowerGood);
    if (esp_sleep_enable_ext1_wakeup(wakePins,ESP_EXT1_WAKEUP_ANY_LOW)!=ESP_OK) {
      retainedOff=false;ESP.restart();
    } else {
      retainedOff=true;esp_deep_sleep_start();
    }
  }
  delay(5);return true;
}
